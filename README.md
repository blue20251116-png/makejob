# MAKEJOB — 개인 AI 수익활동 에이전트

> **MVP v0.5** · 2026-11-19 · 한국어 웹앱 · online/offline opportunity matching → internal AI drafting → approval → earnings tracking

MAKEJOB은 사용자의 기술·가용 시간·자금·활동 지역을 분석하여 온라인/오프라인 수익 기회를 추천하고, 지원서·포트폴리오·서비스 웹사이트·시장 검증 계획의 **초안**을 제작하는 AI 에이전트입니다. 사용자의 명시적 승인 없이 외부 게시/지원/결제/계약은 수행하지 않습니다.

## 지금 구현된 기능

- **개인 학습 (v0.5)**: 👍/👎 반응·승인·거절·초안 요청으로 사용자별 취향을 학습해 추천 순서를 조정(최대 ±15점, 기본 점수와 분리 표시)하고, 거절한 기회는 다시 권하지 않음
- **일상 기능 (v0.5)**: 오늘의 브리핑(마감 임박 할 일·관심 공고 마감·새로 맞는 기회·검토 대기·이번 달 목표 진행률), 할 일(에이전트가 대화에서 추가·완료 처리), 캘린더(.ics) 내보내기, 의뢰인·회사에 보낼 문구 작성
- **공고 붙여넣기 (v0.5)**: 알바몬·크몽 등에서 본 공고 글을 채팅이나 등록 창에 붙여넣으면 AI가 적힌 사실만 정리해 **그 사용자만 보는** 기회로 저장(위험 문구 검사 포함)
- **맞춤 초안 (v0.5)**: 지원서·포트폴리오·시장 검증 계획·소개 페이지를 에이전트가 기억한 사용자 정보로 처음부터 작성. 없는 경력은 [괄호]로 비움. 소개 페이지 문구는 모두 이스케이프되어 스크립트 삽입 불가
- **로켓펀치 공고 자동 수집 (v0.5)**: `ROCKETPUNCH_API_KEY`가 있으면 공개 채용공고를 주기적으로 가져옴(미검증 표시, 원본 링크 연결)
- **대화형 AI 에이전트 (v0.4, 첫 화면)**: 대화로 사용자의 상황·성향·강점을 파악해 기억하고, 프로필을 자동 갱신하며, 조건 필터를 통과한 기회 중에서 이유를 설명하며 추천. 요청 시 준비물 초안을 만들고 사용자 승인 대기 상태로 둠. 기억은 사용자가 보고 지울 수 있음. 하루 대화 한도(`AGENT_DAILY_MESSAGE_LIMIT`)
- 회원가입/로그인 (Argon2 비밀번호 해싱, 만료되는 JWT), 사용자별 데이터 분리
- 시간·예산·경력·자격증·지역 기반 **설명 가능한** 추천 점수 (25+20+20+15+10+10)
- 온라인/오프라인 서비스·구직·디지털 상품·소형 웹앱 아이디어 통합 모델
- 자격/시간/예산/활동 방식/공고 마감일에 따른 필수 조건 필터
- 일거리 JSON 가져오기(관리자 전용, 출처 HTTPS 필수), 의심 표현 검출, 수동 검증 상태
- 4종 내부 작업: 지원서 초안, 포트폴리오, 시장 검증 계획, HTML 서비스 랜딩페이지
- 모든 내부 작업에서 사용자 승인/거절 기록 → 승인한 웹사이트는 HTML 다운로드 가능
- 사용자 직접 입력 수입/비용 기록, 실제 순액 계산
- **작업별 사용자 동의** 시 Claude로 텍스트 초안 표현 보완(그 외는 규칙 기반 템플릿)
- 기업별 이력서·자기소개서 초안 자동 생성, 사용자 승인, Markdown 패키지 다운로드, 사용자가 직접 제출한 결과 기록
- **기업별 채용 일정/조건 검증**: 시작·마감일, 학력, 경력, 필수기술·자격증, 우대사항, 전형 단계, 필요 서류, 접수방법, 원본과 최근 확인 시점 표시
- 원본 확인 24시간 경과/채용시 마감/일정 누락 시 재확인 안내, 사용자 경력 개월·학력 기반 조건 매칭 (기업 합격 보장 아님)
- 관리자 수동 원본 확인 또는 권한 있는 고용24 상세 OpenAPI 동기화 지원 (인증키 필요)
- **대화형 AI 업무 비서 (v0.4)**: 채팅창 요청 → 등록된 정보에서 의도 분류 → 단계별 작업 실행·로그 기록 → 결과 및 초안 확인. 내부 검색·웹 초안 생성·기업별 이력서 준비·수익 확인을 지원
- 채팅 기록은 사용자별로 격리 저장하며, 실제 외부 제출 요구 시 미연동 상태를 명시합니다. 대화형 라우터는 현재 **규칙 기반의 제한된 명령 체계**로, 임의 외부 사이트 탐색이나 완전 자율 LLM 에이전트가 아닙니다.
- 모바일 반응형 한국어 UI, Railway용 Dockerfile, GitHub Actions 테스트

## 아직 구현하지 않은 것 — 운영 전 필수 구분

1. **실시간 일자리 자동 수집은 기본 비활성**: 고용24 공식 OpenAPI 호출·XML 변환·중복 제거용 선택형 어댑터가 구현되어 있지만, 기업회원 승인과 API 인증키 없이는 실행할 수 없습니다. 그 외 외부 플랫폼은 미연동입니다.
2. **외부 자동 지원/메시지 발송/결제/게시 미구현**: 기업별 맞춤 이력서와 승인/지원 기록 기능은 구현했지만, 실제 회사에 전송하는 어댑터 및 접수 검증은 미구현입니다. 안전한 사용자 승인과 채용 플랫폼 약관 검토를 거친 후 도입합니다.
3. **생성된 HTML 실제 웹 호스팅 미구현**: 파일 다운로드만 제공합니다. 자동 도메인/PG/상점 개설은 추후 별도 인증·결제 절차가 필요합니다.
4. **수익 예측/보장 없음**: 매칭 점수와 수입은 분리되어 있으며 사용자 입력 수입만 집계합니다.
5. **대규모 작업 큐, 운영자 UI, 결제, 이메일 인증, 비밀번호 재설정, 권한 감사를 위한 관리자 페이지는 미구현**입니다.
6. 피클처럼 전화 통화·클라우드 브라우저 실행·웹사이트 로그인·자동 예약·기업별 지원서 전송을 하는 범용 에이전트는 **미구현**입니다. 대화형 비서는 앱 내부에서 허용된 작업만 즉시 처리합니다.
7. 채팅 내역 삭제·개인정보 보존기간 설정·대화 및 작업 속도 제한·동시성 제어는 상용화 전에 추가해야 합니다.

## 로컬 실행 (Miniconda 예시)

```bash
conda create -n makejob python=3.12 -y
conda activate makejob
pip install -r requirements.txt
# Windows PowerShell: $env:JWT_SECRET = "your-random-secret-32-characters-minimum"
export JWT_SECRET="local-secret-change-before-production-32chars"
uvicorn app.main:app --reload --port 8000
```

AI 에이전트는 기본값 `LLM_PROVIDER=claude-cli`로, 이 PC에 로그인된 Claude Code CLI(`claude`)를 도구 없이 호출합니다. 유료 API로 바꿀 때는 `LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY`만 설정하면 됩니다.

접속: http://localhost:8000  · API 문서: http://localhost:8000/docs

로컬에서는 데모 기회 6개가 생성됩니다. `APP_ENV=production`에서는 데모 기회가 보이지 않으며, 환경 변수 `JWT_SECRET`이 안전하게 설정되어야 서버가 시작됩니다.

### 환경 변수

`.env.example` 참고. 프로그램은 환경 변수만 읽습니다. `.env` 자동 로딩을 원하면 `source .env` 또는 dotenv 로더를 추가하세요. 커밋에는 `.env`를 포함하지 마세요.

### 실제 공고 수동 수입

```bash
export ADMIN_IMPORT_KEY="set-a-secret-admin-key"
python scripts/import_opportunities.py docs/example-import.json
```

**주의:** 샘플 JSON의 URL과 채용공고는 형식 안내용입니다. 실제 공고로 교체하고 원본을 확인한 후 수입하세요. 가져온 데이터는 자동 검증 처리되지 않습니다. 관리자 수동 확인 후 `/api/admin/opportunities/{id}/verify`를 사용하세요. 해당 엔드포인트는 검증자가 실제로 내용을 확인했다는 **운영 절차**를 전제로 합니다.

## 핵심 API

| HTTP | 경로 | 설명 |
| --- | --- | --- |
| POST | `/api/auth/register`, `/api/auth/login` | 로그인 토큰 |
| GET, PUT | `/api/profile` | 개인 역량 등록 |
| GET, PUT | `/api/resume` | 기본 이력서 작성 및 저장 |
| POST, GET | `/api/applications` | 기업별 맞춤 지원서 생성 및 목록 |
| GET | `/api/applications/{id}/download` | 이력서·자기소개서 파일 |
| POST | `/api/applications/{id}/decision` | 기업별 초안 사용자 승인/거절 |
| POST | `/api/applications/{id}/mark-submitted` | 직접 외부에 지원한 경우 결과 기록 |
| GET | `/api/opportunities?mode=any` | 추천 기회 목록 |
| GET | `/api/recruitments`, `/api/recruitments/{id}` | 기업별 접수 일정과 자격·서류·전형 조건 |
| GET, PUT | `/api/qualifications` | 사용자 경력 개월 수·학력 입력 및 비교 |
| POST | `/api/admin/recruitments/{id}/review` | 관리자 원본 확인 기록 |
| POST | `/api/admin/recruitments/{id}/sync-work24` | 공식 고용24 상세 API로 확인(승인된 키 필수) |
| POST | `/api/tasks` | 내부 AI 작업 초안 생성 |
| GET | `/api/tasks` | 내 작업 확인 |
| POST | `/api/tasks/{id}/decision` | 승인/거절 |
| GET | `/api/projects` | 승인된 웹 초안 |
| GET | `/api/projects/{id}/download` | HTML 다운로드 |
| POST, GET | `/api/earnings` | 수입/비용 기록 |
| POST | `/api/admin/opportunities/import` | 관리자가 출처 있는 공고 입력 |
| POST | `/api/admin/opportunities/{id}/verify` | 관리자가 원본 확인 후 검증 |
| POST | `/api/admin/work24/sync` | **승인된 API 키 보유 시만** 공식 채용정보 불러오기 |
| POST, GET | `/api/assistant/conversations` | 개인별 대화 생성·목록 |
| GET | `/api/assistant/conversations/{id}` | 메시지·단계별 실행 기록 조회 |
| POST | `/api/assistant/conversations/{id}/messages` | 자연어 업무 요청 → 안전한 내부 작업 |
| GET, POST, DELETE | `/api/agent/messages` | AI 에이전트 대화 기록 / 메시지 보내기 / 새 대화 |
| DELETE | `/api/agent/memories/{id}` | 에이전트가 기억한 내용 삭제 |
| POST | `/api/agent/feedback` | 기회에 👍(1) / 👎(-1) 반응 → 개인 취향 학습 |
| GET | `/api/agent/briefing` | 오늘의 브리핑 |
| GET, POST, DELETE | `/api/agent/todos`, `/api/agent/todos/{id}/done` | 할 일 |
| GET | `/api/agent/calendar.ics` | 할 일·관심 공고 마감 캘린더 파일 |
| POST, DELETE | `/api/agent/posts` | 붙여넣은 공고를 나만 보는 기회로 저장 / 삭제 |
| POST | `/api/admin/sources/sync` | 연결된 공고 API(로켓펀치)에서 지금 가져오기 |
| GET | `/api/health` | 상태 확인 |

API 상세 스키마는 `/docs`(OpenAPI)에서 자동 제공됩니다.

## 테스트

```bash
pytest -q
python -m compileall -q app
```

## Railway 배포

1. GitHub 저장소에 코드를 업로드하고 Railway에서 `Deploy from GitHub Repo` 선택
2. PostgreSQL 서비스 추가 및 `DATABASE_URL` 연결. **Railway에서는 SQLite 임시 파일 사용 금지**
3. `APP_ENV=production`, 무작위 32자 이상 `JWT_SECRET`, 적절한 `ADMIN_IMPORT_KEY`, 고용24를 이용하는 경우 승인된 `WORK24_API_KEY` 설정
4. `LLM_PROVIDER=anthropic`과 `ANTHROPIC_API_KEY` 설정 (Railway에는 Claude CLI가 없으므로 `claude-cli`는 로컬 개발용). 환경변수는 절대 Git에 저장하지 않음
5. 도메인·TLS·로그·비용 알림·백업·Rate limit·Sentry 등 운영 보강 후 공개

## 안전 및 법규

정식 사업 전 직업정보제공 신고/유료직업소개 등록 해당 여부, 개인정보 처리방침·위탁, 통신판매업, 전자상거래, 외부 서비스 API 이용 조건을 전문가와 검토해야 합니다. 앱은 '누구나 자동으로 수익을 얻는다'고 주장하지 않습니다.

지원 자동화 로드맵: [docs/APPLICATION_SUBMISSION.md](docs/APPLICATION_SUBMISSION.md) · 구현 구조: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · 보안 점검: [docs/SECURITY.md](docs/SECURITY.md) · 후속 작업: [docs/ROADMAP.md](docs/ROADMAP.md).

### 고용24 연동 주의

고용24의 OpenAPI는 이용 신청·승인이 필요하고, 기업회원 전용으로 안내됩니다. 서비스 제공 조건과 재배포 가능 범위를 반드시 확인하세요. `WORK24_API_KEY`와 `ADMIN_IMPORT_KEY` 모두 설정한 뒤 관리자만 `/api/admin/work24/sync`로 `{ "page": 1, "display": 20, "keyword": "", "region_code": "" }` 요청이 가능합니다. 공식 목록에 근무시간 정보가 없으므로 시간제 계약코드에는 4시간, 그 외에는 8시간의 **보수적 매칭 필터용 값**을 사용하며 실제 근무시간으로 표시하면 안 됩니다. 원본 상세공고를 확인해야 합니다.

## 기업별 채용 일정·자격 조건 파이프라인 (v0.3)

자세한 운영 정책과 데이터 출처: [docs/RECRUITMENT_VERIFICATION.md](docs/RECRUITMENT_VERIFICATION.md). **모든 기업의 공고를 자동으로 확인하는 범용 크롤러가 아닙니다.** 실제 공고는 관리자 등록/허용된 공식 API를 통해 가져오며, 실시간 확인이 불가능한 경우 확인 불가 또는 재확인으로 표시합니다.


## 피클형 대화 실행 파이프라인 (v0.4)

1. 좌측 **AI 비서** 메뉴에서 자연어 요청을 입력합니다. 프로필에 활동 지역·기술·시간을 저장했다면 해당 데이터를 사용합니다.
2. 서버의 `app/assistant_api.py`가 제한된 의도 목록으로 분류합니다. 브라우저/전화를 임의 조작할 수 없으며, 등록된 기회 외 정보를 탐색했다고 주장하지 않습니다.
3. `discovery`는 DB에 있는 기회를 출처·실제/데모 여부·적합도로 구분합니다. `recruitment`는 기업별 채용조건 기록을 조회합니다.
4. `business_site`는 HTML **초안**을 `AgentTask`로 제작하고 내부 승인 대기로 둡니다. `application`은 사실 기반 이력서가 있고 검증된 채용기간 내 기업 공고일 때만 `JobApplication` 초안을 제작합니다.
5. `submission`은 연결된 제출 어댑터가 없어 항상 **blocked**로 반환합니다. 승인해도 접수되지 않습니다. 실제 외부 제출 허용 조건은 `docs/APPLICATION_SUBMISSION.md`를 참조합니다.
6. 작업 단계 및 `completed / draft_ready / needs_input / blocked` 상태가 사용자의 대화 기록에 저장되고 UI에서 확인됩니다. `completed`는 **내부 작업만 완료**됐다는 뜻입니다.

구현 범위와 향후 고도화 계획: [docs/CHAT_AGENT.md](docs/CHAT_AGENT.md).
