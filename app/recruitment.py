"""Source-attributed recruitment facts, separate from generic opportunity scoring.
A checked listing is not a promise of vacancy or an employer eligibility decision.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base
from .models import uid, now

KST = ZoneInfo('Asia/Seoul')
EDUCATION_LEVELS = {'middle': 1, 'high': 2, 'associate': 3, 'bachelor': 4, 'master': 5, 'doctorate': 6}


class RecruitmentDetail(Base):
    __tablename__ = 'recruitment_details'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    opportunity_id: Mapped[str] = mapped_column(ForeignKey('opportunities.id'), unique=True, index=True)
    employer_name: Mapped[str] = mapped_column(String(120))
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deadline_kind: Mapped[str] = mapped_column(String(20), default='unknown')
    min_experience_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    education_min: Mapped[str | None] = mapped_column(String(20), nullable=True)
    required_skills: Mapped[list] = mapped_column(JSON, default=list)
    required_certifications: Mapped[list] = mapped_column(JSON, default=list)
    preferred_conditions: Mapped[list] = mapped_column(JSON, default=list)
    required_documents: Mapped[list] = mapped_column(JSON, default=list)
    selection_stages: Mapped[list] = mapped_column(JSON, default=list)
    application_method: Mapped[str] = mapped_column(String(30), default='unknown')
    notes: Mapped[str] = mapped_column(Text, default='')
    source_url: Mapped[str] = mapped_column(Text)
    source_kind: Mapped[str] = mapped_column(String(24), default='manual_review')
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CandidateFacts(Base):
    __tablename__ = 'candidate_facts'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), primary_key=True)
    experience_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    education_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


def aware(dt):
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def recruitment_status(item, at=None):
    if item is None:
        return 'unverified'
    at = at or datetime.now(timezone.utc)
    if item.closes_at and aware(item.closes_at) < at:
        return 'closed'  # Closed even if source was checked previously.
    if item.starts_at and aware(item.starts_at) > at:
        return 'upcoming'
    if at - aware(item.checked_at) > timedelta(hours=24):
        return 'recheck_required'
    if item.deadline_kind in ('rolling', 'until_filled'):
        return 'recheck_required'  # Can close without notice.
    if item.deadline_kind == 'fixed' and item.closes_at:
        return 'within_window'  # Not a guarantee that the role remains open.
    return 'unknown'


def qualification_result(item, profile, candidate, status):
    if item is None:
        return {'status': 'needs_confirmation', 'reasons': ['기업별 상세 지원 조건 미확인']}
    reasons, blocking = [], False
    if status == 'closed':
        reasons.append('지원 마감일 경과'); blocking = True
    elif status != 'within_window':
        reasons.append('접수 일정 또는 최신 공고 재확인 필요')
    if item.min_experience_months is not None:
        if candidate is None or candidate.experience_months is None:
            reasons.append('지원자의 경력 개월 수 미입력')
        elif candidate.experience_months < item.min_experience_months:
            reasons.append(f'최소 경력 {item.min_experience_months}개월 조건 미충족'); blocking = True
    if item.education_min:
        if candidate is None or not candidate.education_level:
            reasons.append('지원자의 학력 수준 미입력')
        elif EDUCATION_LEVELS.get(candidate.education_level, 0) < EDUCATION_LEVELS[item.education_min]:
            reasons.append(f'최소 학력 {item.education_min} 조건 미충족'); blocking = True
    skills = {s.casefold() for s in (profile.skills if profile else [])}
    certs = {s.casefold() for s in (profile.certifications if profile else [])}
    for s in item.required_skills:
        if s.casefold() not in skills:
            reasons.append(f'필수 기술 확인 필요: {s}')
    for c in item.required_certifications:
        if c.casefold() not in certs:
            reasons.append(f'필수 자격증 확인 필요: {c}')
    if not any((item.min_experience_months is not None, item.education_min, item.required_skills, item.required_certifications)):
        reasons.append('필수 채용 자격 정보가 충분하지 않습니다.')
    return {'status': 'not_eligible' if blocking else 'needs_confirmation' if reasons else 'potentially_eligible',
            'reasons': reasons or ['기재된 정형 조건에 충돌 없음. 최종 자격은 기업이 판단합니다.']}


def view(opp, detail, profile=None, candidate=None, at=None):
    status = recruitment_status(detail, at)
    eligibility = qualification_result(detail, profile, candidate, status)
    return {
        'opportunity_id': opp.id, 'title': opp.title,
        'employer_name': detail.employer_name if detail else None,
        'source_url': detail.source_url if detail else opp.source_url,
        'source_name': opp.source_name, 'is_demo': opp.is_demo,
        'reviewed_from_source': bool(detail),
        'checked_at': aware(detail.checked_at) if detail else None,
        'source_kind': detail.source_kind if detail else None,
        'status': status, 'eligibility': eligibility,
        'starts_at': aware(detail.starts_at) if detail else None,
        'closes_at': aware(detail.closes_at) if detail else aware(opp.deadline),
        'deadline_kind': detail.deadline_kind if detail else 'unknown',
        'min_experience_months': detail.min_experience_months if detail else None,
        'education_min': detail.education_min if detail else None,
        'required_skills': detail.required_skills if detail else [],
        'required_certifications': detail.required_certifications if detail else [],
        'preferred_conditions': detail.preferred_conditions if detail else [],
        'required_documents': detail.required_documents if detail else [],
        'selection_stages': detail.selection_stages if detail else [],
        'application_method': detail.application_method if detail else 'unknown',
        'notes': detail.notes if detail else '',
        'ready_for_automated_submission': False,
        'notice': '원본 접수 페이지에서 반드시 최신 상태를 확인하세요. MAKEJOB은 회사에 자동 제출하지 않습니다.'
    }
