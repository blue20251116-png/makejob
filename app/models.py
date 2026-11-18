import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text, or_
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base


def uid(): return uuid.uuid4().hex

def now(): return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = 'users'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    profile: Mapped['Profile | None'] = relationship(back_populates='user', uselist=False, cascade='all, delete-orphan')


class Profile(Base):
    __tablename__ = 'profiles'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), unique=True, index=True)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    certifications: Mapped[list] = mapped_column(JSON, default=list)
    available_hours_per_day: Mapped[float] = mapped_column(Float, default=2)
    budget_krw: Mapped[int] = mapped_column(Integer, default=0)
    target_monthly_krw: Mapped[int] = mapped_column(Integer, default=500000)
    urgency: Mapped[str] = mapped_column(String(20), default='soon')
    mode: Mapped[str] = mapped_column(String(20), default='any')
    region: Mapped[str] = mapped_column(String(100), default='')
    transport: Mapped[bool] = mapped_column(Boolean, default=False)
    preferences: Mapped[list] = mapped_column(JSON, default=list)
    user: Mapped[User] = relationship(back_populates='profile')


class Opportunity(Base):
    __tablename__ = 'opportunities'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    title: Mapped[str] = mapped_column(String(180), index=True)
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(25), index=True)  # job, service, digital, venture
    mode: Mapped[str] = mapped_column(String(20), index=True)  # online, offline, hybrid
    region: Mapped[str] = mapped_column(String(100), default='전국')
    skills: Mapped[list] = mapped_column(JSON, default=list)
    certification: Mapped[str] = mapped_column(String(100), default='')
    min_hours_per_day: Mapped[float] = mapped_column(Float, default=1)
    startup_cost_krw: Mapped[int] = mapped_column(Integer, default=0)
    pay_min_krw: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pay_max_krw: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pay_basis: Mapped[str] = mapped_column(String(30), default='unknown')
    source_name: Mapped[str] = mapped_column(String(100), default='')
    source_url: Mapped[str] = mapped_column(Text, default='')
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    risk_flags: Mapped[list] = mapped_column(JSON, default=list)
    # Set for a post the user pasted in themselves: visible only to that user, never verified.
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey('users.id'), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    def visible_to(self, user_id: str) -> bool:
        return self.owner_user_id is None or self.owner_user_id == user_id

    @staticmethod
    def visible_clause(user_id: str):
        return or_(Opportunity.owner_user_id.is_(None), Opportunity.owner_user_id == user_id)


class AgentTask(Base):
    __tablename__ = 'agent_tasks'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    opportunity_id: Mapped[str | None] = mapped_column(ForeignKey('opportunities.id'), nullable=True)
    kind: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(30), default='awaiting_approval')
    proposed_action: Mapped[str] = mapped_column(Text)
    result_content: Mapped[str] = mapped_column(Text, default='')
    content_type: Mapped[str] = mapped_column(String(30), default='text/markdown')
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Approval(Base):
    __tablename__ = 'approvals'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    task_id: Mapped[str] = mapped_column(ForeignKey('agent_tasks.id'), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    decision: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Project(Base):
    __tablename__ = 'projects'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    task_id: Mapped[str] = mapped_column(ForeignKey('agent_tasks.id'))
    title: Mapped[str] = mapped_column(String(180))
    html: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(20), default='draft')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Earning(Base):
    __tablename__ = 'earnings'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey('projects.id'), nullable=True)
    description: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(10))  # income, expense
    amount_krw: Mapped[int] = mapped_column(Integer)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Resume(Base):
    """Minimal applicant facts. Never invent missing education or employment history."""
    __tablename__ = 'resumes'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(100))
    contact_email: Mapped[str] = mapped_column(String(254))
    contact_phone: Mapped[str] = mapped_column(String(40), default='')
    headline: Mapped[str] = mapped_column(String(180), default='')
    summary: Mapped[str] = mapped_column(Text, default='')
    experience: Mapped[list] = mapped_column(JSON, default=list)
    education: Mapped[list] = mapped_column(JSON, default=list)
    projects: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class JobApplication(Base):
    """Company-specific draft and approval trail; never assumes submission occurred."""
    __tablename__ = 'job_applications'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    opportunity_id: Mapped[str] = mapped_column(ForeignKey('opportunities.id'), index=True)
    employer_name: Mapped[str] = mapped_column(String(120))
    source_url: Mapped[str] = mapped_column(Text, default='')
    title: Mapped[str] = mapped_column(String(180))
    resume_snapshot: Mapped[str] = mapped_column(Text)
    cover_letter: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default='awaiting_approval')
    approval_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    user_reported_submission_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    user_reported_receipt: Mapped[str] = mapped_column(String(200), default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ChatMessage(Base):
    """One turn of the user's conversation with the agent."""
    __tablename__ = 'chat_messages'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    role: Mapped[str] = mapped_column(String(10))  # user, assistant
    content: Mapped[str] = mapped_column(Text)
    # What the agent did on this turn (recommended opportunity ids, created task ids, profile fields changed).
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class AgentMemory(Base):
    """What the agent has learned about the user's personality and situation. Visible to and deletable by the user."""
    __tablename__ = 'agent_memories'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # trait, strength, dislike, goal, constraint, fact
    text: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PreferenceSignal(Base):
    """A reaction that teaches the agent the user's taste: +1 interested, -1 not for me."""
    __tablename__ = 'preference_signals'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    opportunity_id: Mapped[str] = mapped_column(ForeignKey('opportunities.id'), index=True)
    value: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(20))  # feedback, task, application, request
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Todo(Base):
    """Personal to-do the user or the agent added: application deadlines, follow-ups, small steps toward a goal."""
    __tablename__ = 'todos'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    title: Mapped[str] = mapped_column(String(200))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    opportunity_id: Mapped[str | None] = mapped_column(ForeignKey('opportunities.id'), nullable=True)
    source: Mapped[str] = mapped_column(String(10), default='user')  # user, agent
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
