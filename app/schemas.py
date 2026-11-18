from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class ProfileIn(BaseModel):
    skills: list[str] = Field(default_factory=list, max_length=30)
    certifications: list[str] = Field(default_factory=list, max_length=20)
    available_hours_per_day: float = Field(default=2, ge=0.25, le=16)
    budget_krw: int = Field(default=0, ge=0, le=1000000000)
    target_monthly_krw: int = Field(default=500000, ge=0, le=1000000000)
    urgency: Literal['now', 'soon', 'long_term'] = 'soon'
    mode: Literal['any', 'online', 'offline'] = 'any'
    region: str = Field(default='', max_length=100)
    transport: bool = False
    preferences: list[str] = Field(default_factory=list, max_length=20)

    @field_validator('skills', 'certifications', 'preferences')
    @classmethod
    def clean(cls, value):
        return [v.strip()[:60] for v in value if isinstance(v, str) and v.strip()]


class OpportunityIn(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(min_length=10, max_length=5000)
    category: Literal['job', 'service', 'digital', 'venture']
    mode: Literal['online', 'offline', 'hybrid']
    region: str = Field(default='전국', max_length=100)
    skills: list[str] = Field(default_factory=list, max_length=20)
    certification: str = Field(default='', max_length=100)
    min_hours_per_day: float = Field(default=1, ge=0.25, le=16)
    startup_cost_krw: int = Field(default=0, ge=0, le=100000000)
    pay_min_krw: int | None = Field(default=None, ge=0)
    pay_max_krw: int | None = Field(default=None, ge=0)
    pay_basis: Literal['hour', 'day', 'project', 'month', 'unknown'] = 'unknown'
    source_name: str = Field(default='', max_length=100)
    source_url: str = Field(default='', max_length=1000)
    deadline: datetime | None = None

    @field_validator('source_url')
    @classmethod
    def valid_url(cls, v):
        if v and not v.startswith('https://'):
            raise ValueError('Source URL must use HTTPS')
        return v


class ImportIn(BaseModel):
    opportunities: list[OpportunityIn] = Field(min_length=1, max_length=100)


class Work24SyncIn(BaseModel):
    page: int = Field(default=1, ge=1, le=1000)
    display: int = Field(default=20, ge=1, le=100)
    keyword: str = Field(default="", max_length=60)
    region_code: str = Field(default="", max_length=40)


class TaskIn(BaseModel):
    opportunity_id: str = Field(min_length=32, max_length=32)
    kind: Literal['application_draft', 'portfolio', 'business_site', 'market_analysis']
    external_llm_consent: bool = False


class DecisionIn(BaseModel):
    decision: Literal['approved', 'rejected']


class EarningIn(BaseModel):
    description: str = Field(min_length=2, max_length=200)
    kind: Literal['income', 'expense']
    amount_krw: int = Field(gt=0, le=1000000000)
    project_id: str | None = None


class BasicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ResumeIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    contact_email: EmailStr
    contact_phone: str = Field(default='', max_length=40)
    headline: str = Field(default='', max_length=180)
    summary: str = Field(default='', max_length=3000)
    experience: list[str] = Field(default_factory=list, max_length=20)
    education: list[str] = Field(default_factory=list, max_length=10)
    projects: list[str] = Field(default_factory=list, max_length=12)

    @field_validator('experience', 'education', 'projects')
    @classmethod
    def trim_entries(cls, items):
        return [i.strip() for i in items if i.strip()][:20]


class ApplicationCreateIn(BaseModel):
    opportunity_id: str = Field(min_length=32, max_length=32)
    employer_name: str = Field(min_length=2, max_length=120)


class ApplicationSubmissionIn(BaseModel):
    # A user-reported receipt is not evidence that MAKEJOB sent an application.
    receipt_reference: str = Field(min_length=4, max_length=200)
    user_confirms_submitted: Literal[True]
