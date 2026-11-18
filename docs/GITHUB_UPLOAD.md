# GitHub 업로드 안내: blue20251116-png/makejob

## GitHub 저장소를 먼저 생성

GitHub의 [새 저장소 만들기](https://github.com/new?name=makejob&visibility=private)에서 이름 **makejob**, 접근 권한 **Private**, README/라이선스/.gitignore 자동 초기화는 체크하지 않고 빈 저장소를 생성하세요.

> 현재 이 프로젝트는 로컬 Git 커밋과 Git bundle까지 준비되어 있지만 연결된 GitHub 앱이 새 저장소 생성 권한을 제공하지 않으면 원격 저장소는 직접 만들 수 없습니다.

## A. 제공 ZIP을 이용할 때

```bash
unzip makejob-source.zip
cd makejob
git init -b main
git add .
git commit -m "feat: initialize MAKEJOB AI opportunity agent MVP"
git remote add origin https://github.com/blue20251116-png/makejob.git
git push -u origin main
```

GitHub 인증이 필요하며 비밀번호 대신 Git Credential Manager, SSH 키 또는 GitHub 개인 액세스 토큰을 사용하세요. **토큰을 코드/문서에 기록하지 마세요.**

## B. 제공 Git bundle을 이용할 때

```bash
git clone makejob.bundle makejob
cd makejob
git remote add origin https://github.com/blue20251116-png/makejob.git
git push -u origin main
```

## GitHub Actions

첫 push 이후 `.github/workflows/ci.yml`이 `pytest`와 Python 코드 컴파일을 실행합니다.

## 실제 운영 준비

환경 변수는 GitHub에 업로드하지 말고 Railway의 Variables에 입력하세요. 정식 서비스 전 개인정보 처리방침/외부 데이터 사용 승인/인증 보안 강화/운영 법무 검토가 필요합니다.
