import os
import uuid
import pytest
from app.db import SessionLocal
from app.models import Opportunity
from app.ingestion import import_one, risk_flags
from app.schemas import OpportunityIn


def auth(token): return {'Authorization': f'Bearer {token}'}


def test_health_and_demo(client):
    r = client.get('/api/health')
    assert r.status_code == 200 and r.json()['ok'] is True
    assert client.get('/api/opportunities').status_code == 401


def test_full_pipeline(client, user_token):
    headers = auth(user_token)
    profile = {'skills':['엑셀','문서작성'],'available_hours_per_day':3,'budget_krw':100000,
               'target_monthly_krw':500000,'mode':'online','urgency':'soon','region':'인천 부평구'}
    assert client.put('/api/profile', json=profile, headers=headers).status_code == 200
    got = client.get('/api/opportunities', headers=headers)
    assert got.status_code == 200
    rows = got.json()['opportunities']
    assert rows and all(x['mode']!='offline' for x in rows)
    assert all(x['is_demo'] for x in rows)
    assert rows[0]['match']['is_income_forecast'] is False

    # Draft -> explicit approval -> downloadable internal HTML, NOT public publication
    site = next(x for x in rows if x['category']=='venture')
    task = client.post('/api/tasks', json={'kind':'business_site','opportunity_id':site['id']}, headers=headers)
    assert task.status_code == 201, task.text
    t = task.json()
    assert t['status']=='awaiting_approval' and not t['external_published']
    approve = client.post('/api/tasks/'+t['id']+'/decision', json={'decision':'approved'}, headers=headers)
    assert approve.status_code == 200, approve.text
    pid = approve.json()['project_id']
    assert pid is not None
    assert client.post('/api/tasks/'+t['id']+'/decision', json={'decision':'approved'}, headers=headers).status_code == 409
    download = client.get('/api/projects/'+pid+'/download',headers=headers)
    assert download.status_code == 200 and 'html' in download.text
    assert 'attachment' in download.headers['content-disposition']
    # Real income ledger only; recommendation score is never accumulated as income.
    assert client.post('/api/earnings', json={'description':'수익 테스트','kind':'income','amount_krw':25000}, headers=headers).status_code==201
    assert client.post('/api/earnings', json={'description':'운영비','kind':'expense','amount_krw':3000}, headers=headers).status_code==201
    summary=client.get('/api/earnings', headers=headers).json()['summary']
    assert summary == {'income_krw':25000,'expenses_krw':3000,'net_krw':22000}


def test_user_isolation(client, user_token):
    headers=auth(user_token)
    rows=client.get('/api/opportunities',headers=headers).json()['opportunities']
    task=client.post('/api/tasks',json={'kind':'portfolio','opportunity_id':rows[0]['id']},headers=headers).json()
    other=client.post('/api/auth/register',json={'email':f'{uuid.uuid4().hex}@example.com','password':'secretpassword123'}).json()['access_token']
    assert client.post('/api/tasks/'+task['id']+'/decision', json={'decision':'approved'},headers=auth(other)).status_code==404
    assert client.get('/api/tasks',headers=auth(other)).json()['tasks']==[]


def test_required_certs_and_budget(client,user_token):
    h=auth(user_token)
    client.put('/api/profile',json={'mode':'online','budget_krw':0,'skills':['엑셀']},headers=h)
    with SessionLocal() as db:
        opportunity=Opportunity(title='자격증 필요 온라인 업무',description='실제 공고가 아닌 자격 조건 필터 검증 예시',mode='online',category='job',certification='기술자격',startup_cost_krw=0,skills=['엑셀'],is_demo=True,risk_flags=[])
        db.add(opportunity)
        db.commit()
        identifier=opportunity.id
    rows=client.get('/api/opportunities',headers=h).json()['opportunities']
    assert identifier not in [x['id'] for x in rows]


def test_import_validation():
    item=OpportunityIn(title='온라인 데이터 업무',description='원본 공고 내용을 확인한 뒤 입력합니다',category='job',mode='online',source_url='https://example.com/job')
    obj=import_one(item)
    assert obj.is_verified is False and obj.is_demo is False
    assert 'upfront_payment' in risk_flags('신청하려면 선입금 필요')
    with pytest.raises(ValueError):
        import_one(item.model_copy(update={'source_url':'https://localhost/admin'}))


def test_no_admin_import_without_config(client):
    assert client.post('/api/admin/opportunities/import',json={'opportunities':[{'title':'abc','description':'1234567890123','category':'job','mode':'online','source_url':'https://example.com'}]}).status_code==403


def test_bad_auth(client):
    assert client.post('/api/auth/login',json={'email':'none@example.com','password':'nottherightone'}).status_code == 401
    assert client.get('/api/me',headers={'Authorization':'Bearer invalid'}).status_code == 401
