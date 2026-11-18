# MAKEJOB 채용 지원 제출 파이프라인 설계

## v0.2 구현 범위

- `PUT /api/resume`: 최소 이력서 정보 저장. 실제 사용자 제공 사실만 허용
- `POST /api/applications`: 특정 채용공고에 맞춘 이력서·자기소개서 초안 생성
- `GET /api/applications`: 지원 준비 기록 목록
- `GET /api/applications/{id}/download`: Markdown 형식 패키지 다운로드
- `POST /api/applications/{id}/decision`: 사용자 승인 또는 거절
- `POST /api/applications/{id}/mark-submitted`: 사용자가 직접 외부에 제출한 결과 기록
- 계정별 데이터 격리, 데모 공고는 실제 제출로 기록 불가

**주의:** 현재 버전은 기업 채용 페이지에 자동 제출하지 않습니다. 승인 결과는 `ready_for_manual_submission`이며 `submitted_by_makejob`은 항상 `false`입니다. `user_reported_submitted`는 사용자가 제출했다고 신고한 기록이지, 서버에서 검증한 채용 접수 완료가 아닙니다.

## 실제 자동 접수를 구현할 때 (미구현)

1. 기업별 수신처·플랫폼 권한 확인: 공식 채용 API, 허용된 OAuth 연동 또는 기업의 명시적 승인 전용 채널만 사용.
2. 기업 및 공고 원본 검증: 제출 자격, 마감, 개인정보 요구 범위를 확인. 허위·사기 의심 공고는 차단.
3. 사용자별 명시적 승인: 제출 기업/직무/이력서 버전/자기소개서/첨부파일/개인정보 항목/사용 계정을 화면에서 확인하도록 함.
4. `submission_attempts` 상태관리 도입: `pending_approval → queued → sending → receipt_pending → confirmed` 또는 `failed`.
5. 업로드·제출 도구별 어댑터: `provider_id`, `job_id`, `capabilities`, `permission_basis`, `idempotency_key`, `submission_receipt`. 공고가 제공하는 공식 접수 경로만 사용.
6. 실패 시 중복 제출 방지: 멱등성 키, 재시도 정책 및 이력 추적. 제출 완료 판정은 확인 가능한 회신·접수번호·성공 메시지로만 확정.
7. 개인정보 보안: TLS, DB 필드 암호화, 동의 기록, 보존·삭제 정책, 파일 접근 로그, 최소 범위 OAuth 권한, 비밀번호·쿠키 수집 금지.
8. 악용 방지: 대량 스팸 지원 차단, 일일 지원 개수 상한, 기업별 중복 지원 차단, 약관 위반 자동화 금지.
9. 표준 PDF/DOCX 이력서 변환 및 지원 기업별 증빙 첨부는 후속 기능. 채용 기업의 서식을 검증해야 함.

### 사용자에게 표시할 정확한 상태

| status | 의미 | 실제 전송 |
|---|---|---|
| `awaiting_approval` | 맞춤 이력서·자기소개서 검토 대기 | 아니오 |
| `ready_for_manual_submission` | 사용자가 초안을 승인, 직접 지원해야 함 | 아니오 |
| `rejected` | 사용자가 초안 거부 | 아니오 |
| `user_reported_submitted` | 사용자가 외부 접수했다고 기록한 상태 | MAKEJOB 전송 아님 |

## 준비된 확장 포인트

자체 기업 접수 API를 확인한 이후 `providers/<provider_name>.py` 모듈을 추가하고, 개인별 OAuth 세션/동의 관리, 비동기 큐, 검증 가능한 접수증 저장을 추가할 것. 채용 사이트의 캡차·로그인·사용 제한을 우회하는 방식은 사용하지 않음.
