"""Import only supplied, attributable opportunities; no third-party scraping."""
import re
from urllib.parse import urlsplit
from .models import Opportunity, now
from .schemas import OpportunityIn

RISK_TERMS = {'선입금': 'upfront_payment', '보증금': 'deposit_requested', '교육비 선결제': 'training_fee', '고수익 보장': 'guaranteed_income', '계좌 비밀번호': 'credential_request'}


def risk_flags(text: str) -> list[str]:
    lowered = text.lower()
    return sorted({tag for term, tag in RISK_TERMS.items() if term in lowered})


def acceptable_source(url: str) -> bool:
    if not url:
        return False
    p = urlsplit(url)
    host = (p.hostname or '').lower()
    if p.scheme != 'https' or not host or host in ('localhost', '127.0.0.1') or host.endswith('.local'):
        return False
    if re.match(r'^\d{1,3}(\.\d{1,3}){3}$', host):
        return False
    return '.' in host and not p.username and not p.password


def import_one(item: OpportunityIn) -> Opportunity:
    if not acceptable_source(item.source_url):
        raise ValueError('출처가 명시된 공개 HTTPS 링크가 필요합니다.')
    flags = risk_flags(item.title + ' ' + item.description)
    if item.pay_min_krw is not None and item.pay_max_krw is not None and item.pay_min_krw > item.pay_max_krw:
        raise ValueError('최소 보수가 최대 보수보다 큽니다.')
    return Opportunity(**item.model_dump(exclude={'deadline'}), deadline=item.deadline, risk_flags=flags,
                       is_demo=False, is_verified=False, verified_at=None)


DEMO_OPPORTUNITIES = [
    {'title': '문서·엑셀 서식 제작 서비스', 'description': '기업 서식을 정리하고 템플릿을 제작하는 온라인 서비스 아이디어. 실제 구인·매출 정보가 아닌 예시입니다.', 'category': 'service', 'mode': 'online', 'skills': ['엑셀', '문서작성'], 'min_hours_per_day': 1, 'startup_cost_krw': 0},
    {'title': '소상공인 소개 웹페이지 제작', 'description': '작은 매장의 홍보용 웹페이지를 만들어 판매하는 서비스 아이디어. 수요와 가격 검증이 필요합니다.', 'category': 'service', 'mode': 'online', 'skills': ['컴퓨터', '디자인'], 'min_hours_per_day': 2, 'startup_cost_krw': 0},
    {'title': '전문 분야 견적 계산기 웹앱', 'description': '업종별 수량·견적 계산기를 구축해 구독 서비스를 검증하는 창업 아이디어.', 'category': 'venture', 'mode': 'online', 'skills': ['엑셀', '업무경험'], 'min_hours_per_day': 2, 'startup_cost_krw': 0},
    {'title': '디지털 체크리스트 판매', 'description': '반복 작업에 필요한 체크리스트·양식을 제작해 판매하는 디지털 상품 아이디어.', 'category': 'digital', 'mode': 'online', 'skills': ['문서작성'], 'min_hours_per_day': 1, 'startup_cost_krw': 0},
    {'title': '지역 행사 운영 보조', 'description': '지역 행사 보조 직무의 예시 카테고리이며 실제 채용공고가 아닙니다.', 'category': 'job', 'mode': 'offline', 'region': '전국', 'skills': ['고객응대'], 'min_hours_per_day': 3, 'startup_cost_krw': 0},
    {'title': '생활용품 조립 서비스', 'description': '사용자가 가진 도구와 경험을 활용하는 오프라인 서비스 아이디어. 자격 및 안전 범위를 확인해야 합니다.', 'category': 'service', 'mode': 'offline', 'region': '전국', 'skills': ['조립'], 'min_hours_per_day': 2, 'startup_cost_krw': 0},
]


def seed_demo(db):
    if db.query(Opportunity).filter(Opportunity.is_demo.is_(True)).count():
        return
    for row in DEMO_OPPORTUNITIES:
        db.add(Opportunity(**row, source_name='MAKEJOB 예시', source_url='', is_demo=True, is_verified=False, risk_flags=[]))
    db.commit()
