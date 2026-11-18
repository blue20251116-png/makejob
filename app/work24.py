"""Official Work24 employment OpenAPI (optional; requires issued enterprise key).
Official spec: https://www.work24.go.kr/cm/e/a/0110/selectOpenApiSvcInfo.do
Only use after credential and redistribution/terms approval.
"""
from datetime import datetime, timezone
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
                return datetime.strptime(raw, fmt).replace(hour=23, minute=59, tzinfo=timezone.utc)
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
