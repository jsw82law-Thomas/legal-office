---
name: 설치점검
description: >
  legal-office 플러그인 최초 설치·환경 점검 마법사. Python·의존성·MCP 연결(Aside 포함)·
  NotebookLM 로그인(선택)·Codex CLI·작업 폴더 구성을 순서대로 검증하고 미비 항목의
  해결 방법을 안내한다. "설치 점검", "환경 점검", "셋업 확인", "설치 확인해줘"
  등의 요청 시 자동 활성화.
user-invocable: true
allowed-tools: Read, Write, Glob, Bash, AskUserQuestion
---

# 설치점검 스킬 (환경 점검 마법사)

새 PC에 legal-office 플러그인을 설치한 뒤 실제 업무가 가능한 상태인지 검증한다.
각 항목을 순서대로 점검하고, 마지막에 **전체 체크리스트 표**로 결과를 보고한다.
실패 항목은 해결 명령을 안내하되, **설치·로그인 등 사용자 계정이 관련된 실행은
사용자가 직접 하도록 CMD 한 줄 명령으로 제공**한다 (줄바꿈 금지).

## 점검 항목

### 1. Python 환경
```
py --version
```
- 3.11 이상 필요. `py` 런처가 없으면 python.org 설치 안내 (설치 시 "py launcher" 포함).
- 패키지 확인: `py -m pip show lxml pymupdf Pillow numpy python-docx notebooklm-py winotify` 
  - lxml·pymupdf·Pillow·numpy·python-docx: 자료 텍스트 도구(`tools/preprocess.py`·`tools/ocr/`)용 (필수)
  - notebooklm-py: NotebookLM을 보조로 쓸 때만 (선택, 0.8.0 이상)
  - winotify: 완료 알림용 (선택 — 없어도 PowerShell 폴백 동작)
- 미설치 시 안내: `py -m pip install lxml pymupdf Pillow numpy python-docx winotify` (NotebookLM을 쓰려면 `"notebooklm-py[headless,browser]"` 추가)
- **Windows 한국어 OCR 확인 (필수, 2026-10-22)**: `powershell -NoProfile -Command "[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime] | Out-Null; [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | % LanguageTag"` 결과에 `ko`가 있어야 한다. 없으면 Windows 설정 → 시간 및 언어 → 언어 → 한국어 → 언어 옵션에서 '광학 문자 인식(OCR)'을 설치하도록 안내

### 2. Node.js / npx
```
npx --version
```
- korean-law·kordoc·playwright MCP 서버 실행에 필요. 없으면 nodejs.org LTS 설치 안내.

### 3. MCP 서버 연결
현재 세션에서 아래 서버의 도구가 보이는지 확인한다:
- `korean-law` — 스모크 테스트: `search_law`로 "민법" 검색 (1건이라도 반환되면 정상)
- `kordoc` — 도구 목록 존재 확인
- `aside` — (필수, 엘박스·법고을 판례 검색) `repl` 도구가 보이는지 확인. 없으면 `%LOCALAPPDATA%\Aside\CLI\current\aside.exe`가 있는지 보고, 없으면 ONBOARDING.md 5-3대로 Aside 앱 설치·로그인과 CLI Install 뒤 Claude Code를 완전히 재시작하도록 안내한다. 엘박스 로그인은 Aside 브라우저 안에서 사용자가 직접 한다(로그인 전 다른 PC의 엘박스 탭 닫기)
- `playwright` — 도구 목록 존재 확인 (Aside를 쓸 수 없을 때 law.go.kr 예비 검색용. 실제 검색은 Chrome 디버그 모드 실행 후 가능함을 안내)
- `notebooklm` — (선택, 보조) 스모크 테스트: `nlm_list_notebooks` (아래 4번 로그인 완료 후)

플러그인 설치 직후라면 MCP 서버는 **Claude Code 재시작 후** 로드된다. 도구가 안 보이면 재시작을 먼저 안내한다.

### 4. NotebookLM 로그인 (선택 — 2026-10-22부터 보조 수단. 사용자가 원할 때만)
스토리지 파일 존재 확인: `%USERPROFILE%\.notebooklm\profiles\default\storage_state.json`

없으면 로그인 절차 안내:
1. notebooklm.exe 경로 확인: `py -c "import sysconfig; print(sysconfig.get_path('scripts'))"`
2. 사용자의 NotebookLM용 Google 이메일을 물은 뒤, master token 발급(인증 자가 회복 활성화, 최초 1회):
   `"[Scripts경로]\notebooklm.exe" login --master-token --account [이메일]`
3. 일반 로그인(storage_state.json 생성): `"[Scripts경로]\notebooklm.exe" login`
4. 완료 후 `nlm_list_notebooks`로 검증.

### 5. Codex CLI (교차 모델 질의 H 경로 — 선택)
```
codex --version
```
- 미설치 시: `npm install -g @openai/codex` 안내 후 `codex login` (ChatGPT 계정, 무료 티어 가능).
- 안내 사항: 실기록이 전송되므로 해당 ChatGPT 계정의 **"모델 개선에 데이터 사용" 설정을 꺼야** 사용 가능. 자세한 용도는 `${CLAUDE_PLUGIN_ROOT}/rules/angles.md` H절 참조.
- 사용자가 "교차 모델 질의는 안 쓴다"고 하면 건너뛰고 체크리스트에 "미사용 선택"으로 기록.

### 6. Chrome 디버그 모드 (Aside를 쓸 수 없을 때 law.go.kr 예비 검색 — 선택)
엘박스·법고을은 Aside 전용이라 Chrome으로 대신하지 않는다. Chrome 설치 확인. 검색 시 필요한 실행 명령을 미리 안내 (실행은 검색 시점에 해도 됨):
`"C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="%USERPROFILE%\chrome-debug" --no-first-run --no-default-browser-check --remote-allow-origins=*`

### 7. 법제처 Open API OC (필수 — 미설정 시 korean-law 검색 불가)
환경변수 `LAW_OC` 확인: `echo %LAW_OC%` (CMD) 또는 `$env:LAW_OC` (PowerShell).

미설정이면 다음 절차를 안내한다 (공용·타인 OC 사용 금지 — 반드시 본인 명의 발급):
1. [open.law.go.kr](https://open.law.go.kr) 회원가입 → OPEN API 활용 신청 (승인은 통상 즉시~수 시간).
2. 승인된 이메일의 아이디 부분(@ 앞)이 OC 값이다.
3. 시스템 환경변수 설정 (CMD 한 줄): `setx LAW_OC [본인아이디]`
4. 환경변수는 새 프로세스부터 적용되므로 **Claude Code를 완전히 종료 후 재시작**해야 반영된다.
5. 재시작 후 3번 항목의 korean-law 스모크 테스트로 검증.

### 8. 작업 폴더 구성 (마지막 단계)
현재 폴더가 작업 폴더다. 다음을 구성한다:
1. `cases\` 폴더 생성 (없으면).
2. `CLAUDE.md` 생성:
   - `${CLAUDE_PLUGIN_ROOT}/templates/CLAUDE.project.md`를 Read.
   - 본문의 `{{PLUGIN_ROOT}}`를 **이 플러그인의 실제 설치 경로**(이 SKILL.md가 있는 `skills\설치점검\`의 상위 2단계 폴더)로 치환.
   - 작업 폴더 루트에 `CLAUDE.md`로 저장.
   - **이미 CLAUDE.md가 있으면** 내용을 보여주고 덮어쓸지 사용자에게 확인 (AskUserQuestion).
3. 작업 폴더가 개인 문서 폴더·클라우드 동기화 폴더와 겹치지 않는지 확인 권장 (사건 데이터 민감정보).

## 결과 보고

모든 항목 점검 후 체크리스트 표로 보고한다:

| # | 항목 | 상태 | 조치 |
|---|------|------|------|
| 1 | Python + 패키지 | ✅/❌/⏭️ | (실패 시 한 줄 명령) |
| ... | | | |

- ✅ 통과 / ❌ 실패(조치 필요) / ⏭️ 선택 항목 건너뜀
- ❌ 항목이 있으면 조치 후 "설치 점검"을 다시 실행하도록 안내한다.
- 전부 통과하면 "새 사건 추가해줘"로 첫 사건을 만들 수 있다고 안내한다.
