"""Approval and user-isolation tests: no external sending is implemented."""
import uuid
from app.db import SessionLocal
from app.models import Opportunity


def headers(token):
    return {'Authorization': f'Bearer {token}'}


def test_application_prepare_and_manual_approval(client, user_token):
    h = headers(user_token)
    client.put('/api/profile', json={'available_hours_per_day':4,'mode':'any'}, headers=h)
    demo = next(x for x in client.get('/api/opportunities', headers=h).json()['opportunities'] if x['category'] == 'job' and x['is_demo'])
    assert client.post('/api/applications', json={'opportunity_id':demo['id'], 'employer_name':'테스트회사'}, headers=h).status_code == 422
    resume = {'full_name':'홍길동', 'contact_email':'gildong@example.com', 'headline':'문서 업무',
              'summary':'공식 문서 편집을 수행했습니다.', 'experience':['실제 문서 편집 업무'],
              'education':[], 'projects':[]}
    saved=client.put('/api/resume', json=resume, headers=h)
    assert saved.status_code == 200, saved.text
    r=client.post('/api/applications', json={'opportunity_id':demo['id'], 'employer_name':'테스트회사'}, headers=h)
    assert r.status_code == 201, r.text
    item = r.json()
    assert item['submitted_by_makejob'] is False
    assert item['status'] == 'awaiting_approval'
    assert '홍길동' in item['resume_snapshot'] and '미입력' in item['resume_snapshot']
    assert '허위' not in item['resume_snapshot']
    dl=client.get('/api/applications/'+item['id']+'/download', headers=h)
    assert dl.status_code == 200 and 'attachment' in dl.headers['content-disposition']
    assert client.post('/api/applications/'+item['id']+'/mark-submitted', json={'receipt_reference':'receipt999','user_confirms_submitted':True}, headers=h).status_code == 409
    decision=client.post('/api/applications/'+item['id']+'/decision', json={'decision':'approved'}, headers=h)
    assert decision.status_code == 200
    assert decision.json()['application']['status'] == 'ready_for_manual_submission'
    # No demo opportunity can be recorded as a real submission.
    assert client.post('/api/applications/'+item['id']+'/mark-submitted', json={'receipt_reference':'receipt999','user_confirms_submitted':True}, headers=h).status_code == 422
    assert client.post('/api/applications/'+item['id']+'/decision', json={'decision':'approved'}, headers=h).status_code == 409


def test_application_user_isolation_and_receipt(client, user_token):
    h=headers(user_token)
    client.put('/api/resume', json={'full_name':'확인된 사용자','contact_email':'me@example.com'}, headers=h)
    with SessionLocal() as db:
        op=Opportunity(title='실제 연결 테스트용 공고', description='실제 채용이 아닌 제출 상태 기록 API 검증용 데이터입니다.',
                       category='job',mode='online',region='전국', source_url='https://example.org/jobs/123',
                       is_demo=False, is_verified=False, risk_flags=[],skills=[])
        db.add(op);db.commit(); ident=op.id
    app=client.post('/api/applications', json={'opportunity_id':ident,'employer_name':'가상테스트회사'},headers=h)
    assert app.status_code==201,app.text
    appid=app.json()['id']
    other=client.post('/api/auth/register',json={'email':uuid.uuid4().hex+'@example.com','password':'test-safe-password-123'}).json()['access_token']
    assert client.get('/api/applications/'+appid+'/download',headers=headers(other)).status_code==404
    assert client.post('/api/applications/'+appid+'/decision',json={'decision':'approved'},headers=headers(other)).status_code==404
    assert client.post('/api/applications/'+appid+'/decision',json={'decision':'approved'},headers=h).status_code==200
    mark=client.post('/api/applications/'+appid+'/mark-submitted',json={'receipt_reference':'TEST-RECEIPT-999', 'user_confirms_submitted':True},headers=h)
    assert mark.status_code==200,mark.text
    assert mark.json()['application']['status']=='user_reported_submitted'
    assert mark.json()['application']['submitted_by_makejob'] is False
    assert client.post('/api/applications/'+appid+'/mark-submitted',json={'receipt_reference':'TEST-RECEIPT-999', 'user_confirms_submitted':True},headers=h).status_code==409
    assert client.get('/api/applications',headers=headers(other)).json()['applications']==[]
