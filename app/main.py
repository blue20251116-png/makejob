from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .agents import ACTION_DESCRIPTIONS, draft, personal_draft
from .config import settings
from .db import Base, add_missing_columns, engine, get_db
from .ingestion import import_one, seed_demo
from .models import AgentMemory, AgentTask, Approval, Earning, Opportunity, Profile, Project, User, Resume, JobApplication, now
from .schemas import DecisionIn, EarningIn, ImportIn, LoginIn, ProfileIn, RegisterIn, TaskIn, Work24SyncIn, ResumeIn, ApplicationCreateIn, ApplicationSubmissionIn
from .scoring import score
from . import personalize, sources
from .resumes import compose_resume
from .security import current_user, hash_password, make_token, verify_password
from .recruitment_api import router as recruitment_router
from .assistant_api import router as assistant_router
from .agent_api import router as agent_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    add_missing_columns(engine)
    if settings.env != 'production':
        from .db import SessionLocal
        with SessionLocal() as db:
            seed_demo(db)
    stop_sync = sources.start_scheduler() if settings.env != 'test' else None
    yield
    if stop_sync:
        stop_sync.set()


app = FastAPI(title='MAKEJOB · AI 수익활동 에이전트', version='0.5.0', lifespan=lifespan)
app.include_router(recruitment_router)
app.include_router(assistant_router)
app.include_router(agent_router)
if settings.allowed_origins:
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.allowed_origins), allow_credentials=False, allow_methods=['GET','POST','PUT','DELETE'], allow_headers=['Authorization','Content-Type'])


@app.get('/api/health')
def health():
    return {'ok': True, 'service': 'makejob', 'env': settings.env}


@app.post('/api/auth/register', status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    email = body.email.lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, '이미 가입된 이메일입니다.')
    user = User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
        db.add(Profile(user_id=user.id))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, '이미 가입된 이메일입니다.')
    return {'access_token': make_token(user.id), 'token_type': 'bearer', 'email': user.email}


@app.post('/api/auth/login')
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower().strip()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, '이메일 또는 비밀번호를 확인하세요.')
    return {'access_token': make_token(user.id), 'token_type': 'bearer', 'email': user.email}


@app.get('/api/me')
def me(user: User = Depends(current_user)):
    return {'id': user.id, 'email': user.email, 'created_at': user.created_at}


@app.get('/api/profile')
def get_profile(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.scalar(select(Profile).where(Profile.user_id == user.id))
    if not p:
        raise HTTPException(404, '프로필을 찾을 수 없습니다.')
    return ProfileIn.model_validate(p, from_attributes=True).model_dump()


@app.put('/api/profile')
def put_profile(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.scalar(select(Profile).where(Profile.user_id == user.id))
    if not p:
        p = Profile(user_id=user.id)
        db.add(p)
    for key, value in body.model_dump().items():
        setattr(p, key, value)
    db.commit()
    return {'saved': True}


def as_opportunity(opp: Opportunity, matching: dict | None):
    return {'id': opp.id, 'title': opp.title, 'description': opp.description, 'category': opp.category,
            'mode': opp.mode, 'region': opp.region, 'skills': opp.skills, 'min_hours_per_day': opp.min_hours_per_day,
            'startup_cost_krw': opp.startup_cost_krw, 'pay_min_krw': opp.pay_min_krw,
            'pay_max_krw': opp.pay_max_krw, 'pay_basis': opp.pay_basis, 'source_name': opp.source_name,
            'source_url': opp.source_url, 'is_demo': opp.is_demo, 'is_verified': opp.is_verified,
            'verified_at': opp.verified_at, 'deadline': opp.deadline, 'risk_flags': opp.risk_flags, 'match': matching}


@app.get('/api/opportunities')
def opportunities(mode: str = 'any', include_demo: bool = True, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if mode not in ('any', 'online', 'offline'):
        raise HTTPException(422, '허용되지 않은 검색 모드입니다.')
    p = db.scalar(select(Profile).where(Profile.user_id == user.id))
    stmt = select(Opportunity).where(Opportunity.visible_clause(user.id))
    if not include_demo or settings.env == 'production':
        stmt = stmt.where(Opportunity.is_demo.is_(False))
    rows = db.scalars(stmt.order_by(Opportunity.created_at.desc()).limit(500)).all()
    taste = personalize.taste(db, user.id)
    results = []
    for o in rows:
        if mode != 'any' and o.mode not in (mode, 'hybrid'):
            continue
        result = score(p, o)
        if result is not None:
            results.append(as_opportunity(o, personalize.personalize(result, o, taste)))
    results.sort(key=lambda row: (-row['match']['rank'], row['is_demo'], not row['is_verified']))
    return {'opportunities': results[:100], 'count': len(results), 'disclaimer': '추천 점수는 개인 조건의 적합도입니다. 매출 또는 채용을 보장하지 않습니다.'}


def admin_allowed(admin_key: str | None):
    import hmac
    if not settings.admin_import_key or not admin_key or not hmac.compare_digest(admin_key, settings.admin_import_key):
        raise HTTPException(403, '관리자 키가 필요합니다.')


@app.post('/api/admin/opportunities/import')
def import_opportunities(body: ImportIn, x_admin_key: str | None = Header(None), db: Session = Depends(get_db)):
    admin_allowed(x_admin_key)
    try:
        rows = [import_one(item) for item in body.opportunities]
    except ValueError as e:
        raise HTTPException(422, str(e))
    db.add_all(rows)
    db.commit()
    return {'imported': len(rows), 'ids': [o.id for o in rows], 'verified': False,
            'note': '출처 유무만 확인했습니다. 실제 공고와 계약 조건은 별도 검증이 필요합니다.'}


@app.post('/api/admin/work24/sync')
def sync_work24(body: Work24SyncIn, x_admin_key: str | None = Header(None), db: Session = Depends(get_db)):
    """Credential-gated, user-triggered official API sync; NEVER an unpermitted scrape."""
    import httpx
    from .work24 import fetch_work24
    admin_allowed(x_admin_key)
    if not settings.work24_api_key:
        raise HTTPException(503, '고용24 공식 API 인증키가 설정되지 않았습니다.')
    try:
        results = fetch_work24(settings.work24_api_key, body)
    except (httpx.HTTPError, ValueError) as e:
        raise HTTPException(502, '고용24 API 요청 또는 응답 검증에 실패했습니다.')
    count, skipped = 0, 0
    for row in results:
        if db.scalar(select(Opportunity.id).where(Opportunity.source_url == row.source_url)):
            skipped += 1
            continue
        db.add(import_one(row))
        count += 1
    db.commit()
    return {'imported': count, 'duplicates_skipped': skipped, 'verified': False,
            'notice': '공식 API를 통해 가져왔으나 개별 근무조건은 원본 재확인 필요. 시간은 보수적 필터용 기본값입니다.'}


class SourceSyncIn(BaseModel):
    keyword: str = Field(default='', max_length=100)


@app.post('/api/admin/sources/sync')
def sync_sources(body: SourceSyncIn, x_admin_key: str | None = Header(None)):
    """Import now from every job source with an API key (also runs on a schedule)."""
    admin_allowed(x_admin_key)
    if not sources.configured():
        raise HTTPException(503, '연결된 공고 API 키가 없습니다. ROCKETPUNCH_API_KEY를 설정하세요.')
    return {'report': sources.sync_all(body.keyword.strip()), 'verified': False}


@app.post('/api/admin/opportunities/{opp_id}/verify')
def verify_opportunity(opp_id: str, x_admin_key: str | None = Header(None), db: Session = Depends(get_db)):
    admin_allowed(x_admin_key)
    opp = db.get(Opportunity, opp_id)
    if not opp or opp.is_demo or not opp.source_url:
        raise HTTPException(404, '검증할 공고가 없습니다.')
    if opp.risk_flags:
        raise HTTPException(409, '위험 신호가 있는 공고는 검증할 수 없습니다.')
    opp.is_verified, opp.verified_at = True, now()
    db.commit()
    return {'verified': True, 'note': '관리자 수동 원본 확인을 전제로 하는 표시입니다.'}


@app.post('/api/tasks', status_code=201)
def create_task(body: TaskIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.scalar(select(Profile).where(Profile.user_id == user.id))
    opp = db.get(Opportunity, body.opportunity_id)
    if not opp or not opp.visible_to(user.id) or score(p, opp) is None:
        raise HTTPException(404, '현재 조건에서 이용 가능한 기회가 아닙니다.')
    if body.external_llm_consent:
        about = [m.text for m in db.scalars(select(AgentMemory).where(AgentMemory.user_id == user.id))]
        text, content_type = personal_draft(body.kind, opp, p, about)
    else:
        text, content_type = draft(body.kind, opp, p)
    task = AgentTask(user_id=user.id, opportunity_id=opp.id, kind=body.kind,
                     proposed_action=ACTION_DESCRIPTIONS[body.kind], result_content=text, content_type=content_type)
    db.add(task)
    db.commit()
    return task_view(task)


def task_view(t: AgentTask):
    return {'id': t.id, 'kind': t.kind, 'status': t.status, 'opportunity_id': t.opportunity_id,
            'proposed_action': t.proposed_action, 'result_content': t.result_content,
            'content_type': t.content_type, 'created_at': t.created_at, 'approved_at': t.approved_at,
            'external_submitted': False, 'external_published': False}


@app.get('/api/tasks')
def tasks(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AgentTask).where(AgentTask.user_id == user.id).order_by(AgentTask.created_at.desc()).limit(100)).all()
    return {'tasks': [task_view(t) for t in rows]}


@app.post('/api/tasks/{task_id}/decision')
def task_decision(task_id: str, body: DecisionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = db.scalar(select(AgentTask).where(AgentTask.id == task_id, AgentTask.user_id == user.id))
    if not t:
        raise HTTPException(404, '작업이 없습니다.')
    if t.status != 'awaiting_approval':
        raise HTTPException(409, '이미 처리된 작업입니다.')
    t.status = 'completed' if body.decision == 'approved' else 'rejected'
    t.approved_at = now() if body.decision == 'approved' else None
    db.add(Approval(task_id=t.id, user_id=user.id, decision=body.decision))
    personalize.record(db, user.id, t.opportunity_id, 1 if body.decision == 'approved' else -1, 'task')
    project = None
    if body.decision == 'approved' and t.kind == 'business_site':
        opp = db.get(Opportunity, t.opportunity_id)
        project = Project(user_id=user.id, task_id=t.id, title=opp.title if opp else '서비스 웹사이트', html=t.result_content)
        db.add(project)
    db.commit()
    return {'task': task_view(t), 'project_id': project.id if project else None,
            'message': '내부 제작물이 승인되었습니다. 외부 게시·제출은 수행되지 않았습니다.'}


@app.get('/api/projects')
def projects(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Project).where(Project.user_id == user.id).order_by(Project.created_at.desc()).limit(100)).all()
    return {'projects': [{'id': p.id, 'title': p.title, 'state': p.state, 'created_at': p.created_at} for p in rows]}


@app.get('/api/projects/{project_id}/download')
def download_project(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user.id))
    if not project:
        raise HTTPException(404, '프로젝트가 없습니다.')
    return Response(content=project.html, media_type='text/html', headers={'Content-Disposition': 'attachment; filename="makejob-site.html"', 'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "default-src 'none'; sandbox"})


@app.post('/api/earnings', status_code=201)
def add_earning(body: EarningIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.project_id:
        project = db.scalar(select(Project).where(Project.id == body.project_id, Project.user_id == user.id))
        if not project:
            raise HTTPException(404, '본인 프로젝트가 아닙니다.')
    earning = Earning(user_id=user.id, **body.model_dump())
    db.add(earning)
    db.commit()
    return {'id': earning.id, 'saved': True}


@app.get('/api/earnings')
def earnings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Earning).where(Earning.user_id == user.id).order_by(Earning.occurred_at.desc()).limit(500)).all()
    income = sum(x.amount_krw for x in rows if x.kind == 'income')
    expenses = sum(x.amount_krw for x in rows if x.kind == 'expense')
    return {'items': [{'id': x.id, 'description': x.description, 'kind': x.kind, 'amount_krw': x.amount_krw, 'occurred_at': x.occurred_at} for x in rows],
            'summary': {'income_krw': income, 'expenses_krw': expenses, 'net_krw': income - expenses},
            'note': '직접 기록한 금액만 합산합니다. 미래 수익 예측이 아닙니다.'}



@app.get('/api/resume')
def get_resume(user: User = Depends(current_user), db: Session = Depends(get_db)):
    item = db.scalar(select(Resume).where(Resume.user_id == user.id))
    if item is None:
        return {'full_name':'', 'contact_email':user.email, 'contact_phone':'', 'headline':'', 'summary':'', 'experience':[], 'education':[], 'projects':[]}
    return ResumeIn.model_validate(item, from_attributes=True).model_dump()


@app.put('/api/resume')
def update_resume(body: ResumeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    item = db.scalar(select(Resume).where(Resume.user_id == user.id))
    if item is None:
        item = Resume(user_id=user.id)
        db.add(item)
    data = body.model_dump()
    for key, value in data.items():
        setattr(item, key, value)
    db.commit()
    return {'saved':True, 'notice':'제공한 사실만 저장됩니다. 외부 기업에 전송하지 않았습니다.'}


def application_view(item: JobApplication):
    return {'id':item.id, 'opportunity_id':item.opportunity_id, 'title':item.title,
            'employer_name':item.employer_name, 'source_url':item.source_url, 'status':item.status,
            'resume_snapshot':item.resume_snapshot, 'cover_letter':item.cover_letter,
            'approved_at':item.approval_at, 'user_reported_submission_at':item.user_reported_submission_at,
            'created_at':item.created_at, 'submitted_by_makejob':False}


@app.post('/api/applications', status_code=201)
def prepare_application(body: ApplicationCreateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    profile = db.scalar(select(Profile).where(Profile.user_id == user.id))
    resume = db.scalar(select(Resume).where(Resume.user_id == user.id))
    if not resume:
        raise HTTPException(422, '이력서에 이름·연락처·실제 경력을 먼저 작성해 주세요.')
    opp = db.get(Opportunity, body.opportunity_id)
    if not opp or not opp.visible_to(user.id) or opp.category != 'job' or score(profile, opp) is None:
        raise HTTPException(422, '현재 지원 가능한 구직 공고가 아닙니다.')
    docs, letter = compose_resume(resume, profile, opp)
    record = JobApplication(user_id=user.id, opportunity_id=opp.id,
                            employer_name=body.employer_name.strip(), source_url=opp.source_url,
                            title=opp.title, resume_snapshot=docs, cover_letter=letter)
    db.add(record)
    db.commit()
    return application_view(record)


@app.get('/api/applications')
def list_applications(user: User = Depends(current_user), db: Session = Depends(get_db)):
    entries = db.scalars(select(JobApplication).where(JobApplication.user_id == user.id)
                        .order_by(JobApplication.created_at.desc()).limit(100)).all()
    return {'applications':[application_view(i) for i in entries],
            'notice':'MAKEJOB이 실제 회사에 지원서를 전송한 내역이 아닙니다.'}


def own_application(app_id: str, user: User, db: Session) -> JobApplication:
    item = db.scalar(select(JobApplication).where(JobApplication.id == app_id, JobApplication.user_id == user.id))
    if not item:
        raise HTTPException(404, '지원 기록을 찾을 수 없습니다.')
    return item


@app.get('/api/applications/{app_id}/download')
def download_application(app_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    item = own_application(app_id, user, db)
    document = item.resume_snapshot + '\n\n---\n\n' + item.cover_letter
    return Response(document, media_type='text/markdown', headers={
        'Content-Disposition':'attachment; filename="makejob-application.md"',
        'X-Content-Type-Options':'nosniff', 'Cache-Control':'no-store'})


@app.post('/api/applications/{app_id}/decision')
def decide_application(app_id: str, body: DecisionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    item = own_application(app_id, user, db)
    if item.status != 'awaiting_approval':
        raise HTTPException(409, '이미 검토한 지원서입니다.')
    item.status = 'ready_for_manual_submission' if body.decision == 'approved' else 'rejected'
    item.approval_at = now() if body.decision == 'approved' else None
    personalize.record(db, user.id, item.opportunity_id, 1 if body.decision == 'approved' else -1, 'application')
    db.commit()
    return {'application':application_view(item), 'message':'승인이 완료되어도 실제 외부 제출은 일어나지 않습니다.'}


@app.post('/api/applications/{app_id}/mark-submitted')
def mark_application_submitted(app_id: str, body: ApplicationSubmissionIn,
                               user: User = Depends(current_user), db: Session = Depends(get_db)):
    item = own_application(app_id, user, db)
    opp = db.get(Opportunity, item.opportunity_id)
    if item.status != 'ready_for_manual_submission':
        raise HTTPException(409, '먼저 지원서 초안을 승인해 주세요.')
    if not opp or opp.is_demo or not item.source_url:
        raise HTTPException(422, '데모 공고 또는 원본이 없는 공고는 실제 제출로 기록할 수 없습니다.')
    item.status = 'user_reported_submitted'
    item.user_reported_receipt = body.receipt_reference
    item.user_reported_submission_at = now()
    db.commit()
    return {'application':application_view(item), 'message':'사용자가 외부 제출했다고 기록했습니다. MAKEJOB은 제출·접수 여부를 직접 검증하지 않았습니다.'}

STATIC = Path(__file__).parent / 'static'
app.mount('/static', StaticFiles(directory=STATIC), name='static')


@app.get('/')
def root():
    return FileResponse(STATIC / 'index.html')
