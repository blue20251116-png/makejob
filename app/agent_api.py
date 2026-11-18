import threading
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from . import daily, llm, personalize, post_import
from .assistant import GREETING, GREETING_QUICK, messages_today, respond
from .config import settings
from .db import get_db
from .models import AgentMemory, AgentTask, ChatMessage, JobApplication, Opportunity, PreferenceSignal, Profile, Todo, User
from .scoring import score
from .security import current_user

router = APIRouter(prefix='/api/agent', tags=['agent'])
_busy: set[str] = set()
_busy_lock = threading.Lock()


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


def message_view(m: ChatMessage) -> dict:
    return {'id': m.id, 'role': m.role, 'content': m.content, 'meta': m.meta or {}, 'created_at': m.created_at}


def memory_view(m: AgentMemory) -> dict:
    return {'id': m.id, 'kind': m.kind, 'text': m.text, 'created_at': m.created_at}


@router.get('/messages')
def history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id)
                           .order_by(ChatMessage.created_at.desc()).limit(100)))[::-1]
    memories = db.scalars(select(AgentMemory).where(AgentMemory.user_id == user.id).order_by(AgentMemory.created_at))
    return {'greeting': {'content': GREETING, 'quick_replies': GREETING_QUICK},
            'messages': [message_view(m) for m in rows], 'memories': [memory_view(m) for m in memories],
            'llm_available': llm.available(),
            'remaining_today': max(0, settings.agent_daily_message_limit - messages_today(db, user.id))}


@router.post('/messages', status_code=201)
def send(body: ChatIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if messages_today(db, user.id) >= settings.agent_daily_message_limit:
        raise HTTPException(429, '오늘 대화 한도를 다 썼어요. 내일 다시 이야기해요.')
    with _busy_lock:
        if user.id in _busy:
            raise HTTPException(409, '이전 메시지에 아직 답하는 중이에요.')
        _busy.add(user.id)
    try:
        reply = respond(db, user, body.message.strip())
    except llm.LLMUnavailable:
        db.rollback()
        raise HTTPException(503, 'AI 에이전트가 아직 연결되지 않았어요. 관리자에게 문의해 주세요.')
    except llm.LLMError:
        db.rollback()
        raise HTTPException(502, 'AI 응답을 받지 못했어요. 잠시 후 다시 보내 주세요.')
    finally:
        with _busy_lock:
            _busy.discard(user.id)
    return message_view(reply)


@router.delete('/messages')
def clear_history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Start a new conversation. What the agent learned (memories) is kept."""
    db.execute(delete(ChatMessage).where(ChatMessage.user_id == user.id))
    db.commit()
    return {'cleared': True}


class FeedbackIn(BaseModel):
    opportunity_id: str = Field(min_length=32, max_length=32)
    value: Literal[1, -1]


@router.post('/feedback', status_code=201)
def feedback(body: FeedbackIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """'관심 있어요' / '별로예요' on an opportunity. Shapes this user's ranking and the agent's sense of their taste."""
    opp = db.get(Opportunity, body.opportunity_id)
    if not opp or not opp.visible_to(user.id):
        raise HTTPException(404, '기회를 찾을 수 없습니다.')
    personalize.record(db, user.id, body.opportunity_id, body.value, 'feedback')
    db.commit()
    return {'saved': True, 'taste': personalize.taste(db, user.id).summary()}


@router.delete('/memories/{memory_id}')
def forget(memory_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = db.get(AgentMemory, memory_id)
    if not m or m.user_id != user.id:
        raise HTTPException(404, '기억을 찾을 수 없습니다.')
    db.delete(m)
    db.commit()
    return {'deleted': True}


# ---- everyday features: briefing, to-dos, calendar ----

@router.get('/briefing')
def get_briefing(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return daily.briefing(db, user.id)


class TodoIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due: str | None = Field(default=None, max_length=20)  # YYYY-MM-DD or YYYY-MM-DDTHH:MM, Korean time


@router.get('/todos')
def list_todos(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {'todos': [daily.todo_view(t) for t in daily.open_todos(db, user.id)]}


@router.post('/todos', status_code=201)
def create_todo(body: TodoIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    todo = daily.add_todo(db, user.id, body.title, body.due)
    if not todo:
        raise HTTPException(409, f'열린 할 일은 {daily.MAX_OPEN_TODOS}개까지예요. 끝난 일을 먼저 정리해 주세요.')
    db.commit()
    return daily.todo_view(todo)


def own_todo(db: Session, user: User, todo_id: str) -> Todo:
    todo = db.get(Todo, todo_id)
    if not todo or todo.user_id != user.id:
        raise HTTPException(404, '할 일을 찾을 수 없습니다.')
    return todo


@router.post('/todos/{todo_id}/done')
def complete_todo(todo_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    todo = own_todo(db, user, todo_id)
    todo.done_at = todo.done_at or daily.datetime.now(daily.timezone.utc)
    db.commit()
    return daily.todo_view(todo)


@router.delete('/todos/{todo_id}')
def delete_todo(todo_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(own_todo(db, user, todo_id))
    db.commit()
    return {'deleted': True}


@router.get('/calendar.ics')
def calendar(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return Response(daily.calendar_ics(db, user.id), media_type='text/calendar; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename="makejob.ics"'})


# ---- job/gig posts the user pastes in from any site ----

class PostIn(BaseModel):
    text: str = Field(min_length=30, max_length=8000)
    source_url: str = Field(default='', max_length=1000)


def saved_post_view(opp: Opportunity, profile) -> dict:
    return {'opportunity_id': opp.id, 'title': opp.title, 'category': opp.category, 'mode': opp.mode,
            'region': opp.region, 'deadline': opp.deadline, 'risk_flags': opp.risk_flags,
            'matches_conditions': profile is not None and score(profile, opp) is not None}


@router.post('/posts', status_code=201)
def import_post(body: PostIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    # Each import is a model call, so it shares the daily chat budget.
    if messages_today(db, user.id) >= settings.agent_daily_message_limit:
        raise HTTPException(429, '오늘 AI 사용 한도를 다 썼어요. 내일 다시 시도해 주세요.')
    try:
        opp = post_import.to_opportunity(post_import.extract(body.text), user.id, body.source_url.strip())
    except post_import.NotAPost as e:
        raise HTTPException(422, str(e))
    except llm.LLMUnavailable:
        raise HTTPException(503, 'AI 에이전트가 아직 연결되지 않았어요.')
    except llm.LLMError:
        raise HTTPException(502, '공고를 정리하지 못했어요. 잠시 후 다시 시도해 주세요.')
    db.add(opp)
    db.commit()
    return saved_post_view(opp, db.scalar(select(Profile).where(Profile.user_id == user.id)))


@router.delete('/posts/{opp_id}')
def delete_post(opp_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    opp = db.get(Opportunity, opp_id)
    if not opp or opp.owner_user_id != user.id:
        raise HTTPException(404, '직접 등록한 공고가 아닙니다.')
    if db.scalar(select(func.count()).select_from(AgentTask).where(AgentTask.opportunity_id == opp.id)) or \
       db.scalar(select(func.count()).select_from(JobApplication).where(JobApplication.opportunity_id == opp.id)):
        raise HTTPException(409, '이 공고로 만든 초안이나 지원서가 있어 지울 수 없어요.')
    db.execute(delete(PreferenceSignal).where(PreferenceSignal.opportunity_id == opp.id))
    db.execute(delete(Todo).where(Todo.opportunity_id == opp.id))
    db.delete(opp)
    db.commit()
    return {'deleted': True}
