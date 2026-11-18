import json
import uuid
import pytest
from app import assistant, llm


def auth(token): return {'Authorization': f'Bearer {token}'}


class FakeLLM:
    def __init__(self):
        self.plans = []
        self.calls = []

    def __call__(self, system, turns, max_tokens=4000):
        self.calls.append((system, turns))
        plan = self.plans.pop(0) if self.plans else {'reply': '네'}
        if isinstance(plan, Exception):
            raise plan
        return plan if isinstance(plan, str) else json.dumps(plan, ensure_ascii=False)


@pytest.fixture
def fake(monkeypatch):
    f = FakeLLM()
    monkeypatch.setattr(llm, 'complete', f)
    monkeypatch.setattr(llm, 'available', lambda: True)
    return f


def test_first_turn_learns_and_updates_profile(client, user_token, fake):
    h = auth(user_token)
    start = client.get('/api/agent/messages', headers=h).json()
    assert start['messages'] == [] and start['greeting']['content']
    fake.plans.append({'reply': '반가워요! 어떤 일을 할 때 시간 가는 줄 모르세요?',
                       'remember': [{'kind': 'trait', 'text': '혼자 집중하는 일을 좋아함'},
                                    {'kind': 'bogus', 'text': '무시되어야 함'}],
                       'profile': {'available_hours_per_day': 3, 'skills_add': ['엑셀'], 'mode': 'online',
                                   'budget_krw': -5, 'urgency': 'whenever'},
                       'quick_replies': ['글쓰기', '정리하기']})
    r = client.post('/api/agent/messages', json={'message': '퇴근 후 하루 3시간 정도 돼요. 엑셀 잘해요'}, headers=h)
    assert r.status_code == 201, r.text
    meta = r.json()['meta']
    assert meta['profile_changes'] == {'skills': ['엑셀'], 'available_hours_per_day': 3.0, 'mode': 'online'}
    assert [m['text'] for m in meta['memories_added']] == ['혼자 집중하는 일을 좋아함']
    assert meta['quick_replies'] == ['글쓰기', '정리하기']
    # the first turn shows the model the greeting the user saw, and the user's context as data
    system, turns = fake.calls[0]
    assert '<agent_greeting>' in turns[-1].content and '<candidates>' in turns[-1].content
    prof = client.get('/api/profile', headers=h).json()
    assert prof['available_hours_per_day'] == 3 and prof['skills'] == ['엑셀'] and prof['budget_krw'] == 0
    state = client.get('/api/agent/messages', headers=h).json()
    assert [m['role'] for m in state['messages']] == ['user', 'assistant']
    assert len(state['memories']) == 1


def test_recommend_only_allowed_and_task_needs_approval(client, user_token, fake):
    h = auth(user_token)
    client.put('/api/profile', json={'skills': ['엑셀'], 'available_hours_per_day': 4, 'mode': 'any', 'budget_krw': 1000000}, headers=h)
    opps = client.get('/api/opportunities', headers=h).json()['opportunities']
    target = opps[0]['id']
    fake.plans.append({'reply': '이거 어때요?', 'recommend': [target, 'f' * 32],
                       'propose_task': {'opportunity_id': target, 'kind': 'portfolio'}})
    fake.plans.append('다듬은 포트폴리오')  # maybe_ai_enhance call
    r = client.post('/api/agent/messages', json={'message': '포트폴리오 만들어줘'}, headers=h)
    meta = r.json()['meta']
    assert meta['recommended'] == [target]
    task = next(t for t in client.get('/api/tasks', headers=h).json()['tasks'] if t['id'] == meta['task_id'])
    assert task['status'] == 'awaiting_approval' and task['external_published'] is False
    assert task['result_content'].startswith('다듬은 포트폴리오')


def test_plain_text_reply_and_failures(client, user_token, fake):
    h = auth(user_token)
    fake.plans.append('그냥 텍스트 답변')
    r = client.post('/api/agent/messages', json={'message': '안녕'}, headers=h)
    assert r.json()['content'] == '그냥 텍스트 답변'
    fake.plans.append(llm.LLMError('boom'))
    assert client.post('/api/agent/messages', json={'message': '또 안녕'}, headers=h).status_code == 502
    # the failed turn is not stored, so the user can resend it
    assert len(client.get('/api/agent/messages', headers=h).json()['messages']) == 2


def test_memory_isolation_and_delete(client, user_token, fake):
    h = auth(user_token)
    fake.plans.append({'reply': '기억할게요', 'remember': [{'kind': 'goal', 'text': '월 50만원 추가 수입'}]})
    mid = client.post('/api/agent/messages', json={'message': '월 50 더 벌고 싶어요'}, headers=h).json()['meta']['memories_added'][0]['id']
    other = client.post('/api/auth/register', json={'email': f'{uuid.uuid4().hex}@example.com', 'password': 'secretpassword123'}).json()['access_token']
    assert client.get('/api/agent/messages', headers=auth(other)).json()['memories'] == []
    assert client.delete(f'/api/agent/memories/{mid}', headers=auth(other)).status_code == 404
    # forget via the model must also be limited to the user's own memories
    fake.plans.append({'reply': '알겠어요', 'forget': [mid]})
    client.post('/api/agent/messages', json={'message': '잊어줘'}, headers=auth(other))
    assert len(client.get('/api/agent/messages', headers=h).json()['memories']) == 1
    assert client.delete(f'/api/agent/memories/{mid}', headers=h).status_code == 200
    assert client.delete('/api/agent/messages', headers=h).json() == {'cleared': True}
    assert client.get('/api/agent/messages', headers=h).json()['messages'] == []


def test_daily_limit(client, user_token, fake):
    settings = assistant.settings
    original = settings.agent_daily_message_limit
    object.__setattr__(settings, 'agent_daily_message_limit', 1)  # Settings is a frozen dataclass
    try:
        h = auth(user_token)
        assert client.post('/api/agent/messages', json={'message': '하나'}, headers=h).status_code == 201
        assert client.post('/api/agent/messages', json={'message': '둘'}, headers=h).status_code == 429
    finally:
        object.__setattr__(settings, 'agent_daily_message_limit', original)


def test_parse_plan_handles_fences():
    assert assistant.parse_plan('```json\n{"reply": "hi", "recommend": []}\n```')['reply'] == 'hi'
    assert assistant.parse_plan('')['reply']


def test_agent_runs_bounded_workflows(client, user_token, fake):
    h = auth(user_token)
    fake.plans.append({'reply': '대신 제출은 못 해요', 'action': 'submission'})
    run = client.post('/api/agent/messages', json={'message': '이 회사에 지원해줘'}, headers=h).json()['meta']['run']
    assert run['intent'] == 'submission' and run['status'] == 'blocked'
    client.post('/api/earnings', json={'description': '외주', 'kind': 'income', 'amount_krw': 30000}, headers=h)
    fake.plans.append({'reply': '확인해 볼게요', 'action': 'earnings'})
    run = client.post('/api/agent/messages', json={'message': '나 얼마 벌었어?'}, headers=h).json()['meta']['run']
    assert run['status'] == 'completed' and run['result']['summary']['net'] == 30000
    # the application workflow refuses to invent a resume
    fake.plans.append({'reply': '준비해 볼게요', 'action': 'application'})
    run = client.post('/api/agent/messages', json={'message': '지원서 만들어줘'}, headers=h).json()['meta']['run']
    assert run['status'] == 'needs_input'
    # unknown actions from the model are ignored
    fake.plans.append({'reply': '음', 'action': 'delete_everything'})
    assert 'run' not in client.post('/api/agent/messages', json={'message': '?'}, headers=h).json()['meta']
