import json
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import httpx
import pytest
from app import llm, rocketpunch, sources
from app.db import SessionLocal
from app.models import Opportunity


def auth(token): return {'Authorization': f'Bearer {token}'}


def other_user(client):
    return auth(client.post('/api/auth/register', json={'email': f'{uuid.uuid4().hex}@example.com', 'password': 'secretpassword123'}).json()['access_token'])


@pytest.fixture
def model(monkeypatch):
    replies = []
    monkeypatch.setattr(llm, 'complete', lambda system, turns, max_tokens=4000: replies.pop(0))
    monkeypatch.setattr(llm, 'available', lambda: True)
    return replies


def test_todos_briefing_and_calendar(client, user_token):
    h = auth(user_token)
    tomorrow = (datetime.now(ZoneInfo('Asia/Seoul')) + timedelta(days=1)).strftime('%Y-%m-%d')
    t = client.post('/api/agent/todos', json={'title': '포트폴리오 올리기', 'due': tomorrow}, headers=h).json()
    assert t['due_label'].endswith('내일')
    client.post('/api/agent/todos', json={'title': '언젠가 할 일'}, headers=h)
    assert [x['title'] for x in client.get('/api/agent/todos', headers=h).json()['todos']] == ['포트폴리오 올리기', '언젠가 할 일']
    b = client.get('/api/agent/briefing', headers=h).json()
    assert b['todos_due'][0]['id'] == t['id'] and b['open_todos'] == 2
    client.put('/api/profile', json={'target_monthly_krw': 100000}, headers=h)
    client.post('/api/earnings', json={'description': '외주', 'kind': 'income', 'amount_krw': 25000}, headers=h)
    assert client.get('/api/agent/briefing', headers=h).json()['goal']['percent'] == 25
    ics = client.get('/api/agent/calendar.ics', headers=h)
    assert ics.status_code == 200 and ics.headers['content-type'].startswith('text/calendar')
    assert 'SUMMARY:포트폴리오 올리기' in ics.text and '언젠가' not in ics.text
    # someone else can't touch it
    o = other_user(client)
    assert client.post(f"/api/agent/todos/{t['id']}/done", headers=o).status_code == 404
    assert client.get('/api/agent/todos', headers=o).json()['todos'] == []
    assert client.post(f"/api/agent/todos/{t['id']}/done", headers=h).json()['done'] is True
    assert client.delete(f"/api/agent/todos/{t['id']}", headers=h).status_code == 200


def test_agent_adds_and_completes_todos(client, user_token, model):
    h = auth(user_token)
    model.append(json.dumps({'reply': '적어 둘게요', 'todos_add': [{'title': '이력서 다듬기', 'due': '2026-12-01'}, {'title': ''}]}))
    meta = client.post('/api/agent/messages', json={'message': '12월 1일까지 이력서 다듬기 기억해줘'}, headers=h).json()['meta']
    assert [t['title'] for t in meta['todos_added']] == ['이력서 다듬기']
    tid = meta['todos_added'][0]['id']
    model.append(json.dumps({'reply': '수고했어요', 'todos_done': [tid, 'not-mine']}))
    meta = client.post('/api/agent/messages', json={'message': '이력서 다 했어'}, headers=h).json()['meta']
    assert meta['todos_done'] == ['이력서 다듬기']


POST = '''[급구] 카페 주말 알바 모집 (홍대입구역)
토·일 10:00~16:00, 시급 11,000원. 바리스타 경험 우대. 마감 2099-12-31. 문의는 사장님께.'''


def test_pasted_post_is_private_and_matchable(client, user_token, model):
    h = auth(user_token)
    client.put('/api/profile', json={'mode': 'any', 'region': '서울 마포구', 'available_hours_per_day': 8, 'skills': ['바리스타']}, headers=h)
    model.append(json.dumps({'is_post': True, 'title': '카페 주말 알바 (홍대입구역)', 'employer': '카페', 'summary': '토·일 10~16시 카페 근무. 시급 11,000원. 바리스타 경험 우대.',
                             'category': 'job', 'mode': 'offline', 'region': '서울 마포구', 'skills': ['바리스타'], 'hours_per_day': 6,
                             'pay_min_krw': 11000, 'pay_max_krw': 11000, 'pay_basis': 'hour', 'deadline': '2099-12-31', 'warnings': []}))
    r = client.post('/api/agent/posts', json={'text': POST, 'source_url': 'https://example.com/job/1'}, headers=h)
    assert r.status_code == 201, r.text
    saved = r.json()
    assert saved['matches_conditions'] is True
    ids = [o['id'] for o in client.get('/api/opportunities', headers=h).json()['opportunities']]
    assert saved['opportunity_id'] in ids
    o = other_user(client)
    client.put('/api/profile', json={'mode': 'any', 'region': '서울 마포구', 'available_hours_per_day': 8}, headers=o)
    assert saved['opportunity_id'] not in [x['id'] for x in client.get('/api/opportunities', headers=o).json()['opportunities']]
    assert client.post('/api/agent/feedback', json={'opportunity_id': saved['opportunity_id'], 'value': 1}, headers=o).status_code == 404
    assert client.post('/api/tasks', json={'kind': 'portfolio', 'opportunity_id': saved['opportunity_id']}, headers=o).status_code == 404
    assert client.delete(f"/api/agent/posts/{saved['opportunity_id']}", headers=o).status_code == 404
    assert client.delete(f"/api/agent/posts/{saved['opportunity_id']}", headers=h).status_code == 200


def test_pasted_post_in_chat_and_non_posts(client, user_token, model):
    h = auth(user_token)
    model.append(json.dumps({'reply': '정리해 둘게요', 'save_post': True}))
    model.append(json.dumps({'is_post': True, 'title': '선입금 필요 고수익 부업', 'summary': '교육비 선결제 후 고수익 보장 재택 부업입니다.',
                             'category': 'service', 'mode': 'online', 'warnings': ['선입금 요구']}))
    meta = client.post('/api/agent/messages', json={'message': '이거 어때요? 고수익 보장! 교육비 선결제 후 재택으로 월 300 가능 https://example.com/x'}, headers=h).json()['meta']
    assert meta['saved_post']['risk_flags'] and meta['saved_post']['matches_conditions'] is False
    model.append(json.dumps({'is_post': False}))
    assert client.post('/api/agent/posts', json={'text': '오늘 날씨가 정말 좋네요. 산책하고 싶은 하루입니다 정말로요.'}, headers=h).status_code == 422


def test_rocketpunch_mapping_and_sync(monkeypatch):
    item = {'jobId': 1, 'title': '백엔드 개발자', 'subtitle': 'Python', 'seniorities': ['JUNIOR'], 'workType': 'REMOTE',
            'company': {'name': '테스트회사', 'industry': 'IT'}, 'endAt': '2099-01-31T14:59:59Z',
            'webUrl': 'https://www.rocketpunch.com/jobs/1'}
    opp = rocketpunch.to_opportunity(item)
    assert opp.mode == 'online' and opp.category == 'job' and opp.source_name == '로켓펀치' and not opp.is_verified
    assert opp.deadline.year == 2099
    assert rocketpunch.to_opportunity({**item, 'webUrl': 'https://evil.example.com/x'}) is None

    calls = []

    def fake_get(url, params=None, headers=None, **kw):
        calls.append((url, params, headers))
        body = {'items': [item] if params['page'] == 1 else []}
        return httpx.Response(200, json=body, request=httpx.Request('GET', url))
    monkeypatch.setattr(rocketpunch.httpx, 'get', fake_get)
    object.__setattr__(sources.settings, 'rocketpunch_api_key', 'test-key')
    try:
        first = sources.sync_all()
        second = sources.sync_all()
    finally:
        object.__setattr__(sources.settings, 'rocketpunch_api_key', '')
    assert first['rocketpunch']['added'] == 1 and second['rocketpunch']['added'] == 0
    assert calls[0][2]['X-RP-API-Key'] == 'test-key'
    with SessionLocal() as db:
        rows = db.query(Opportunity).filter(Opportunity.source_url == item['webUrl']).all()
        assert len(rows) == 1
        for row in rows:  # other tests expect only demo opportunities in the shared database
            db.delete(row)
        db.commit()


def test_personal_draft_uses_memories_and_escapes_site(client, user_token, model):
    from app.agents import personal_draft
    from app.models import Profile
    opp = Opportunity(title='서식 제작', description='엑셀 서식 제작 서비스', category='service', mode='online', skills=['엑셀'])
    profile = Profile(skills=['엑셀'], certifications=[], available_hours_per_day=2, budget_krw=0, target_monthly_krw=500000, region='')
    model.append('# 포트폴리오\n회계팀 경험을 살린 서식')
    text, kind = personal_draft('portfolio', opp, profile, ['회계팀에서 근무 중'])
    assert kind == 'text/markdown' and text.startswith('# 포트폴리오')
    model.append(json.dumps({'headline': '<script>alert(1)</script>', 'intro': '소개', 'benefits': ['a'], 'process': ['b'], 'why_me': 'c', 'cta': '문의'}))
    html, kind = personal_draft('business_site', opp, profile, [])
    assert kind == 'text/html' and '<script>' not in html and '&lt;script&gt;' in html
