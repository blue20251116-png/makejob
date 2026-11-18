"""Per-user learning from reactions. Every approve/reject, 'interested'/'not for me' and draft request
nudges how that user's opportunities are ranked and what the agent is told about their taste.

The personal adjustment is kept separate from the transparent base score and is capped, so a few
clicks reorder recommendations without hiding why an opportunity matched.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import Opportunity, PreferenceSignal

HALF_LIFE_DAYS = 30
WINDOW_DAYS = 180
MAX_BOOST = 15
FEATURE_WEIGHT = {'category': 4, 'mode': 3, 'skill': 2}
CATEGORY_KO = {'job': '구직·채용', 'service': '외주·서비스', 'digital': '디지털 상품', 'venture': '직접 창업'}
MODE_KO = {'online': '온라인', 'offline': '오프라인', 'hybrid': '온·오프라인 병행'}


def record(db: Session, user_id: str, opportunity_id: str | None, value: int, source: str) -> None:
    if opportunity_id:
        db.add(PreferenceSignal(user_id=user_id, opportunity_id=opportunity_id, value=1 if value > 0 else -1, source=source))


def features(opp: Opportunity) -> list[str]:
    return [f'category:{opp.category}', f'mode:{opp.mode}'] + [f'skill:{s.casefold()}' for s in (opp.skills or [])]


class Taste:
    def __init__(self, weights: dict[str, float], direct: dict[str, float], counts: dict[str, int] | None = None):
        self.weights = weights  # feature -> decayed sum of reactions
        self.direct = direct    # opportunity id -> decayed sum of reactions to that exact opportunity
        self.counts = counts or {}  # feature -> number of reactions behind it

    def boost(self, opp: Opportunity) -> int:
        total = 0.0
        for f in features(opp):
            w = self.weights.get(f)
            if w:
                total += FEATURE_WEIGHT[f.split(':', 1)[0]] * max(-1.5, min(1.5, w))
        return int(round(max(-MAX_BOOST, min(MAX_BOOST, total))))

    def dismissed(self, opp: Opportunity) -> bool:
        return self.direct.get(opp.id, 0) < 0

    def summary(self) -> dict:
        liked, disliked = [], []
        for f, w in sorted(self.weights.items(), key=lambda kv: -abs(kv[1])):
            kind, value = f.split(':', 1)
            # One reaction says something about the kind of work; a skill or work mode needs a pattern.
            if kind != 'category' and self.counts.get(f, 0) < 2:
                continue
            label = CATEGORY_KO.get(value, value) if kind == 'category' else MODE_KO.get(value, value) if kind == 'mode' else value
            if w >= 0.5 and len(liked) < 6:
                liked.append(label)
            elif w <= -0.5 and len(disliked) < 6:
                disliked.append(label)
        return {'liked': liked, 'disliked': disliked}


def taste(db: Session, user_id: str) -> Taste:
    cutoff = datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)
    rows = db.execute(select(PreferenceSignal, Opportunity)
                      .join(Opportunity, Opportunity.id == PreferenceSignal.opportunity_id)
                      .where(PreferenceSignal.user_id == user_id, PreferenceSignal.created_at >= cutoff)).all()
    weights: dict[str, float] = defaultdict(float)
    direct: dict[str, float] = defaultdict(float)
    counts: dict[str, int] = defaultdict(int)
    now = datetime.now(timezone.utc)
    for signal, opp in rows:
        created = signal.created_at if signal.created_at.tzinfo else signal.created_at.replace(tzinfo=timezone.utc)
        w = signal.value * 0.5 ** ((now - created).days / HALF_LIFE_DAYS)
        direct[opp.id] += w
        for f in features(opp):
            weights[f] += w
            counts[f] += 1
    return Taste(dict(weights), dict(direct), dict(counts))


def personalize(match: dict, opp: Opportunity, t: Taste) -> dict:
    """Add the personal adjustment next to the base score; `rank` is what lists sort by."""
    boost = t.boost(opp)
    out = dict(match, personal_boost=boost, rank=match['score'] + boost - (100 if t.dismissed(opp) else 0))
    if boost:
        out['explanation'] = f"{match['explanation']} · 내 반응 반영 {boost:+d}"
    if t.dismissed(opp):
        out['dismissed'] = True
    return out
