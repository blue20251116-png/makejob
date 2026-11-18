from app.work24 import parse_work24_xml, source_link, parse_close_date


def test_official_xml_parse_and_safe_link():
    xml=b'''<?xml version="1.0" encoding="UTF-8"?><wantedRoot><total>1</total><wanted>
    <wantedAuthNo>A123</wantedAuthNo><title>Data entry assistant</title><company>Test Employer</company>
    <salTpNm>monthly</salTpNm><sal>2,000,000</sal><region>Seoul</region><closeDt>20261215</closeDt>
    <wantedInfoUrl>http://www.work.go.kr/emp/detail?a=1</wantedInfoUrl><empTpCd>21</empTpCd>
    </wanted></wantedRoot>'''
    rows=parse_work24_xml(xml)
    assert len(rows)==1
    assert rows[0].source_url.startswith('https://www.work.go.kr/')
    assert rows[0].pay_min_krw is None  # never guess salary from display text
    assert rows[0].deadline.year == 2026
    assert rows[0].min_hours_per_day==4


def test_reject_unknown_url_and_invalid_xml():
    assert source_link('https://attacker.com/jobs')==''
    assert parse_work24_xml(b'<wantedRoot/>')==[]
