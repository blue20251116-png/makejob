"""Transparent deterministic ranking. A high match score is NOT an earnings forecast."""
from datetime import datetime, timezone
from .models import Opportunity, Profile


WEIGHTS = {'skills': 25, 'demand': 20, 'conditions': 20, 'pay': 15, 'startup': 10, 'preference': 10}


def score(profile: Profile, opp: Opportunity) -> dict | None:
    if opp.deadline:
        d = opp.deadline.replace(tzinfo=timezone.utc) if opp.deadline.tzinfo is None else opp.deadline
        if d < datetime.now(timezone.utc):
            return None
    if opp.risk_flags:
        return None
    if opp.certification and opp.certification.lower() not in [x.lower() for x in profile.certifications]:
        return None
    if profile.available_hours_per_day < opp.min_hours_per_day or profile.budget_krw < opp.startup_cost_krw:
        return None
    if profile.mode == 'online' and opp.mode == 'offline':
        return None
    if profile.mode == 'offline' and opp.mode == 'online':
        return None
    if opp.mode == 'offline' and opp.region not in ('전국', '') and profile.region:
        if opp.region.casefold() not in profile.region.casefold() and profile.region.casefold() not in opp.region.casefold():
            return None

    skills = {x.casefold() for x in profile.skills}
    needed = {x.casefold() for x in opp.skills}
    skill_ratio = len(skills & needed) / len(needed) if needed else 0.7
    a = round(WEIGHTS['skills'] * skill_ratio)
    # Demand is NOT assumed from AI guesswork. Verification gives a modest signal;
    # demo examples do not receive the verification bonus.
    b = 16 if opp.is_verified and not opp.is_demo else 5
    cond = 1.0 if profile.available_hours_per_day >= opp.min_hours_per_day * 2 else 0.75
    c = round(WEIGHTS['conditions'] * cond)
    # Income isn't predicted for opportunities without source-backed actual pay data.
    d = 11 if opp.pay_min_krw is not None and opp.is_verified else 5
    e = round(WEIGHTS['startup'] * (1 - opp.startup_cost_krw / max(profile.budget_krw, 1))) if opp.startup_cost_krw > 0 else 10
    f = 10 if profile.mode in ('any', opp.mode) or opp.mode == 'hybrid' else 6
    if profile.urgency == 'now' and opp.category == 'venture':
        f = max(0, f - 5)
    parts = {'skills': a, 'demand': b, 'conditions': c, 'pay': d, 'startup': e, 'preference': f}
    matched = sorted(skills & needed)
    return {'score': sum(parts.values()), 'breakdown': parts, 'matched_skills': matched,
            'explanation': f"보유 역량 {len(matched)}개 일치 · 시간/예산 적합 · 수요 확인 수준 {'검증됨' if opp.is_verified else '미검증'}",
            'is_income_forecast': False}
