"""Conversational MAKEJOB orchestration: scoped tools, traceable results, and no unapproved external effects.

This is an intentionally bounded execution layer. In its current version intent selection
is deterministic, not an unrestricted LLM that can choose arbitrary tools or browse sites.
"""
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, JSON, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column, Session
from .db import Base, get_db
from .models import (uid, now, User, Profile, Opportunity, Resume, AgentTask,
                     JobApplication, Earning)
from .security import current_user
from .scoring import score
from .agents import ACTION_DESCRIPTIONS, draft
from .resumes import compose_resume
from .recruitment import RecruitmentDetail, CandidateFacts, recruitment_status, qualification_result

router = APIRouter(prefix='/api/assistant', tags=['assistant'])


class AssistantConversation(Base):
    __tablename__ = 'assistant_conversations'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    title: Mapped[str] = mapped_column(String(120), default='새 대화')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AssistantMessage(Base):
    __tablename__ = 'assistant_messages'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey('assistant_conversations.id'), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    role: Mapped[str] = mapped_column(String(15))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AssistantRun(Base):
    __tablename__ = 'assistant_runs'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey('assistant_conversations.id'), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    intent: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30))
    steps: Mapped[list] = mapped_column(JSON, default=list)
    results: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class MessageIn(BaseModel):
    message: str = Field(min_length=2, max_length=1500)


def intent_for(message: str) -> str:
    """Fail-closed routing. Unsupported commands are explanations, not fake accomplishments."""
    text = message.casefold().replace(' ', '')
    if any(term in text for term in ('지원서제출', '이력서제출', '자동제출', '대신제출', '지원해줘', '접수해줘', '일괄지원')):
        return 'submission'
    if any(term in text for term in ('이력서', '자기소개서', '지원서', '서류준비', '입사지원준비')):
        return 'application'
    if any(term in text for term in ('웹사이트', '홈페이지', '랜딩페이지', '수익형웹', '웹앱만들', '판매페이지')):
        return 'business_site'
    if any(term in text for term in ('수익', '순이익', '매출', '얼마벌', '수입내역', '지출')):
        return 'earnings'
    if any(term in text for term in ('채용일정','지원자격','채용조건','전형일정','모집조건')):
        return 'recruitment'
    if any(term in text for term in ('일자리', '일거리', '부업', '회사찾', '취업', '채용공고', '근처', '온라인일', '일찾', '돈벌', '구직')):
        return 'discovery'
    return 'clarify'


def allowed_mode(message: str) -> str:
    s = message.replace(' ', '')
    if any(k in s for k in ('재택', '온라인', '집에서')) and not '오프라인' in s:
        return 'online'
    if any(k in s for k in ('오프라인', '근처', '주변', '동네')) and not '온라인' in s:
        return 'offline'
    return 'any'


def steps(*rows):
    return [{'name': name, 'status': status, 'detail': detail} for name, status, detail in rows]


def valid_real_job(opp, details, profile, candidate):
    if opp.is_demo or not opp.source_url or not opp.is_verified:
        return False, '공고 원본 및 운영자 검증이 필요합니다.'
    if not details:
        return False, '기업별 채용조건이 등록되지 않았습니다.'
    state = recruitment_status(details)
    qualification = qualification_result(details, profile, candidate, state)
    if state != 'within_window':
        return False, '채용 일정이 미확인 또는 재확인 대상입니다.'
    if qualification['status'] == 'not_eligible':
        return False, '등록된 필수 지원조건에 일부 불일치가 있습니다.'
    return True, ('지원 자격에 미확인 부분이 있습니다.' if qualification['status'] == 'needs_confirmation' else '정형 조건상 충돌은 없습니다. 원본 공고를 확인하세요.')


def discover(db, profile, candidate, mode='any', jobs_only=False):
    query = select(Opportunity).where(Opportunity.visible_clause(profile.user_id))
    if jobs_only:
        query = query.where(Opportunity.category == 'job')
    found = []
    for opp in db.scalars(query.order_by(Opportunity.created_at.desc()).limit(500)).all():
        if mode != 'any' and opp.mode not in (mode, 'hybrid'):
            continue
        fit = score(profile, opp)
        if fit is None:
            continue
        recruitment = db.scalar(select(RecruitmentDetail).where(RecruitmentDetail.opportunity_id == opp.id)) if opp.category == 'job' else None
        stat = recruitment_status(recruitment) if opp.category == 'job' else 'not_applicable'
        if stat == 'closed':
            continue
        found.append((opp, fit, recruitment, stat))
    found.sort(key=lambda row: (row[0].is_demo, not row[0].is_verified, -row[1]['score']))
    return found


def source_item(opp, fit, detail, stat, profile, candidate):
    eligibility = qualification_result(detail, profile, candidate, stat) if opp.category == 'job' else None
    return {'opportunity_id': opp.id, 'title': opp.title, 'mode': opp.mode,
            'category': opp.category, 'region': opp.region, 'match_score': fit['score'],
            'demo': opp.is_demo, 'verified': opp.is_verified, 'source_url': opp.source_url,
            'deadline': opp.deadline.isoformat() if opp.deadline else None,
            'recruitment_status': stat, 'eligibility': eligibility,
            'notice': '가상 예시, 실제 일자리 아님' if opp.is_demo else (
                '기업별 채용조건·기간 재확인 필요' if opp.category == 'job' and stat != 'within_window' else
                '원본 및 마감일 재확인 권장')}


def execute(db, user_id: str, text: str, intent: str):
    profile = db.scalar(select(Profile).where(Profile.user_id == user_id))
    if profile is None:
        return ('needs_input', '먼저 나의 역량과 활동 조건을 입력해 주세요.', {},
                steps(('프로필 확인','needs_input','프로필을 저장해 주세요.')))
    candidate = db.get(CandidateFacts, user_id)
    if intent == 'submission':
        return ('blocked', '기업별 실제 자동 접수 기능은 연결되지 않았습니다. 서류를 먼저 준비하고 기업 공식 지원 페이지에서 직접 제출해 주세요. 승인만으로 접수 완료 처리하지 않습니다.',
                {'next_page': 'applications'},
                steps(('지원 지시 해석','completed','실제 제출 요청 인식'),
                      ('외부 전송','blocked','허용된 채용사이트 제출 어댑터 및 접수 확인 기능 없음')))
    if intent == 'earnings':
        rows = db.scalars(select(Earning).where(Earning.user_id == user_id)).all()
        income = sum(r.amount_krw for r in rows if r.kind == 'income')
        expense = sum(r.amount_krw for r in rows if r.kind == 'expense')
        return ('completed', f'기록된 수입 {income:,}원, 지출 {expense:,}원, 순수익 {income-expense:,}원입니다. 직접 기록한 금액이며 미래 수익 예측이 아닙니다.',
                {'summary': {'income': income, 'expenses': expense, 'net': income-expense}, 'next_page': 'earnings'},
                steps(('수익 기록 확인','completed',f'{len(rows)}건의 사용자 입력 기록을 집계함')))
    if intent == 'clarify':
        return ('needs_input', '어떤 일을 맡길까요? 예: "내 주변 일자리 찾아줘", "기업별 채용조건 확인해줘", "이력서 만들어줘", "수익형 웹사이트 만들어줘".',
                {'next_page': 'assistant'}, steps(('요청 해석','needs_input','지원하는 작업 유형을 알려 주세요.')))
    if intent == 'business_site':
        rows = discover(db, profile, candidate, mode='online')
        eligible = [x for x in rows if x[0].category in ('service', 'digital', 'venture')]
        if not eligible:
            return ('needs_input', '현재 웹 제작에 연결할 서비스 아이디어가 없습니다. 사업 아이디어를 먼저 등록해 주세요.', {},
                    steps(('아이디어 선택','needs_input','적합한 서비스가 등록되어 있지 않음')))
        opp, fit, _, _ = eligible[0]
        html, content_type = draft('business_site', opp, profile)
        t = AgentTask(user_id=user_id, opportunity_id=opp.id, kind='business_site',
                      proposed_action=ACTION_DESCRIPTIONS['business_site'], result_content=html, content_type=content_type)
        db.add(t)
        db.flush()
        return ('draft_ready', f'"{opp.title}" 소개 웹사이트 HTML 초안을 제작했습니다. AI 실행 메뉴에서 검토·승인할 수 있으며, 인터넷에 게시하지 않았습니다.' + (' (데모 사업 아이디어입니다.)' if opp.is_demo else ''),
                {'task_id':t.id, 'next_page':'agent', 'demo':opp.is_demo},
                steps(('역량 및 사업 아이디어 매칭','completed','내부 등록 아이디어에서 적합도 비교'),
                      ('웹사이트 HTML 초안 생성','completed','HTML 문서 내부 생성'),
                      ('사용자 검토','awaiting_approval','게시·도메인 연결 없음')))
    jobs_only = intent in ('application', 'recruitment')
    mode = allowed_mode(text)
    if mode == 'offline' and not profile.region:
        return ('needs_input', '근처 일거리를 찾으려면 프로필에 활동 지역을 먼저 등록해 주세요. 현재 위치는 임의로 추정하지 않습니다.',
                {'next_page': 'profile'}, steps(('활동 지역 확인','needs_input','지역 정보 미입력')))
    rows = discover(db, profile, candidate, mode=mode, jobs_only=jobs_only)
    if intent == 'recruitment':
        real = [x for x in rows if not x[0].is_demo]
        if not real:
            return ('needs_input', '등록된 실제 기업 채용공고가 없습니다. 고용24 인증 API 또는 검증된 채용공고가 연결되어야 기업별 일정을 확인할 수 있습니다.',
                    {'next_page':'recruitments'},
                    steps(('기업 공고 조회','completed','등록된 공고 데이터 검색'),
                          ('채용 일정 확인','needs_input','검증된 공고 원본 필요')))
        out=[source_item(*entry, profile, candidate) for entry in real[:5]]
        return ('completed', f'{len(real)}개의 기업 공고가 등록되어 있습니다. 아래 결과는 마지막 수집 데이터이며 실시간 접수 가능 여부는 기업 원본을 확인해야 합니다.',
                {'items':out, 'next_page':'recruitments'},
                steps(('기업 공고 검색','completed','DB 등록 공고만 조회'),
                      ('접수 일정·자격 비교','completed','검증 상태와 불확실성 표시')))
    if intent == 'application':
        resume=db.scalar(select(Resume).where(Resume.user_id == user_id))
        if not resume or not resume.full_name.strip():
            return ('needs_input', '지원서를 만들려면 실제 이름·경력·학력 정보를 이력서 메뉴에 입력해 주세요. 임의 경력은 생성하지 않습니다.',
                    {'next_page':'applications'}, steps(('이력서 확인','needs_input','기본 이력서 입력 필요')))
        matched=[]
        for opp, fit, detail, st in rows:
            allowed, reason=valid_real_job(opp,detail,profile,candidate)
            if allowed:
                matched.append((opp,fit,detail,st))
        if not matched:
            return ('needs_input','현재 등록된 공고 중 마감·지원조건이 확인되어 서류를 맞춤 제작할 수 있는 실제 공고가 없습니다. 먼저 공식 공고를 확인하거나 등록해 주세요.',
                    {'next_page':'recruitments'},
                    steps(('기업 공고 확인','completed','등록 공고 및 지원자 조건 점검'),
                          ('지원서 생성','needs_input','검증된 접수기간 내 공고 없음')))
        opp, fit, detail, st = matched[0]
        docs, letter = compose_resume(resume,profile,opp)
        application=JobApplication(user_id=user_id,opportunity_id=opp.id,employer_name=detail.employer_name,
                                   title=opp.title,source_url=opp.source_url,resume_snapshot=docs,cover_letter=letter)
        db.add(application)
        db.flush()
        return ('draft_ready', f'{detail.employer_name}의 "{opp.title}" 지원서 초안을 준비했습니다. 채용조건은 원본 재확인이 필요하며, 기업에 제출하지 않았습니다. 이력서·지원 관리 메뉴에서 검토해 주세요.',
                {'application_id':application.id,'next_page':'applications','source_url':opp.source_url},
                steps(('공고·지원조건 검증','completed','검증 기록 및 접수기간 확인'),
                      ('기본 이력서 대조','completed','사용자가 제공한 사실만 사용'),
                      ('기업별 지원서 생성','completed','이력서·자기소개서 초안'),
                      ('사용자 검토','awaiting_approval','기업 미제출')))
    public=[source_item(*entry,profile,candidate) for entry in rows[:7]]
    real_count=sum(1 for x in public if not x['demo'] and x['verified'])
    if not public:
        return ('completed','현재 저장된 조건에 부합하는 기회가 없습니다. 실제 신규 채용공고를 조회하려면 공식 데이터 연동이 필요합니다.',
                {'items':[], 'next_page':'search'}, steps(('역량 대조','completed','일치하는 등록 기회 없음')))
    intro=(f'등록된 조건과 일치하는 항목 {len(public)}개를 찾았습니다. 운영자가 검증 표시한 외부 공고 {real_count}개입니다. 나머지는 미검증 공고 또는 데모 예시입니다.'
           ' 실시간 주변 일자리 검색은 아직 연결되지 않았습니다.')
    return ('completed', intro, {'items':public,'next_page':'search'},
            steps(('프로필 확인','completed','보유 역량·시간·예산 확인'),
                  ('기회 탐색','completed','등록된 공고 및 사업 아이디어 검색'),
                  ('조건 매칭','completed','적합도, 출처, 데모 여부 구분')))


def conversation_for(db: Session, user_id: str, conversation_id: str) -> AssistantConversation:
    conv=db.scalar(select(AssistantConversation).where(AssistantConversation.id==conversation_id,AssistantConversation.user_id==user_id))
    if conv is None:
        raise HTTPException(404,'대화를 찾을 수 없습니다.')
    return conv


def message_view(m):
    return {'id':m.id,'role':m.role,'body':m.body,'created_at':m.created_at}


def run_view(r):
    return {'id':r.id,'intent':r.intent,'status':r.status,'steps':r.steps,'results':r.results,
            'created_at':r.created_at}


@router.get('/conversations')
def list_conversations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows=db.scalars(select(AssistantConversation).where(AssistantConversation.user_id==user.id)
                    .order_by(AssistantConversation.updated_at.desc()).limit(30)).all()
    return {'conversations':[{'id':c.id,'title':c.title,'updated_at':c.updated_at} for c in rows]}


@router.post('/conversations',status_code=201)
def create_conversation(user: User = Depends(current_user),db: Session = Depends(get_db)):
    conv=AssistantConversation(user_id=user.id)
    db.add(conv)
    db.commit()
    return {'id':conv.id,'title':conv.title}


@router.get('/conversations/{conversation_id}')
def get_conversation(conversation_id: str,user: User=Depends(current_user),db: Session=Depends(get_db)):
    conv=conversation_for(db,user.id,conversation_id)
    messages=db.scalars(select(AssistantMessage).where(AssistantMessage.user_id==user.id,AssistantMessage.conversation_id==conv.id)
                        .order_by(AssistantMessage.created_at,AssistantMessage.id).limit(200)).all()
    runs=db.scalars(select(AssistantRun).where(AssistantRun.user_id==user.id,AssistantRun.conversation_id==conv.id)
                    .order_by(AssistantRun.created_at,AssistantRun.id).limit(100)).all()
    return {'conversation':{'id':conv.id,'title':conv.title},'messages':[message_view(m) for m in messages],
            'runs':[run_view(r) for r in runs]}


@router.post('/conversations/{conversation_id}/messages',status_code=201)
def send_message(conversation_id: str,body: MessageIn,user: User=Depends(current_user),db: Session=Depends(get_db)):
    conv=conversation_for(db,user.id,conversation_id)
    message=body.message.strip()
    if len(message)<2:
        raise HTTPException(422,'내용을 입력해 주세요.')
    # Avoid accidental excessive runs and hidden costs.
    previous=db.scalars(select(AssistantMessage).where(AssistantMessage.conversation_id==conv.id,AssistantMessage.user_id==user.id)
                        .order_by(AssistantMessage.created_at.desc()).limit(201)).all()
    if len(previous)>=200:
        raise HTTPException(409,'대화 최대 길이에 도달했습니다. 새 대화를 시작해 주세요.')
    db.add(AssistantMessage(conversation_id=conv.id,user_id=user.id,role='user',body=message))
    intent=intent_for(message)
    try:
        run_status, reply, result, plan=execute(db,user.id,message,intent)
    except Exception:
        db.rollback()
        raise
    run=AssistantRun(conversation_id=conv.id,user_id=user.id,intent=intent,status=run_status,steps=plan,results=result)
    db.add(run)
    db.add(AssistantMessage(conversation_id=conv.id,user_id=user.id,role='assistant',body=reply))
    if conv.title=='새 대화':
        conv.title=message[:80]
    conv.updated_at=now()
    db.commit()
    return {'reply':reply,'run':run_view(run),'conversation_id':conv.id}
