"""Official Work24 employment OpenAPI (optional; requires issued enterprise key).
Official spec: https://www.work24.go.kr/cm/e/a/0110/selectOpenApiSvcInfo.do
Only use after credential and redistribution/terms approval.
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import re
from urllib.parse import urlsplit, urlunsplit
from xml.etree import ElementTree as ET
import httpx
from .schemas import OpportunityIn, Work24SyncIn
from .ingestion import acceptable_source

URL = 'https://www.work24.go.kr/cm/openApi/call/wk/callOpenApiSvcInfo210L01.do'


def parse_close_date(raw: str):
    raw = raw.strip()
    try:
        for fmt in ('%Y%m%d', '%Y-%m-%d'):
            try:
                return datetime.strptime(raw, fmt).replace(hour=23, minute=59, second=59, tzinfo=ZoneInfo('Asia/Seoul')).astimezone(timezone.utc)
            except ValueError:
                pass
    except TypeError:
        pass
    return None


def source_link(raw: str) -> str:
    """Accept only absolute public HTTPS work24/work.go.kr job links."""
    parts = urlsplit(raw.strip())
    if parts.hostname and (parts.hostname == 'work.go.kr' or parts.hostname.endswith('.work.go.kr') or parts.hostname == 'work24.go.kr' or parts.hostname.endswith('.work24.go.kr')):
        result = urlunsplit(('https', parts.netloc, parts.path, parts.query, ''))
        return result if acceptable_source(result) else ''
    return ''


def parse_work24_xml(xml_data: bytes) -> list[OpportunityIn]:
    if len(xml_data) > 5_000_000:
        raise ValueError('API 응답 크기 제한을 초과했습니다.')
    root = ET.fromstring(xml_data)
    def pick(item, tag):
        return (item.findtext(tag) or '').strip()
    jobs=[]
    for wanted in root.findall('.//wanted'):
        title=pick(wanted,'title')[:180]
        url=source_link(pick(wanted,'wantedInfoUrl') or pick(wanted,'wantedMobileInfoUrl'))
        if len(title) < 3 or not url:
            continue
        company=pick(wanted,'company')[:130]
        region=pick(wanted,'region')[:100] or '전국'
        pay=pick(wanted,'sal')[:110]
        pay_type=pick(wanted,'salTpNm')[:50]
        description=(f'고용24 공식 채용정보 목록에 게시된 공고입니다. 기업: {company or "미표시"}. '
                     f'임금 안내: {pay_type} {pay}. 근무지: {region}. '
                     '정확한 근무시간·고용조건·지원 기한은 원본 상세 공고에서 반드시 확인하세요.')
        contract_code=pick(wanted,'empTpCd')
        # Conservative placeholder, NOT asserted working hours. Details need checking.
        min_hours=4 if contract_code in ('11','21') else 8
        jobs.append(OpportunityIn(title=title, description=description[:5000], category='job',mode='offline',
                                  region=region,skills=[],min_hours_per_day=min_hours,
                                  startup_cost_krw=0,pay_basis='unknown',
                                  source_name='고용24 공식 OpenAPI',source_url=url,
                                  deadline=parse_close_date(pick(wanted,'closeDt'))))
    return jobs


def fetch_work24(key: str, query: Work24SyncIn) -> list[OpportunityIn]:
    params={'authKey':key,'callTp':'L','returnType':'XML','startPage':query.page,'display':query.display}
    if query.keyword:
        params['keyword']=query.keyword
    if query.region_code:
        if not re.fullmatch(r'[0-9|]+',query.region_code):
            raise ValueError('지역 코드는 숫자와 |만 허용합니다.')
        params['region']=query.region_code
    response=httpx.get(URL,params=params,timeout=18,follow_redirects=False)
    response.raise_for_status()
    return parse_work24_xml(response.content)

# Detail API specification: https://www.work24.go.kr/cm/e/a/0110/selectOpenApiSvcInfo.do
# via official Work24 API only; caller must have the approved authKey.
DETAIL_URL = 'https://www.work24.go.kr/cm/openApi/call/wk/callOpenApiSvcInfo210D01.do'


def work24_auth_no(source_url: str) -> str:
    from urllib.parse import parse_qs
    url = source_link(source_url)
    if not url:
        raise ValueError('고용24 공고 URL만 허용합니다.')
    ids = parse_qs(urlsplit(url).query).get('wantedAuthNo') or []
    if len(ids) != 1 or not re.fullmatch(r'[A-Za-z0-9-]{5,40}', ids[0]):
        raise ValueError('공고 인증번호가 올바르지 않습니다.')
    return ids[0]


def parse_work24_detail(xml_data: bytes, expected_auth_no: str) -> dict:
    """Parse fields explicitly documented in Work24 D01; never infer unavailable stages."""
    from zoneinfo import ZoneInfo
    if len(xml_data) > 5_000_000 or b'<!DOCTYPE' in xml_data.upper() or b'<!ENTITY' in xml_data.upper():
        raise ValueError('지원하지 않는 XML입니다.')
    root = ET.fromstring(xml_data)
    expected = (root.findtext('.//wantedAuthNo') or '').strip()
    if expected != expected_auth_no:
        raise ValueError('상세 공고 인증번호가 일치하지 않습니다.')
    def pick(path):
        return (root.findtext(path) or '').strip()
    name = pick('.//corpInfo/corpNm')[:120]
    if not name:
        raise ValueError('기업명을 확인할 수 없습니다.')
    close_raw = pick('.//wantedInfo/receiptCloseDt')
    deadline_kind = 'unknown'
    closes_at = None
    from datetime import datetime
    for fmt in ('%Y%m%d', '%Y-%m-%d'):
        try:
            closes_at = datetime.strptime(close_raw, fmt).replace(hour=23, minute=59, second=59, tzinfo=ZoneInfo('Asia/Seoul'))
            deadline_kind = 'fixed'
            break
        except ValueError:
            pass
    if closes_at is None and ('채용시' in close_raw or '충원시' in close_raw):
        deadline_kind = 'until_filled'
    education_code = pick('.//wantedInfo/minEdubgIcd')
    education = {'03':'high','04':'associate','05':'bachelor','06':'master','07':'doctorate'}.get(education_code)
    certs = [x.strip() for x in re.split(r'[,，/]', pick('.//wantedInfo/certificate')) if x.strip()]
    docs = [x.strip() for x in re.split(r'[,，/]', pick('.//wantedInfo/submitDoc')) if x.strip()]
    preferred = [pick('.//wantedInfo/pfCond'), pick('.//wantedInfo/etcPfCond')]
    # Work24 enterTpNm is free text, not a reliable numeric requirement.
    experience_note = pick('.//wantedInfo/enterTpNm')
    stages_note = pick('.//wantedInfo/selMthd')
    method_note = pick('.//wantedInfo/rcptMthd')
    notes = '\n'.join(x for x in (
        f'경력(원문): {experience_note}' if experience_note else '',
        f'접수(원문): {method_note}' if method_note else '',
        f'마감(원문): {close_raw}' if close_raw else '',
        pick('.//wantedInfo/etcHopeCont')[:350],
    ) if x)[:2500]
    return {'employer_name': name, 'starts_at': None, 'closes_at': closes_at,
            'deadline_kind': deadline_kind, 'min_experience_months': None,
            'education_min': education, 'required_skills': [], 'required_certifications': certs[:30],
            'preferred_conditions': [x[:120] for x in preferred if x][:30],
            'required_documents': docs[:30],
            'selection_stages': [stages_note[:120]] if stages_note else [],
            'application_method': 'unknown', 'notes': notes}


def fetch_work24_detail(key: str, source_url: str) -> dict:
    no = work24_auth_no(source_url)
    response = httpx.get(DETAIL_URL, params={'authKey': key, 'callTp':'D','returnType':'XML',
                  'wantedAuthNo':no,'infoSvc':'VALIDATION'}, timeout=18, follow_redirects=False)
    response.raise_for_status()
    return parse_work24_detail(response.content, no)
