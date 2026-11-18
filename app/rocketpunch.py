"""Rocketpunch OpenAPI: public job postings (read-only, App Key).
Docs: https://docs.rocketpunch.com/en/openapi/api-reference/jobs/search-and-list-jobs
Limits: 60 requests/min and 5,000/day per App Key.

Postings are imported as unverified opportunities that link back to the original page.
The list endpoint carries no salary, location or skills, so those stay empty rather than guessed.
"""
from datetime import datetime, timezone
import httpx
from .ingestion import acceptable_source, risk_flags
from .models import Opportunity

BASE = 'https://openapi.rocketpunch.com/api/v1'
WORK_MODE = {'REMOTE': 'online', 'HYBRID': 'hybrid', 'ONSITE': 'offline'}
SENIORITY_KO = {'BEGINNER': '신입', 'JUNIOR': '주니어', 'MIDLEVEL': '미들', 'SENIOR': '시니어', 'EXECUTIVE': '임원'}


def parse_time(raw) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    try:
        value = datetime.fromisoformat(raw.replace('Z', '+00:00'))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def to_opportunity(item: dict) -> Opportunity | None:
    title = str(item.get('title') or '').strip()[:180]
    url = str(item.get('webUrl') or '').strip()
    host_ok = url.startswith('https://www.rocketpunch.com/') or url.startswith('https://rocketpunch.com/')
    if len(title) < 3 or not host_ok or not acceptable_source(url):
        return None
    company = item.get('company') or {}
    parts = [f"{company.get('name') or '회사명 미표시'}"]
    if company.get('industry'):
        parts.append(str(company['industry']))
    if item.get('subtitle'):
        parts.append(str(item['subtitle']))
    levels = [SENIORITY_KO.get(s, s) for s in item.get('seniorities') or []]
    if levels:
        parts.append('경력 수준: ' + ', '.join(levels))
    description = (' · '.join(parts) + '. 로켓펀치에 게시된 채용공고입니다. 급여·근무지·자격 조건은 원본 공고에서 확인하세요.')[:5000]
    return Opportunity(
        title=title, description=description, category='job',
        mode=WORK_MODE.get(str(item.get('workType') or '').upper(), 'offline'),
        region='', skills=[], certification='', min_hours_per_day=0.25, startup_cost_krw=0,
        pay_min_krw=None, pay_max_krw=None, pay_basis='unknown',
        source_name='로켓펀치', source_url=url, deadline=parse_time(item.get('endAt')),
        risk_flags=risk_flags(title + ' ' + description), is_demo=False, is_verified=False)


def fetch_jobs(api_key: str, keyword: str = '', page: int = 1, page_size: int = 50, work_types: list[str] | None = None) -> list[Opportunity]:
    params = {'page': max(1, page), 'pageSize': max(1, min(50, page_size)), 'sort': 'DATE_DESC'}
    if keyword:
        params['keyword'] = keyword[:100]
    if work_types:
        params['workTypes'] = [w for w in work_types if w in WORK_MODE]
    response = httpx.get(f'{BASE}/jobs', params=params, timeout=20, follow_redirects=False,
                         headers={'X-RP-API-Key': api_key, 'Accept-Language': 'ko', 'Accept': 'application/json'})
    response.raise_for_status()
    if len(response.content) > 5_000_000:
        raise ValueError('API 응답 크기 제한을 초과했습니다.')
    items = response.json().get('items') or []
    return [o for o in (to_opportunity(i) for i in items if isinstance(i, dict)) if o is not None]
