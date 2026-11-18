"""Recruitment calendar, eligibility, source reviews, and Work24 detail adapter."""
from datetime import datetime, timezone
import hmac
from typing import Literal
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from .config import settings
from .db import get_db
from .models import Opportunity, Profile, User
from .recruitment import RecruitmentDetail, CandidateFacts, EDUCATION_LEVELS, aware, view
from .security import current_user

router = APIRouter(prefix='/api', tags=['recruitment'])


class CandidateFactsIn(BaseModel):
    experience_months: int | None = Field(default=None, ge=0, le=900)
    education_level: Literal['middle','high','associate','bachelor','master','doctorate'] | None = None


class RecruitmentReviewIn(BaseModel):
    employer_name: str = Field(min_length=2, max_length=120)
    starts_at: datetime | None = None
    closes_at: datetime | None = None
    deadline_kind: Literal['fixed','rolling','until_filled','unknown'] = 'unknown'
    min_experience_months: int | None = Field(default=None, ge=0, le=900)
    education_min: Literal['middle','high','associate','bachelor','master','doctorate'] | None = None
    required_skills: list[str] = Field(default_factory=list, max_length=30)
    required_certifications: list[str] = Field(default_factory=list, max_length=30)
    preferred_conditions: list[str] = Field(default_factory=list, max_length=30)
    required_documents: list[str] = Field(default_factory=list, max_length=30)
    selection_stages: list[str] = Field(default_factory=list, max_length=20)
    application_method: Literal['website','email','in_person','post','unknown'] = 'unknown'
    notes: str = Field(default='', max_length=2500)
    confirmed_against_source: Literal[True]

    @field_validator('required_skills','required_certifications','preferred_conditions','required_documents','selection_stages')
    @classmethod
    def normalize_list(cls, items):
        return list(dict.fromkeys(x.strip()[:120] for x in items if x.strip()))

    @field_validator('starts_at','closes_at')
    @classmethod
    def timezone_required(cls, dt):
        if dt and dt.tzinfo is None:
            raise ValueError('접수 일시는 시간대(+09:00 등)를 포함해야 합니다.')
        return dt

    @model_validator(mode='after')
    def timeline_consistent(self):
        if self.deadline_kind == 'fixed' and not self.closes_at:
            raise ValueError('마감일 고정 공고는 마감 일시가 반드시 필요합니다.')
        if self.starts_at and self.closes_at and self.starts_at > self.closes_at:
            raise ValueError('접수 시작일이 마감일보다 늦습니다.')
        return self


def admin_allowed(key):
    if not settings.admin_import_key or not key or not hmac.compare_digest(key, settings.admin_import_key):
        raise HTTPException(403, '관리자 키가 필요합니다.')


def find_recruitment(opp_id, db):
    return db.scalar(select(RecruitmentDetail).where(RecruitmentDetail.opportunity_id == opp_id))


@router.get('/qualifications')
def get_qualifications(user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(CandidateFacts, user.id)
    return {'experience_months': row.experience_months if row else None,
            'education_level': row.education_level if row else None}


@router.put('/qualifications')
def put_qualifications(body: CandidateFactsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(CandidateFacts, user.id)
    if row is None:
        row = CandidateFacts(user_id=user.id)
        db.add(row)
    row.experience_months = body.experience_months
    row.education_level = body.education_level
    db.commit()
    return {'saved': True, 'note': '지원자가 직접 입력한 사실이며 기업 검증을 의미하지 않습니다.'}


@router.get('/recruitments')
def list_recruitments(company: str = Query(default='', max_length=100),
                      include_demo: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    profile = db.scalar(select(Profile).where(Profile.user_id == user.id))
    candidate = db.get(CandidateFacts, user.id)
    stmt = select(Opportunity).where(Opportunity.category == 'job', Opportunity.visible_clause(user.id))
    if settings.env == 'production' or not include_demo:
        stmt = stmt.where(Opportunity.is_demo.is_(False))
    entries = db.scalars(stmt.order_by(Opportunity.created_at.desc()).limit(500)).all()
    ids = [x.id for x in entries]
    details = {d.opportunity_id: d for d in db.scalars(select(RecruitmentDetail).where(RecruitmentDetail.opportunity_id.in_(ids))).all()} if ids else {}
    results = [view(o, details.get(o.id), profile, candidate) for o in entries]
    if company:
        keyword = company.casefold().strip()
        results = [r for r in results if keyword in (r['employer_name'] or '').casefold() or keyword in r['title'].casefold()]
    return {'recruitments': results[:100], 'count': len(results),
            'notice': '미검증 또는 24시간 이상 경과한 정보는 원본 재확인이 필요합니다.'}


@router.get('/recruitments/{opp_id}')
def recruitment_detail(opp_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    opp = db.get(Opportunity, opp_id)
    if not opp or not opp.visible_to(user.id) or opp.category != 'job' or (settings.env == 'production' and opp.is_demo):
        raise HTTPException(404, '구직 공고가 없습니다.')
    profile = db.scalar(select(Profile).where(Profile.user_id == user.id))
    return view(opp, find_recruitment(opp_id, db), profile, db.get(CandidateFacts, user.id))


@router.post('/admin/recruitments/{opp_id}/review')
def review_recruitment(opp_id: str, body: RecruitmentReviewIn,
                       x_admin_key: str | None = Header(None), db: Session = Depends(get_db)):
    admin_allowed(x_admin_key)
    opp = db.get(Opportunity, opp_id)
    if not opp or opp.category != 'job' or opp.is_demo or not opp.source_url or opp.risk_flags:
        raise HTTPException(422, '실제 출처가 있는 위험 신호 없는 채용 공고만 검토할 수 있습니다.')
    row = find_recruitment(opp_id, db)
    if row is None:
        row = RecruitmentDetail(opportunity_id=opp_id, source_url=opp.source_url)
        db.add(row)
    values = body.model_dump(exclude={'confirmed_against_source'})
    for key, val in values.items():
        setattr(row, key, aware(val) if key in ("starts_at", "closes_at") else val)
    row.source_url, row.source_kind, row.checked_at = opp.source_url, 'manual_review', datetime.now(timezone.utc)
    db.commit()
    return {'reviewed': True, 'opportunity_id': opp_id,
            'note': '관리자 원본 확인 기록입니다. 기업 접수 중임을 보증하지 않습니다.'}


@router.post('/admin/recruitments/{opp_id}/sync-work24')
def sync_work24_recruitment(opp_id: str, x_admin_key: str | None = Header(None), db: Session = Depends(get_db)):
    """Permitted Work24 API only. No browser scraping or third-party automation."""
    import httpx
    from .work24 import fetch_work24_detail
    admin_allowed(x_admin_key)
    if not settings.work24_api_key:
        raise HTTPException(503, '고용24 승인된 API 키가 없습니다.')
    opp = db.get(Opportunity, opp_id)
    if not opp or opp.category != 'job' or opp.is_demo or not opp.source_url or opp.risk_flags:
        raise HTTPException(422, '고용24 원본 링크가 있는 실제 공고가 필요합니다.')
    try:
        data = fetch_work24_detail(settings.work24_api_key, opp.source_url)
    except (ValueError, httpx.HTTPError):
        raise HTTPException(502, '고용24 상세 공고 확인에 실패했습니다.')
    row = find_recruitment(opp_id, db)
    if row is None:
        row = RecruitmentDetail(opportunity_id=opp_id, source_url=opp.source_url)
        db.add(row)
    for key, value in data.items():
        setattr(row, key, aware(value) if key in ("starts_at", "closes_at") else value)
    row.source_kind, row.checked_at = 'work24_api', datetime.now(timezone.utc)
    row.source_url = opp.source_url
    db.commit()
    return {'synced': True, 'opportunity_id': opp_id, 'note': '공식 상세 API 자료입니다. 채용시 마감·일정 변동·서류 추가 여부는 재확인이 필요합니다.'}
