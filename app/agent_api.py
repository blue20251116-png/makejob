import threading
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from . import llm, personalize
from .assistant import GREETING, GREETING_QUICK, messages_today, respond
from .config import settings
from .db import get_db
from .models import AgentMemory, ChatMessage, Opportunity, User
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
    if not db.get(Opportunity, body.opportunity_id):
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
