# MAKEJOB v0.3 · 기업별 채용 일정·지원 조건 확인

## 목적
기업별 공고의 **접수 시작/마감, 필수 경력·학력·기술·자격증, 우대조건, 제출서류, 서류/면접 전형, 접수방식**을 분리해서 표시합니다. 신청자 본인이 입력한 경력 개월 수·학력과 프로필 기술·자격증으로 조건을 비교합니다. **AI의 적합성 평가가 회사의 지원자격 확정 또는 채용 보장은 아닙니다.**

## 데이터의 출처
- 기본: 관리자가 확인한 원본 HTTPS 공고 URL의 데이터. 확인 명령 `POST /api/admin/recruitments/{opportunity_id}/review`에 `x-admin-key`를 제공하고, `confirmed_against_source: true`를 명시해야 합니다. 이 플래그는 실제 확인을 자동 증명하지 않으므로 관리 업무 지침이 반드시 필요합니다.
- 공식 고용24: `POST /api/admin/recruitments/{opportunity_id}/sync-work24`는 원본 링크에 `wantedAuthNo`가 있을 때 승인된 `WORK24_API_KEY`로 상세 D01 OpenAPI를 요청합니다. 인증번호가 응답과 동일한지 검증합니다. 그 외 URL의 임의 스크래핑이나 웹 폼 자동 지원은 수행하지 않습니다.
- 고용24 원본: https://www.work24.go.kr/cm/e/a/0110/selectOpenApiSvcInfo.do (채용정보 상세 D01). 고용24에서 요구하는 출처 표시, 원본 채용 공고 연결, 상업적 이용/재배포 조건을 운영 전 별도로 확인하세요.
- 타 플랫폼: 계약·공식 API가 확보되기 전에는 제출을 자동화하지 않습니다.

## 상태 모델
- `unverified`: 아직 기업별 상세정보가 입력되지 않았음
- `upcoming`: 확인한 접수 시작 전(변경 가능)
- `within_window`: 최근 24시간 내 확인한 고정 마감일 내(접수 가능 보장 아님)
- `closed`: 저장된 마감일 경과
- `recheck_required`: 마지막 확인 후 24시간 경과 또는 채용시 마감 등 변동 가능
- `unknown`: 시작·마감 등의 확인 자료가 충분하지 않음

**시간대**: 한국 채용공고의 날짜만 있는 마감일은 `Asia/Seoul` 23:59:59 로 가정해 UTC로 저장합니다. *그 외 기업별 실제 마감 시각(예: 17:00)이 원본에 쓰여 있다면 반드시 그 시각을 사용해야 합니다.* 입력 시각은 명시적 시간대 오프셋이 필수입니다. `CREATE TABLE` 신규 모델 2개이므로 운영 배포 시 Alembic 스키마 마이그레이션 및 백업 정책이 필요합니다. `Base.metadata.create_all`로는 기존 테이블의 스키마 변경이 불가능합니다.

## 개인정보·지원 진행
- `CandidateFacts`는 해당 사용자만 조회/편집 가능.
- 수집한 경력 개월/학력은 사용자의 자기진술이며 증빙 확인이 필요합니다.
- 기업별 검토 결과는 출처, 조회시간, 누락항목과 함께 보입니다.
- 이력서 원본·자기소개서의 기업별 복사본은 승인 후에도 외부 사이트에 자동 제출하지 않습니다.
- 미확인 근무 조건을 추정해 사실인 것처럼 표시하지 않습니다. 고용24 XML의 자유문장 경력값은 필수 경력 개월 수로 임의 변환하지 않습니다.
- 민감한 인적정보, 불필요한 가족 정보, 장애/건강 사항 등은 공고 조회·자동 매칭의 기본 입력항목으로 요구하지 않습니다.

## 운영 절차
1. 회사 채용공고와 원문 URL을 확보해 공고 등록.
2. 상세 공고를 공식 API 또는 관리자의 원본 대조로 확인.
3. 누락 필드는 `null`/빈 배열/unknown 처리하고 원본 재확인 안내.
4. 사용자 경력·학력·프로필과 요구조건 대조.
5. 조건 충돌이 없으면 이력서 초안을 만들고 사용자가 확인. 기업의 공식 접수 링크로 이동해 직접 지원.
6. 실제 접수 증빙과 제출 내역을 별도로 기록. MAKEJOB 자동 제출 상태로 간주하지 않음.

## 샘플 호출
```bash
# 1. 공고는 기존 POST /api/admin/opportunities/import 로 등록
# 2. 관리자 수동 확인 (정확한 opp_id를 사용)
curl -X POST "http://localhost:8000/api/admin/recruitments/$OPPORTUNITY_ID/review" \
 -H "x-admin-key: $ADMIN_IMPORT_KEY" -H "Content-Type: application/json" \
 -d '{"employer_name":"예시 회사", "starts_at":"2026-11-19T09:00:00+09:00", "closes_at":"2026-11-25T17:00:00+09:00", "deadline_kind":"fixed", "min_experience_months":12, "education_min":"high", "required_documents":["이력서"], "confirmed_against_source":true}'
# 3. 승인된 고용24 API 키로 상세 동기화 (연결 공고가 Work24 URL인 경우만)
curl -X POST "http://localhost:8000/api/admin/recruitments/$OPPORTUNITY_ID/sync-work24" -H "x-admin-key: $ADMIN_IMPORT_KEY"
```

**이 예시는 API 호출 방법의 예시이며 실제 채용공고가 아닙니다.**
