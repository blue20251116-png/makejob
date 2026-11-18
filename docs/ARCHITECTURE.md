# MAKEJOB 아키텍처 / 파이프라인

## 의사결정 및 처리 흐름

```mermaid
flowchart TD
  U[사용자 가입/로그인] --> P[개인 역량 프로필]
  O[관리자 출처 검증된 공고 수입] --> Q[Opportunity 저장소]
  D[DEV: DEMO 기회 6건] --> Q
  P --> M[Matching Agent - 100점 설명 가능한 규칙]
  Q --> M
  M --> C{사용자가 기회 선택}
  C --> A[Preparation Agent]
  A --> T[지원서/포트폴리오/웹/시장 검증 초안]
  T --> V{사용자 승인}
  V -- 거절 --> X[거절 이력 저장]
  V -- 승인 --> I[내부 제작물 확정]
  I --> W[웹사이트 HTML 다운로드]
  I --> E[실제 사용자 수입/지출 기록]
  E --> F[수익 현황]
```

## 현재 에이전트 역할

- **Profile**: 프로필 저장 및 입력 유효성 검사.
- **Research**: 관리자 관리형 기회 저장소. 승인된 기업회원 API 키가 있다면 고용24 공식 XML 목록을 가져오는 선택형 어댑터가 구현됨. 키 미설정 시 비활성.
- **Matching**: 필수 조건 필터 + 세부 점수. 출처 확인 및 실제 급여 자료에 높은 가중치.
- **Builder**: HTML 웹 초안, 판매 소개, 포트폴리오 생성. 텍스트 초안은 선택적 LLM 보완.
- **Action**: 외부 행위 대신 내부 제안/승인 기록만 구현. 플랫폼 전송 어댑터 없음.
- **Finance**: 사용자 확인 수입/비용만 합산.

## 저장 구조

`users 1:1 profiles`; `opportunities 1:N agent_tasks`; `users 1:N agent_tasks, projects, earnings`; `agent_tasks 1:N approvals`; `agent_tasks 1:0..1 projects`.

## 안전 경계

- 사용자별 데이터 소유권 필터를 모든 수정·조회에 강제.
- 사용자 승인도 외부 실행 권한의 자동 위임으로 해석하지 않음.
- 화면의 `completed`는 내부 산출물 완성을 뜻하며 외부 제출을 뜻하지 않음.
- HTTPS 출처 검증 + 위험 문구 필터. 수동 검증 없이는 실제 공고를 검증 완료로 표시하지 않음.
- 미검증 기회는 점수에 불이익. 수익 가능성 예측으로 해석하지 않음.
- API 모델은 입력 유효성을 검사, 비밀번호는 Argon2, JWT 만료 시간 강제.

## 실제 운영에서 필요한 추가 계층

`Adapter Registry`(고용24 API, 제휴 연결) → `Job Queue`(Redis+RQ/Celery) → `Idempotency Key`/재시도 → `Approval Gate` → `Action Adapter`(허가된 전송만) → `Audit Log` → `Notifications`.

현재 MVP에 없는 컴포넌트까지 존재하는 것처럼 표시하지 않습니다.
