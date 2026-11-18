"""Per-company evidence, deadlines, eligibility, and no automatic submission."""
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from app.config import settings
from app.db import SessionLocal
from app.models import Opportunity
from app.recruitment import RecruitmentDetail, recruitment_status
from app.work24 import parse_work24_detail, work24_auth_no


def headers(token):
    return {'Authorization': f'Bearer {token}'}


def seed_job():
    with SessionLocal() as db:
        row = Opportunity(title='회계 보조 채용',description='기업별 마감과 조건 테스트용 가상 입력',
                          category='job',mode='online',source_name='테스트',source_url='https://example.org/jobs/ok',
                          is_demo=False,is_verified=False,risk_flags=[], skills=[])
        db.add(row); db.commit(); return row.id


def review_payload(**changes):
    data = {'employer_name':'테스트기업', 'starts_at':(datetime.now(timezone.utc)-timedelta(days=2)).isoformat(),
            'closes_at':(datetime.now(timezone.utc)+timedelta(days=3)).isoformat(),
            'deadline_kind':'fixed','min_experience_months':12,'education_min':'high',
            'required_skills':['엑셀'],'required_certifications':['전산회계'],
            'preferred_conditions':['회계 경험'],'required_documents':['이력서','자기소개서'],
            'selection_stages':['서류','면접'],'application_method':'website',
            'confirmed_against_source':True}
    data.update(changes);return data


def test_company_review_eligibility_and_deadline(client,user_token,monkeypatch):
    h = headers(user_token)
    jobid=seed_job()
    x=client.get('/api/recruitments/'+jobid,headers=h)
    assert x.status_code==200 and x.json()['status']=='unverified'
    assert x.json()['eligibility']['status']=='needs_confirmation'
    assert client.post('/api/admin/recruitments/'+jobid+'/review',json=review_payload()).status_code==403
    wrong=client.post('/api/admin/recruitments/'+jobid+'/review',json=review_payload(starts_at='2026-01-01T00:00:00'),headers={'x-admin-key':'test-admin-key'})
    assert wrong.status_code==422
    monkeypatch.setattr('app.recruitment_api.settings', replace(settings, admin_import_key='test-admin-key'))
    reviewed=client.post('/api/admin/recruitments/'+jobid+'/review',json=review_payload(),headers={'x-admin-key':'test-admin-key'})
    assert reviewed.status_code==200, reviewed.text
    data=client.get('/api/recruitments/'+jobid,headers=h).json()
    assert data['status']=='within_window'
    assert data['eligibility']['status']=='needs_confirmation'
    assert data['required_documents']==['이력서','자기소개서']
    assert data['ready_for_automated_submission'] is False
    assert client.put('/api/qualifications',json={'experience_months':6,'education_level':'high'},headers=h).status_code==200
    assert client.get('/api/recruitments/'+jobid,headers=h).json()['eligibility']['status']=='not_eligible'
    client.put('/api/profile',json={'skills':['엑셀'],'certifications':['전산회계']},headers=h)
    client.put('/api/qualifications',json={'experience_months':18,'education_level':'bachelor'},headers=h)
    data=client.get('/api/recruitments/'+jobid,headers=h).json()
    assert data['eligibility']['status']=='potentially_eligible'
    assert len(client.get('/api/recruitments?company=테스트기업',headers=h).json()['recruitments'])==1
    assert len(client.get('/api/recruitments?company=없는회사',headers=h).json()['recruitments'])==0
    # Closure blocks eligibility even when criteria are met.
    client.post('/api/admin/recruitments/'+jobid+'/review',json=review_payload(
        starts_at=(datetime.now(timezone.utc)-timedelta(days=5)).isoformat(),
        closes_at=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()),headers={'x-admin-key':'test-admin-key'})
    data=client.get('/api/recruitments/'+jobid,headers=h).json()
    assert data['status']=='closed' and data['eligibility']['status']=='not_eligible'


def test_recruitment_timezone_freshness_and_privacy(client,user_token,monkeypatch):
    jobid=seed_job()
    monkeypatch.setattr('app.recruitment_api.settings', replace(settings, admin_import_key='test-admin-key'))
    tomorrow=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()
    nextweek=(datetime.now(timezone.utc)+timedelta(days=7)).isoformat()
    r=client.post('/api/admin/recruitments/'+jobid+'/review',json=review_payload(starts_at=tomorrow,closes_at=nextweek),headers={'x-admin-key':'test-admin-key'})
    assert r.status_code==200
    assert client.get('/api/recruitments/'+jobid,headers=headers(user_token)).json()['status']=='upcoming'
    from app.recruitment import RecruitmentDetail
    with SessionLocal() as db:
        row=db.query(RecruitmentDetail).filter_by(opportunity_id=jobid).one()
        row.checked_at=datetime.now(timezone.utc)-timedelta(days=4)
        row.starts_at=datetime.now(timezone.utc)-timedelta(days=2)
        db.commit()
    assert client.get('/api/recruitments/'+jobid,headers=headers(user_token)).json()['status']=='recheck_required'
    # No credentials means no third-party data fetch.
    monkeypatch.setattr('app.recruitment_api.settings', replace(settings, admin_import_key='test-admin-key', work24_api_key=''))
    assert client.post('/api/admin/recruitments/'+jobid+'/sync-work24',headers={'x-admin-key':'test-admin-key'}).status_code==503
    assert client.get('/api/qualifications').status_code in (401,403)


def test_work24_details_parse_strict_and_unknowns():
    no='K123452611170001'
    link='https://www.work24.go.kr/wk/a/b/1500/empDetailAuthView.do?wantedAuthNo='+no
    assert work24_auth_no(link)==no
    xml=f'''<?xml version="1.0" encoding="utf-8"?>
    <wantedDtl><wantedAuthNo>{no}</wantedAuthNo><corpInfo><corpNm>샘플제조</corpNm></corpInfo>
    <wantedInfo><receiptCloseDt>20261130</receiptCloseDt><minEdubgIcd>03</minEdubgIcd>
    <certificate>지게차 자격증</certificate><submitDoc>이력서,자격증</submitDoc>
    <selMthd>서류,면접</selMthd><rcptMthd>고용24 입사지원</rcptMthd><enterTpNm>경력</enterTpNm>
    </wantedInfo></wantedDtl>'''.encode()
    data=parse_work24_detail(xml,no)
    assert data['employer_name']=='샘플제조' and data['education_min']=='high'
    assert data['deadline_kind']=='fixed' and data['closes_at'].utcoffset().total_seconds()==9*3600
    assert data['min_experience_months'] is None
    assert data['selection_stages']==['서류,면접']
    try:
        parse_work24_detail(xml,'OTHER')
    except ValueError:
        pass
    else:
        raise AssertionError('Mismatched job authentication ID should be rejected')
    assert parse_work24_detail(xml.replace(b'20261130',b'\xec\xb1\x84\xec\x9a\xa9\xec\x8b\x9c'),no)['deadline_kind']=='until_filled'
