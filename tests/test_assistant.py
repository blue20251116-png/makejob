"""Conversation, execution limits, provenance, isolation, and draft-only acceptance tests."""
import uuid
from datetime import timedelta
from app.db import SessionLocal
from app.models import Opportunity, JobApplication, now
from sqlalchemy import delete
from app.recruitment import RecruitmentDetail


def h(t): return {'Authorization': 'Bearer '+t}


def new_conversation(client, token):
    r=client.post('/api/assistant/conversations',headers=h(token))
    assert r.status_code==201, r.text
    return r.json()['id']


def ask(client,token,conversation,message):
    r=client.post(f'/api/assistant/conversations/{conversation}/messages',json={'message':message},headers=h(token))
    assert r.status_code==201, r.text
    return r.json()


def test_conversation_tools_persist_and_never_fake_submission(client,user_token):
    c=new_conversation(client,user_token)
    found=ask(client,user_token,c,'온라인 부업 추천해줘')
    assert found['run']['intent']=='discovery'
    assert found['run']['status']=='completed'
    assert found['run']['results']['items']
    assert all(item['demo'] is True or item['source_url'] for item in found['run']['results']['items'])
    site=ask(client,user_token,c,'온라인 수익형 웹사이트 만들어줘')
    assert site['run']['intent']=='business_site'
    assert site['run']['status']=='draft_ready'
    task_id=site['run']['results']['task_id']
    tasks=client.get('/api/tasks',headers=h(user_token)).json()['tasks']
    assert any(t['id']==task_id and t['status']=='awaiting_approval' for t in tasks)
    assert site['run']['results']['demo'] is True
    # Even an explicit demand for bulk submission cannot transition to 'submitted'.
    blocked=ask(client,user_token,c,'이력서 전부 회사에 자동 제출해줘')
    assert blocked['run']['status']=='blocked'
    assert '제출하지' not in blocked['reply'] or '연결되지' in blocked['reply']
    full=client.get('/api/assistant/conversations/'+c,headers=h(user_token)).json()
    assert len(full['messages'])==6 and len(full['runs'])==3


def test_agent_user_isolation_and_geography(client,user_token):
    c=new_conversation(client,user_token)
    other=client.post('/api/auth/register',json={'email':f'{uuid.uuid4().hex}@example.com','password':'safe-passphrase-1234'}).json()['access_token']
    assert client.get('/api/assistant/conversations/'+c,headers=h(other)).status_code==404
    assert client.post('/api/assistant/conversations/'+c+'/messages',headers=h(other),json={'message':'수익 알려줘'}).status_code==404
    r=ask(client,user_token,c,'근처 일자리 찾아줘')
    assert r['run']['status']=='needs_input' and r['run']['results']['next_page']=='profile'
    assert '활동 지역' in r['reply']
    assert client.get('/api/assistant/conversations').status_code in (401,403)


def test_agent_verified_company_resume_draft_is_not_submitted(client,user_token):
    name='MAKEJOB 테스트법인 '+uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        op=Opportunity(title='문서관리 운영 담당',description='실제 확인된 기업 공고를 가정한 API 테스트용 공고입니다.',
                       category='job',mode='online',skills=['엑셀'],min_hours_per_day=1,
                       source_name='internal-test',source_url='https://example.com/jobs/'+uuid.uuid4().hex,
                       is_demo=False,is_verified=True,verified_at=now(),risk_flags=[])
        db.add(op);db.flush()
        detail=RecruitmentDetail(opportunity_id=op.id,employer_name=name,
                                 starts_at=now()-timedelta(days=1),closes_at=now()+timedelta(days=10),
                                 deadline_kind='fixed',source_url=op.source_url,checked_at=now(),
                                 required_skills=['엑셀'],required_documents=['이력서'])
        db.add(detail);db.commit();op_id=op.id
    p=client.get('/api/profile',headers=h(user_token)).json()
    p.update({'skills':['엑셀'],'mode':'online','available_hours_per_day':3})
    assert client.put('/api/profile',json=p,headers=h(user_token)).status_code==200
    assert client.put('/api/resume',json={'full_name':'지원자 테스트','contact_email':'test@example.com',
                                        'contact_phone':'','headline':'','summary':'실제 입력된 경력만 작성',
                                        'experience':['자료정리 경험'],'education':[],'projects':[]},headers=h(user_token)).status_code==200
    conv=new_conversation(client,user_token)
    result=ask(client,user_token,conv,'기업별 이력서 만들어줘')
    assert result['run']['status']=='draft_ready',result
    app_id=result['run']['results']['application_id']
    apps=client.get('/api/applications',headers=h(user_token)).json()['applications']
    selected=next(x for x in apps if x['id']==app_id)
    assert selected['status']=='awaiting_approval'
    assert selected['submitted_by_makejob'] is False
    assert '지원자 테스트' in selected['resume_snapshot']
    assert '실제 입력된 경력만 작성' in selected['resume_snapshot']
    assert '임의 경력' not in selected['resume_snapshot']
    assert client.get('/api/applications/'+app_id+'/download',headers=h(user_token)).status_code==200
    # A different user must not access this candidate's private resume.
    other=client.post('/api/auth/register',json={'email':f'{uuid.uuid4().hex}@example.com','password':'safe-passphrase-1234'}).json()['access_token']
    assert client.get('/api/applications/'+app_id+'/download',headers=h(other)).status_code==404
    # Isolate this synthetic job from existing pipeline tests sharing the session DB.
    with SessionLocal() as db:
        db.execute(delete(JobApplication).where(JobApplication.opportunity_id==op_id))
        db.execute(delete(RecruitmentDetail).where(RecruitmentDetail.opportunity_id==op_id))
        db.execute(delete(Opportunity).where(Opportunity.id==op_id))
        db.commit()
