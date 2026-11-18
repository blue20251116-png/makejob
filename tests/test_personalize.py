import json
import pytest
from app import llm


def auth(token): return {'Authorization': f'Bearer {token}'}


def rows(client, h):
    return client.get('/api/opportunities', headers=h).json()['opportunities']


def test_reactions_reorder_and_teach_the_agent(client, user_token, monkeypatch):
    h = auth(user_token)
    client.put('/api/profile', json={'skills': ['엑셀'], 'available_hours_per_day': 6, 'mode': 'any', 'budget_krw': 10000000}, headers=h)
    before = rows(client, h)
    assert all(r['match']['personal_boost'] == 0 for r in before)
    # dislike one category, like another
    liked = next(r for r in before if r['category'] == 'digital')
    disliked = next(r for r in before if r['category'] not in ('digital', liked['category']) and r['mode'] != liked['mode'])
    assert client.post('/api/agent/feedback', json={'opportunity_id': liked['id'], 'value': 1}, headers=h).status_code == 201
    taste = client.post('/api/agent/feedback', json={'opportunity_id': disliked['id'], 'value': -1}, headers=h).json()['taste']
    assert taste['liked'] and taste['disliked']
    after = {r['id']: r for r in rows(client, h)}
    assert after[liked['id']]['match']['personal_boost'] > 0
    assert after[disliked['id']]['match'].get('dismissed') is True
    assert list(after)[-1] == disliked['id']  # turned down -> sorted last

    # the agent no longer sees the dismissed one, and is told the learned taste
    seen = {}
    def fake(system, turns, max_tokens=4000):
        seen['ctx'] = turns[-1].content
        return json.dumps({'reply': 'ok', 'recommend': [disliked['id']]})
    monkeypatch.setattr(llm, 'complete', fake)
    meta = client.post('/api/agent/messages', json={'message': '추천해줘'}, headers=h).json()['meta']
    assert meta['recommended'] == []
    assert disliked['id'] not in seen['ctx'] and '반응으로 학습한 취향' in seen['ctx']


def test_task_decisions_are_signals_and_users_are_isolated(client, user_token):
    import uuid
    h = auth(user_token)
    client.put('/api/profile', json={'skills': ['엑셀'], 'available_hours_per_day': 6, 'mode': 'any', 'budget_krw': 10000000}, headers=h)
    target = rows(client, h)[0]
    task = client.post('/api/tasks', json={'kind': 'market_analysis', 'opportunity_id': target['id']}, headers=h).json()
    client.post(f"/api/tasks/{task['id']}/decision", json={'decision': 'rejected'}, headers=h)
    assert {r['id']: r for r in rows(client, h)}[target['id']]['match'].get('dismissed') is True
    other = client.post('/api/auth/register', json={'email': f'{uuid.uuid4().hex}@example.com', 'password': 'secretpassword123'}).json()['access_token']
    client.put('/api/profile', json={'skills': ['엑셀'], 'available_hours_per_day': 6, 'mode': 'any', 'budget_krw': 10000000}, headers=auth(other))
    assert all(r['match']['personal_boost'] == 0 and not r['match'].get('dismissed') for r in rows(client, auth(other)))


def test_feedback_validation(client, user_token):
    h = auth(user_token)
    assert client.post('/api/agent/feedback', json={'opportunity_id': 'x' * 32, 'value': 1}, headers=h).status_code == 404
    assert client.post('/api/agent/feedback', json={'opportunity_id': 'x' * 32, 'value': 5}, headers=h).status_code == 422
