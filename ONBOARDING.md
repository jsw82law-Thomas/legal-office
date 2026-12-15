# 동료 PC 설치 진행 순서 (파일럿 체크리스트)

설치를 진행하는 사람(관리자 또는 동료 본인)이 위에서 아래로 그대로 따라 하는 문서.
Claude Code 대화로 하는 일과 그 밖에서 하는 일을 구분해 두었다.

---

## 0. 동료 PC에 가기 전에 — 관리자가 미리 할 일 (5분)

1. 동료의 **GitHub 계정명**을 확인한다. 계정이 없으면 github.com에서 가입하게 한다 (무료).
2. 관리자 계정으로 github.com → `jsw82law-Thomas/legal-office` → **Settings → Collaborators → Add people** → 동료 계정 초대.
3. 동료가 초대 메일(또는 github.com 알림)에서 **Accept invitation**을 누르게 한다.

> 이걸 안 하면 아래 4단계에서 저장소를 못 찾는다는 오류가 난다.

## 1. 동료 PC 사전 확인 — CMD에서 (없으면 설치)

CMD를 열고 한 줄씩 실행해 버전이 나오는지 확인:

| 확인 명령 | 없으면 |
|-----------|--------|
| `git --version` | git-scm.com 설치 (기본 옵션) |
| `py --version` | python.org 설치 — 설치 화면에서 **"py launcher" 체크** (3.11 이상) |
| `npx --version` | nodejs.org LTS 설치 |

그리고 **Claude Code**가 설치되어 있고 **동료 본인 계정으로 로그인**되어 있어야 한다 (유료 플랜 필요).

## 2. 작업 폴더 만들기

탐색기에서 `C:\legal-work` 폴더를 만든다 (이름은 자유. 단, OneDrive 등 클라우드 동기화 폴더 안은 피할 것 — 사건 데이터가 들어갈 폴더다).

## 3. 그 폴더에서 Claude Code 실행

CMD 한 줄:

```
cd /d C:\legal-work && claude
```

(데스크톱 앱을 쓰면: 앱에서 폴더 열기로 `C:\legal-work` 선택)

## 4. Claude Code 입력창에 순서대로 타이핑

아래 두 줄은 대화가 아니라 **슬래시 명령**이다. 입력창에 그대로 타이핑하고 Enter:

```
/plugin marketplace add jsw82law-Thomas/legal-office
```

- 처음이면 GitHub 로그인 창(브라우저)이 뜰 수 있다 → **동료의 GitHub 계정**(0단계에서 초대 수락한 그 계정)으로 로그인.
- "저장소를 찾을 수 없음" 오류 → 0단계 초대 수락 여부부터 확인.

```
/plugin install legal-office@legal-office
```

설치가 끝나면 **Claude Code를 완전히 종료했다가 다시 실행**한다 (3단계와 같은 방법). MCP 서버는 재시작 후에 붙는다.

## 5. 이제부터는 말로 — 설치 점검

재시작한 Claude Code 대화 입력창에:

```
설치 점검해줘
```

여기서부터는 플러그인의 설치점검 스킬이 항목별로 검사하고 안내한다. 동료 본인이 직접 해야 하는 것들이 이 단계에서 나온다:

- Python 패키지 설치 (안내되는 한 줄 명령 실행)
- (선택) **NotebookLM 로그인** — 사건 자료 조회 보조로 쓸 때만. 동료 본인 Google 계정
- **Aside 브라우저 연결 확인** (필수 — 없으면 엘박스·법고을 판례 검색 불가. 설치는 아래 5-3)
- **법제처 Open API OC 발급** — open.law.go.kr에서 동료 본인 명의로 신청 후 `setx LAW_OC [아이디]` (필수 — 없으면 판례·법령 API 검색 불가. 승인 대기가 있을 수 있으니 이 항목만 나중에 마저 해도 됨)
- 작업 폴더에 CLAUDE.md 자동 생성
- (선택) Codex CLI, Chrome 디버그 모드(Aside를 쓸 수 없을 때 law.go.kr 예비 검색)

체크리스트에 ❌가 남으면 조치 후 다시 "설치 점검해줘".

## 5-1. 문체 체계 켜기 (2026-09-18 추가)

플러그인에는 한국어 문체 체계가 포함되어 있다. 세 가지로 구성되며, 첫째는 설정 한 줄, 나머지는 CMD 명령이다.

**① output style 켜기 (필수, PC마다 1회)** — Claude가 쓰는 모든 한국어 문장에 fluent-korean 규칙을 붙인다.
`%USERPROFILE%\.claude\settings.json`을 열어 `"outputStyle": "legal-office:fluent-korean"` 한 줄을 넣는다(없으면 파일 맨 위 `{` 다음 줄에). 세션을 새로 열면 첫 답변에서 "이 세션에 fluent-korean output style을 적용할까요?"라고 묻는다.

**② 윤문 스킬 (선택)** — 이미 쓴 글의 번역체·AI 티를 고칠 때 쓴다. CMD에서 한 줄씩:
`npx --yes skills add NomaDamas/k-skill --all -g`
`rmdir /s /q %USERPROFILE%\.claude\skills\hwp %USERPROFILE%\.claude\skills\korean-law-search`
`claude plugin marketplace add epoko77-ai/im-not-ai`
`claude plugin install humanize-korean@im-not-ai`

**③ 법률문서 문체 측정 meka-gwak (선택, 몇 분 걸림)** — 문서 작성 때 "법률문서"를 고르면 판결문 예문과 형태소 분포로 문체를 잰다. CMD에서 작업 폴더로 이동한 뒤 한 줄씩:
`git clone --depth 1 https://github.com/EESIZ/meka_gwak.git %USERPROFILE%\.claude\skills\meka-gwak`
`py -m venv .meka-venv && .meka-venv\Scripts\python.exe -m pip install -r %USERPROFILE%\.claude\skills\meka-gwak\requirements.txt`

②·③을 건너뛰면 그 기능만 제외되고 나머지는 그대로 동작한다.

**동작 확인**: 세션을 새로 열어 "준비서면 써 줘"라고 하면 선택 창이 뜨고 ① 학습 시킬 양식 유무 ② 문체 유형(일반/법률문서)을 묻는다. 답하기 전에는 `cases\*\workspace`·`output`에 파일을 쓰지 못한다.

## 5-2. 드라이브별 공통 규칙(CLAUDE.md) 적용 (2026-11-17 추가)

따로 설치할 것은 없다. 플러그인 훅이 알아서 한다.

- **처음 묻기**: 공통 규칙 적용 여부를 정하지 않은 드라이브(C·D·E 등)에서 새 세션을 열면, Claude가 첫 요청을 처리하기 전에 세 가지 가운데 고르게 한다. ① 적용 ② 이번 세션만 적용 안 함(다음 세션에 다시 물음) ③ 이 드라이브는 앞으로도 적용 안 함
- **기준 규칙 파일**: 규칙 내용은 배포하지 않는다. 처음 적용하는 드라이브 최상위에 있는 `CLAUDE.md`가 그 PC의 기준이 된다. 그 뒤 적용하는 드라이브에는 이 내용이 복사된다. 처음 적용한 드라이브에 `CLAUDE.md`가 없으면, 그 파일을 만든 뒤부터 기준이 된다.
- **자동 동기화**: 적용한 드라이브끼리는 `CLAUDE.md`를 같은 내용으로 유지한다. Claude가 수정한 내용은 곧바로, 직접 수정한 내용은 다음 세션을 시작할 때 다른 드라이브에 반영된다. 두 드라이브의 사본이 서로 다르게 수정되어 있으면 덮어쓰지 않고 멈춘 뒤 어느 쪽을 기준으로 할지 묻는다. 덮어쓴 사본은 `%USERPROFILE%\.claude\rules_sync\backup`에 남는다.
- **답변 끝 문체 검사**: 적용한 드라이브에서는 답변이 끝날 때마다 금지 표현을 검사해 걸린 표현을 `%USERPROFILE%\.claude\rules_sync\stylecheck_state\문체검사_기록.md`에 기록만 한다. 정정 답변을 다시 출력하지 않는다(2026-11-19 변경). 답변은 출력 문체(fluent-korean)의 법률 문체 규칙으로 처음부터 규칙을 지켜 쓴다.
- **파일 전달 전 문체 검사**: Claude가 만든 파일을 전달하거나 게시하기 직전에 금지 표현을 검사하고, 위반이 있으면 파일을 정정한 뒤 전달한다.
- **상태 확인·변경**(CMD): `py "%플러그인 폴더%\tools\rules_sync.py" status`, `set D: on`·`set D: off`·`set D: ask`. 플러그인 폴더를 모르면 Claude에게 "공통 규칙 적용 상태 보여줘"라고 하면 된다.

## 5-3. 판례 검색 준비: Aside 브라우저와 엘박스 로그인 (필수, 2026-11-24 추가)

판례는 korean-law(법제처 API)로 검색한 다음 엘박스로도 반드시 검색하고, 부족하면 법고을로 보충한다. 엘박스·법고을은 Aside 브라우저로만 접속하므로, Aside가 없으면 판례 검색 결과에 「엘박스 검색 미실행」이 표시되고 「판례를 찾지 못하였다」고 기재하지 않는다.

1. aside.com/download에서 Aside 앱을 설치하고 구글 계정으로 로그인한다.
2. 앱 설정 > Developers에서 CLI의 **Install**을 누른다. 플러그인의 `aside` 서버는 `%LOCALAPPDATA%\Aside\CLI\current\aside.exe`를 실행하므로 따로 설정할 것은 없다.
3. Claude Code(데스크톱 앱이면 앱 전체)를 완전히 종료했다가 다시 연다. 새 세션만 열어서는 `aside` 서버가 연결되지 않는다.
4. Aside 브라우저에서 lbox.kr을 열어 동료 본인 엘박스 계정으로 로그인한다. 엘박스는 계정마다 동시에 로그인할 수 있는 기기 수가 제한되어 있으므로, 다른 PC에 열린 엘박스 탭을 먼저 닫는다.
5. 확인: "설치 점검해줘"의 MCP 서버 연결 항목에서 `aside`가 ✅이면 된다.

판례를 검색할 때는 Aside 앱이 켜져 있어야 한다. 꺼져 있으면 Claude가 실행을 요청한다.

## 6. 첫 사건 만들기

전부 통과하면:

```
새 사건 추가해줘. 사건명: ○○○
```

→ 사건 폴더를 만들고 자료 등록(sources.json)과 전략서(strategy.md) 작성 절차로 이어진다.

---

## 이후 업데이트를 받는 법 (동료가)

관리자가 플러그인을 수정했다고 알리면, Claude에게 **「플러그인 업데이트 해줘」**라고 말한다. Claude가 업데이트를 끝까지 실행한다. 끝났다고 알리면 Claude를 완전히 종료했다가 다시 열고 새 대화를 시작한다. 이때 옛 버전 폴더가 삭제되고, 작업 폴더 `CLAUDE.md`의 플러그인 경로와 옛 예문이 새 버전으로 정정된다. 직접 추가한 내용은 그대로 남는다. 작업 폴더의 사건 자료(`cases\`)는 업데이트가 건드리지 않는다. 플러그인 폴더 안에 직접 만들거나 수정한 파일이 있으면 삭제하지 않고 사용자 폴더의 `legal-office_보존파일`로 옮긴 뒤 위치를 알린다.

Claude가 이 말을 알아듣지 못하는 옛 버전(0.1.4 이하)에서는 처음 한 번만 CMD에서 아래 한 줄을 실행한다.

```
claude plugin marketplace update legal-office && claude plugin update legal-office@legal-office
```
