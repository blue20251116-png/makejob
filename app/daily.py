"""Everyday layer of the agent: to-dos, the monthly earning goal, a daily briefing and a calendar export.

All of it is computed from the user's own records; nothing here calls the model, so the briefing
costs nothing and works even when the LLM is unavailable.
"""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from . import personalize
from .models import AgentTask, Earning, JobApplication, Opportunity, PreferenceSignal, Profile, Todo
from .scoring import score

KST = ZoneInfo('Asia/Seoul')
MAX_OPEN_TODOS = 100


def parse_due(raw) -> datetime | None:
    """'YYYY-MM-DD' (end of that day in Korea) or 'YYYY-MM-DDTHH:MM' (Korean time)."""
    if not raw or not isinstance(raw, str):
        return None
    raw = raw.strip()
    for fmt in ('%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M'):
        try:
            return datetime.strptime(raw[:16], fmt).replace(tzinfo=KST).astimezone(timezone.utc)
        except ValueError:
            pass
    try:
        d = datetime.strptime(raw[:10], '%Y-%m-%d').date()
    except ValueError:
        return None
    return datetime.combine(d, time(23, 59, 59), KST).astimezone(timezone.utc)


def aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def open_todos(db: Session, user_id: str) -> list[Todo]:
    rows = db.scalars(select(Todo).where(Todo.user_id == user_id, Todo.done_at.is_(None))).all()
    far = datetime.max.replace(tzinfo=timezone.utc)
    return sorted(rows, key=lambda t: (aware(t.due_at) or far, aware(t.created_at)))


def add_todo(db: Session, user_id: str, title: str, due=None, source='user', opportunity_id: str | None = None) -> Todo | None:
    title = (title or '').strip()[:200]
    if not title:
        return None
    count = db.scalar(select(func.count()).select_from(Todo).where(Todo.user_id == user_id, Todo.done_at.is_(None))) or 0
    if count >= MAX_OPEN_TODOS:
        return None
    todo = Todo(user_id=user_id, title=title, due_at=due if isinstance(due, datetime) else parse_due(due),
                source=source, opportunity_id=opportunity_id)
    db.add(todo)
    db.flush()
    return todo


def todo_view(t: Todo) -> dict:
    due = aware(t.due_at)
    return {'id': t.id, 'title': t.title, 'due_at': due, 'due_label': due_label(due), 'source': t.source,
            'opportunity_id': t.opportunity_id, 'done': t.done_at is not None, 'created_at': t.created_at}


def due_label(due: datetime | None) -> str:
    if not due:
        return ''
    local = due.astimezone(KST)
    days = (local.date() - datetime.now(KST).date()).days
    word = '오늘' if days == 0 else '내일' if days == 1 else f'{days}일 남음' if days > 1 else f'{-days}일 지남'
    clock = '' if (local.hour, local.minute) == (23, 59) else f' {local:%H:%M}'
    return f'{local:%m/%d}{clock} · {word}'


def month_progress(db: Session, user_id: str, profile: Profile | None) -> dict:
    start = datetime.now(KST).replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    rows = db.scalars(select(Earning).where(Earning.user_id == user_id, Earning.occurred_at >= start)).all()
    income = sum(r.amount_krw for r in rows if r.kind == 'income')
    expense = sum(r.amount_krw for r in rows if r.kind == 'expense')
    target = profile.target_monthly_krw if profile else 0
    return {'month': datetime.now(KST).strftime('%Y-%m'), 'income_krw': income, 'expenses_krw': expense,
            'net_krw': income - expense, 'target_krw': target,
            'percent': min(100, round((income - expense) * 100 / target)) if target > 0 and income > expense else 0}


def briefing(db: Session, user_id: str) -> dict:
    """What deserves attention today, from the user's own data."""
    now = datetime.now(timezone.utc)
    profile = db.scalar(select(Profile).where(Profile.user_id == user_id))
    todos = open_todos(db, user_id)
    soon = [t for t in todos if aware(t.due_at) and aware(t.due_at) <= now + timedelta(days=2)]

    new_matches = []
    if profile:
        taste = personalize.taste(db, user_id)
        # Posts the user pasted in themselves are not news to them.
        fresh = db.scalars(select(Opportunity).where(Opportunity.owner_user_id.is_(None),
                                                     Opportunity.created_at >= now - timedelta(days=2),
                                                     Opportunity.is_demo.is_(False))).all()
        for o in fresh:
            m = score(profile, o)
            if m is not None and not taste.dismissed(o):
                new_matches.append((personalize.personalize(m, o, taste)['rank'], o))
        new_matches.sort(key=lambda r: -r[0])

    # Deadlines of opportunities the user showed interest in.
    liked_ids = {s.opportunity_id for s in db.scalars(select(PreferenceSignal).where(
        PreferenceSignal.user_id == user_id, PreferenceSignal.value > 0))}
    closing = []
    if liked_ids:
        for o in db.scalars(select(Opportunity).where(Opportunity.id.in_(liked_ids), Opportunity.deadline.is_not(None))):
            d = aware(o.deadline)
            if now <= d <= now + timedelta(days=7):
                closing.append({'opportunity_id': o.id, 'title': o.title, 'deadline': d, 'label': due_label(d)})
        closing.sort(key=lambda c: c['deadline'])

    pending_tasks = db.scalar(select(func.count()).select_from(AgentTask).where(
        AgentTask.user_id == user_id, AgentTask.status == 'awaiting_approval')) or 0
    pending_apps = db.scalar(select(func.count()).select_from(JobApplication).where(
        JobApplication.user_id == user_id, JobApplication.status == 'awaiting_approval')) or 0
    return {'date': datetime.now(KST).strftime('%Y-%m-%d'),
            'todos_due': [todo_view(t) for t in soon[:5]],
            'open_todos': len(todos),
            'new_matches': [{'opportunity_id': o.id, 'title': o.title} for _, o in new_matches[:3]],
            'closing_soon': closing[:5],
            'pending_approvals': pending_tasks + pending_apps,
            'goal': month_progress(db, user_id, profile)}


def _ics_text(value: str) -> str:
    return value.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def calendar_ics(db: Session, user_id: str) -> str:
    """Open to-dos with a due time and deadlines of liked opportunities, as an iCalendar file
    that Google Calendar, Apple Calendar or Outlook can import."""
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    events = []
    for t in open_todos(db, user_id):
        if t.due_at:
            events.append((f'todo-{t.id}', aware(t.due_at), t.title))
    liked_ids = {s.opportunity_id for s in db.scalars(select(PreferenceSignal).where(
        PreferenceSignal.user_id == user_id, PreferenceSignal.value > 0))}
    if liked_ids:
        for o in db.scalars(select(Opportunity).where(Opportunity.id.in_(liked_ids), Opportunity.deadline.is_not(None))):
            events.append((f'deadline-{o.id}', aware(o.deadline), f'마감: {o.title}'))
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//MAKEJOB//AI agent//KO', 'CALSCALE:GREGORIAN', 'X-WR-CALNAME:MAKEJOB']
    for uid, when, title in events:
        start = when.astimezone(timezone.utc)
        lines += ['BEGIN:VEVENT', f'UID:{uid}@makejob', f'DTSTAMP:{stamp}',
                  f'DTSTART:{start - timedelta(minutes=30):%Y%m%dT%H%M%SZ}', f'DTEND:{start:%Y%m%dT%H%M%SZ}',
                  f'SUMMARY:{_ics_text(title)}', 'BEGIN:VALARM', 'TRIGGER:-PT1H', 'ACTION:DISPLAY',
                  f'DESCRIPTION:{_ics_text(title)}', 'END:VALARM', 'END:VEVENT']
    lines.append('END:VCALENDAR')
    return '\r\n'.join(lines) + '\r\n'
