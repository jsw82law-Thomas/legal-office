# 판례·법령 검색 규칙

## 검색 체계 (2026-08-09 개정)

- **판례 검색·법리 연구**: 1차 = korean-law API + **법고을(lx.scourt.go.kr) 무조건 병행** → 부족할 때만 2차 보충(엘박스·대법원 포털·케이스노트). 법고을은 판례(하급심 포함)와 문헌(논문·평석·단행본)을 함께 제공하므로 법리 연구 시 학설·문헌 검색까지 수행한다.
- **법령 조문 확인**: korean-law API 단독 (부족 시 law.go.kr 보충). 법고을 병행 불요.
- **외부 인터넷 자료 수집은 Aside가 기본 (2026-10-16 사용자 지시)**: 판례·법령 검색뿐 아니라 공개 통계·기관 홈페이지 자료 등 외부 인터넷에서 자료를 모아야 할 때는 Aside를 적극적으로 쓴다. 특히 **Aside AI 챗(`mcp__aside__exec`)을 적극 활용**한다(사용자 지시: "어사이드의 AI 챗 기능을 적극적으로 써서 해봐"). 어디에 무슨 자료가 있는지 찾기, 여러 단계 메뉴를 거쳐 화면을 조회하기, 사이트 구조 파악처럼 탐색이 필요한 일은 `exec`에 맡긴다. 이어서 같은 세션으로 후속 지시를 보낸다(`session_id`). **`exec`가 돌려준 수치·문언·URL을 산출물에 쓰기 전에는 `repl`로 그 페이지를 열어 원문을 직접 확인한다**(원문 대조 원칙). Claude 앱의 내장 브라우저는 Aside를 쓸 수 없을 때의 예비 경로다.
- 법고을·2차 검색은 브라우저가 필요하다. **법고을·엘박스는 Aside(`mcp__aside__repl`)로만 검색한다 (2026-10-17 사용자 지시).** Aside를 못 쓰면 Playwright로 넘어가지 않고 0단계 A에 따라 사용자에게 Aside 실행·설치를 요청한다. 그래도 안 되면 API 결과만으로 진행하되 결과 보고에 **"⚠️ 법고을 병행 검색 미실행 (Aside 미연결)"** 을 표시한다. 대법원 포털·케이스노트·law.go.kr은 Aside가 기본이고, Aside를 못 쓸 때만 Chrome(디버그 모드)+Playwright MCP를 쓴다.
- 법고을은 로그인 불요이며 3PC 공통으로 사용한다.

### 검색어 설계 원칙

- **구체적 키워드**: "손해배상" 같은 추상적 법률 용어 대신 사안의 구체적 키워드로 검색한다(예: "공사 하자 보수", "임대차 보증금 반환", "의료과실 설명의무").
- **검색 범위 확장**: 법규명·판례명 검색에서 결과가 없으면 "조문제목·내용" 범위로 전환해 다시 검색한다(엘박스 `CONTENT`, 법고을 `search=2`).
- **다회 검색**: 첫 검색에서 충분한 결과가 없으면 동의어·유사 표현으로 검색어를 바꿔 재시도한다.

### 1차-A: korean-law-mcp (API 기반, 우선 사용)

브라우저 없이 즉시 사용 가능. 법제처 공공 API 기반. **버전 4.15.9 고정**(2026-10-23 올림) (`.mcp.json`에서 핀 고정 — 업그레이드는 .mcp.json 수정·커밋으로만). 구버전의 `chain_*` 8종은 4.9.x에서 제거되어 `legal_research`·`legal_analysis`로 통합됨.

#### (A) 리서치·분석 통합 도구 (복합 작업 최우선 고려)

| 도구 | 용도 |
|------|------|
| `legal_research` | 다단계 법령 리서치 통합. task: `full_research`(자연어 복합 질문 폴백·기본값) / `law_system`(법률·시행령·시행규칙 3단+위임+별표) / `action_basis`(처분·행위의 근거 추적) 등 |
| `legal_analysis` | 검증·분석 통합. **mode: `cite_check` = 판례 폐기·변경 검증** (사건번호로 후속 인용 역추적, 한국형 Citator, caseNumber 필수) / `verify_citations` = 텍스트 속 조문 인용('민법 제750조' 등) 실존 교차검증 (text 필수) 등 |

#### (B) 직접 도구 — 단일 목적 조회

| 도구 | 용도 |
|------|------|
| `search_law` | 법령·조례·행정규칙 키워드 검색 (0건 시 자치법규·행정규칙 자동 폴백) |
| `get_law_text` | 법령 조문 전문 조회 |
| `search_decisions` | 판례·헌재·조세심판 등 18개 도메인 통합 검색. 판례 본문까지 필요하면 `options.includeText=true` |
| `get_decision_text` | 판례 결정문 전문 조회 |
| `get_annexes` | 별표·서식 조회 |
| `ordinance_radar` | 조례-상위법 정비 필요성 자동 플래그 |

#### (C) 메타 도구 — 위 도구로 부족할 때

| 도구 | 용도 |
|------|------|
| `discover_tools` | 80+개 전문 도구(조세심판·관세·헌재·행정심판·공정위·개인정보위·노동위·학칙·조약·영문법령·용어사전 등) 카테고리 검색 |
| `execute_tool` | 도구명 직접 실행 프록시. **discover_tools 목록에 없는 숨은 도구도 도구명을 알면 실행 가능** (예: `cite_check` — legal_analysis의 모드와 동일 기능) |

**선택 원칙**: 복합 쟁점은 legal_research, 검증은 legal_analysis, 단일 조회는 직접 도구, 특수 도메인(공정위·노동위·조세심판 등)은 discover_tools → execute_tool.

**종료 조건**: 법령 조문 확인은 API 결과로 충분하면 여기서 종료. **판례 검색·법리 연구는 API 결과와 무관하게 1차-B(법고을) 병행 후 종합한다.**

#### 사건번호 직접 검색 워크플로

특정 사건번호(예: 2018도7709)로 판례를 찾을 때:
1. `search_decisions(query="사건번호", domain="precedent", display=20)` — display 최소 10~20
2. 결과는 관련도순이므로 **사건번호 필드를 직접 확인**해 정확히 일치하는 ID 선별
3. `get_decision_text(ID=...)`로 전문 조회

주의: `options.caseNumber` 파라미터는 실제 필터링되지 않음. query에 사건번호 직접 입력.

### 1차-B: 법고을 (lx.scourt.go.kr) — 판례·법리 연구 시 무조건 병행

법원도서관 운영. 판례(대법원·하급심·헌재·특허법원·영문·중문)와 문헌(논문·평석·단행본)을 로그인 없이 제공. 실행 절차는 아래 **브라우저 검색 플레이북 › 법고을 절차**를 따른다.

### 2차: 브라우저 검색 (엘박스 등, 보충 검색) — 엘박스는 Aside 전용, 나머지는 Aside 기본·Playwright 예비

1차(A+B) 검색으로 부족할 때만 사용한다.

| 상황 | 2차 검색 필요 |
|------|--------------|
| 1차(A+B) 결과가 부족하거나 관련도가 낮을 때 | 엘박스에서 키워드 재검색 |
| 법고을에 없는 하급심 판례·열람 제한 판례 | 엘박스에서 검색 |
| 정밀한 필터링이 필요할 때 (연도, 사건유형, 법원 등) | 법고을 상세검색 파라미터를 먼저 쓴다(1차-B). 그래도 부족하면 엘박스 고급검색 |

**검색 순서**: ① 엘박스(lbox.kr) → ② 대법원 종합법률정보(portal.scourt.go.kr) → ③ 케이스노트(casenote.kr). 법령 보충은 law.go.kr.

**엘박스는 모든 PC에서 쓴다 (2026-10-17 사용자 지시로 지정 PC 제한 폐지)**: 종전에는 환경변수 `LBOX_PC`로 정한 PC 한 대에서만 썼으나 그 제한을 없앴다. `LBOX_PC`는 더 이상 확인하지 않는다.

다만 엘박스에는 동시 로그인 기기 제한이 남아 있다. 한 PC에서 로그인하면 다른 PC의 세션이 끊길 수 있다(2026-09-16 랩탑 탭이 열린 채 데스크톱에서 로그인하자 검색 도중 데스크톱 세션이 끊긴 사고). 그래서 아래를 지킨다.

- 이 PC에서 엘박스에 새로 로그인해야 하면, 로그인 전에 사용자에게 "다른 PC에 열린 엘박스 탭을 닫아 주세요"라고 알린다.
- 검색 도중 비로그인 화면이 나오거나 `lboxToken`이 사라지면, 다른 PC의 로그인으로 세션이 끊긴 것부터 의심하고 사용자에게 재로그인을 요청한다. 그동안은 ② 대법원 포털부터 검색을 이어 간다(공통 수칙 6).

실행 절차는 아래 **브라우저 검색 플레이북**을 따른다.

---

## 브라우저 검색 플레이북 (법고을·엘박스는 Aside 전용, 나머지는 Aside 기본·Playwright 예비)

법고을(1차-B)과 2차 검색을 수행하는 모든 스킬·서브에이전트가 따르는 실행 절차다.

### 0단계: 브라우저 경로 고르기 (검색 전 필수)

브라우저 경로는 둘이다. **Aside가 기본**이다.

- **법고을·엘박스는 Aside 전용이다 (2026-10-17 사용자 지시).** Aside를 쓸 수 없으면 B 경로로 바꾸지 않는다. 아래 A의 안내대로 사용자에게 Aside 앱 실행이나 CLI 설치를 요청하고, 그동안 korean-law API 검색과 다른 사이트 검색을 먼저 진행한다. 끝내 Aside를 못 쓰면 법고을은 "⚠️ 법고을 병행 검색 미실행 (Aside 미연결)", 엘박스는 "⚠️ 엘박스 검색 미실행 (Aside 미연결)"을 결과 보고에 표시한다.
- **대법원 포털·케이스노트·law.go.kr**은 Aside를 쓸 수 없을 때만 디버그 Chrome + Playwright MCP(B 경로)로 바꾼다.

**A. Aside (기본, 2026-09-16 도입)**: `mcp__aside__repl` 도구가 ToolSearch(`select:mcp__aside__repl`)로 잡히면 바로 검색을 진행한다. 따로 띄울 것이 없다. 단, **Aside 브라우저 앱은 켜져 있어야 한다.** CLI·MCP는 앱을 띄우지 않는다(2026-09-16 확인: 앱을 끄고 `openTab`하면 8초 뒤 "Aside Browser profile for account u0 … is not connected to the daemon"으로 실패). 이 오류가 나오면 사용자에게 Aside 앱 실행을 요청한다. 앱을 다시 켜면 MCP 연결은 재시작 없이 바로 살아난다.

- Aside는 자체 프로필(`%LOCALAPPDATA%\Aside\User Data`)을 쓰므로 **로그인 세션을 디버그 Chrome과 공유하지 않는다.** 엘박스처럼 로그인이 필요한 사이트는 Aside 안에서 한 번 로그인해 두어야 한다.
- `mcp__aside__repl` 도구가 없으면: `.mcp.json`의 `aside` 서버는 `%LOCALAPPDATA%\Aside\CLI\current\aside.exe`를 부른다. 그 파일이 없는 PC는 CLI 미설치다. 사용자에게 "Aside 앱 설정 > Developers에서 CLI를 Install하고 Claude 앱을 완전히 종료했다가 다시 열어 달라"고 안내한다. 새 세션만 열어서는 `.mcp.json` 변경이 반영되지 않는다(2026-09-16 확인). 그동안 대법원 포털·케이스노트·law.go.kr은 B 경로로 가고, 법고을·엘박스는 Aside가 연결될 때까지 미룬다.

**B. Playwright MCP (예비, 대법원 포털·케이스노트·law.go.kr 전용)**: 법고을·엘박스에는 쓰지 않는다. Bash로 `netstat -ano | findstr :9222` 실행.

- **포트 열려 있음** → 검색 진행
- **포트 없음** → 사용자에게 안내 (명령어는 반드시 한 줄로 제공):
  > "추가 판례 검색을 위해 Chrome을 실행해 주세요. CMD에서 아래 명령어를 실행해 주세요:
  > `"C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="C:\Users\%USERNAME%\chrome-debug" --no-first-run --no-default-browser-check --remote-allow-origins=*`"
- 사용자가 Chrome 실행을 거부하거나 실행이 불가하면 1차(API) 결과만으로 진행하되, 결과 보고에 **"⚠️ 2차 보충 검색 미실행 (브라우저 미연결)"** 을 표시한다.

### Aside `repl` 사용법 (도구 대응표)

법고을·엘박스 절차와 공통 수칙은 Aside `repl` 기준으로 적었다(공통 수칙은 2026-10-22에 Aside 기준으로 고쳐 씀). 대법원 포털·케이스노트·law.go.kr 절차에는 예비 경로(Playwright MCP)의 도구 이름(`browser_navigate`, `browser_evaluate` 등)이 일부 남아 있다. Aside에서는 같은 일을 `mcp__aside__repl` 한 도구 안의 JS로 하므로, 절차의 **URL·파라미터·셀렉터·함정은 그대로** 두고 도구 이름만 아래 표로 바꿔 읽는다. 예비 경로로 갈 때는 표를 반대로 읽는다.

| Playwright MCP | Aside `repl` 안의 JS |
|---|---|
| `browser_navigate(url)` | `const p1 = await openTab(url)` (상호작용 가능해질 때까지 기다림. `waitForLoadState`는 부르지 않는다. 35초 시간 초과가 났다) |
| `browser_evaluate(fn)` | `await p1.evaluate(() => {...})`. 페이지 안 `fetch`+`DOMParser`도 그대로 된다 |
| `browser_snapshot` | `const s1 = await snapshot(p1, { interactive: true })` → `s1.tree`. 법고을 결과 페이지 기준 약 8,700자 |
| `browser_click(ref)` | `await p1.locator('#btn_search').click()` 또는 `p1.locator('e12')`(snapshot ref). **법고을 검색 버튼 클릭이 시간 초과 없이 된다**(2026-09-16 확인, Playwright MCP의 5초 시간 초과 증상이 없다) |
| `browser_type(text)` | `await p1.locator('#search_txt').fill('검색어')`. `fill`은 기존 값을 지우고 넣는다 |
| `browser_wait_for(text)` | `await p1.waitForSelector(sel)` 또는 `sleep(1000)` 폴링. **`waitForFunction`은 없다** |
| `browser_tabs` | `tabs` 배열, `openTab`/`closeTab`. 호출 사이에 탭과 변수가 유지된다 |
| `browser_network_requests` | 대응 도구 없음. 필요하면 `p1.evaluate`에서 `fetch`를 감싸 요청을 가로챈다(엘박스 ①항, `Request` 객체 본문은 `clone().text()`). 대법원 포털·케이스노트·law.go.kr은 B 경로로 가도 된다 |
| `browser_take_screenshot` | `display(await p1.screenshot())` |
| (긴 문자열 저장) | `await fs.writeFile('./artifacts/이름.txt', 문자열, 'utf8')`. 저장 위치는 Aside 세션 폴더(`await pwd()`로 확인. 예: `%USERPROFILE%\.aside\u\0\sessions\<세션>\artifacts\`). 판결 전문처럼 긴 문자열은 `console.log`로 받지 말고 이렇게 저장한 뒤 Read로 읽는다(2026-10-18 검증: 50,039자·7,750자 파일이 디스크에 그대로 남음) |
| (스냅샷 범위 좁히기) | `snapshot(p1, { selector: '#search_txt' })` 또는 `{ ref: 'e31' }`. 법고을 결과 화면 전체 2,740자가 입력창만 229자(2026-10-18) |
| (동작 뒤 변화만 보기) | `snapshot(p1, …)`의 `diff`. 같은 페이지 안 동작에서만 뜻이 있다(전체메뉴 열기: 트리 3,499자, diff 1,062자). 검색처럼 주소가 바뀌는 동작은 전체가 diff로 나온다 |

주의할 것:

- **호출마다 새 변수 이름을 쓴다.** 스코프가 세션 내내 유지되어 `const p1`을 두 번 선언하면 오류다.
- `openTab` 직후 `document.body`가 null일 수 있다. `evaluate` 안에서 `document.body ? document.body.innerText : ''`로 막고 1초 간격으로 폴링한다. 법고을 목록은 6~8초 안에 "총 N건"이 뜬다.
- `snapshot`의 `tree`를 `slice`로 자르면 시스템 경고가 붙는다. 자를 바에는 `evaluate`로 필요한 값만 뽑는다.
- CLI `aside repl "..."`는 한 번 실행하면 세션이 닫히고 탭도 닫힌다. 다단계 조작은 MCP 도구로 한다.
- `annotatedScreenshot(p1)`(ref 번호가 붙은 캡처)은 법고을에서 3번 중 2번 CDP 시간 초과였다(2026-10-18). 쓰지 않는다.
- REPL 전역 `fetch()`(탭 밖 쿠키 포함 요청)로 법고을 목록을 받으면 "총 0건"만 왔다(2026-10-18). 다만 그 시각 법고을이 탭 안 검색도 전부 0건이었으므로 확정하지 못했다. 목록·상세는 탭 안 `p1.evaluate`의 `fetch`로 받는다.
- `aside guide repl`은 `page.evaluate()`를 피하고 `snapshot()`으로 읽으라고 하지만, 법고을·엘박스는 `evaluate` 안 `fetch`+`DOMParser`가 검증된 방식이고 토큰도 적다. 안내문보다 이 플레이북을 따른다. Aside 내장 사이트 스킬(`aside skills list`)은 Gmail·Slack·Notion·Google·YouTube·LinkedIn뿐이라 법률 사이트용은 없다. `~/.claude/skills/aside-browser/SKILL.md`는 `aside guide`를 읽으라는 입구 한 장이다.
- **`repl` 조작은 Aside 크레딧을 쓰지 않는다** (2026-09-16 확인: 법고을·엘박스·케이스노트·대법원 포털 검색을 20회 넘게 돌린 뒤 Settings > Plan & Usage가 "100% remaining, 0 credits"). 크레딧을 쓰는 것은 `mcp__aside__exec`(Aside 에이전트 위임, Aside AI 챗)뿐이다. `exec`가 모은 내용은 `repl`로 원문을 확인한 뒤에만 쓴다(위 "외부 인터넷 자료 수집은 Aside가 기본"). 잔량은 `chrome-extension://fjdhphbdlfjogobdofoaagnlnkoibdge/main.html#/u/0/settings/billing`을 열어 읽는다.

### 공통 수칙

1. **URL 직접 진입 우선**: 검색어를 URL 쿼리에 넣어 `openTab(url)`(예비 경로: `browser_navigate`)로 바로 진입한다. 검색창 입력(`locator().fill()`, 예비: `browser_type`)은 URL 검색 패턴이 없는 사이트(대법원 포털 등)에서만 쓴다. URL 직접 진입이 UI 조작보다 빠르고 실패 지점이 적다.
2. **스냅샷 기반 상호작용**: 클릭·입력 전에 `snapshot(p1, { interactive: true })`(예비: `browser_snapshot`)로 현재 페이지 구조를 확인하고, 스냅샷이 돌려준 ref나 절차에 적힌 검증된 셀렉터(법고을 `#search_txt` 등)를 쓴다. 그 밖의 CSS 셀렉터를 추측해서 조작하지 않는다(사이트 개편에 대응).
3. **탭 관리**: 사용자가 쓰던 탭을 재사용하지 않는다. `openTab`(예비: `browser_tabs` action: new)으로 새 탭을 열어 검색하고, 같은 검색 작업 안에서는 그 탭을 재사용한다. **검색 완료 후 탭을 닫지 않는다**(사용자가 직접 관리). `repl`이 연 탭은 사이드바의 「Agent Tabs」 묶음에 들어가므로 사용자가 구분해 정리할 수 있다.
4. **로딩 대기**: 진입 직후 결과가 비어 보이면 `waitForSelector`나 1초 간격 폴링(예비: `browser_wait_for`)으로 예상 텍스트(예: "검색결과", 법령명)를 기다린 뒤 다시 읽는다. 그래도 비어 있으면 같은 URL로 1회 재진입 후 재시도한다.
5. **원문 수집 기준**: 판시사항·판결요지는 화면의 **원문 그대로** 수집한다(요약·수정·의역 금지). 긴 판결문 전문은 `p1.evaluate`(예비: `browser_evaluate`)로 본문 텍스트를 추출해도 된다. 수집 시 출처(사이트명)와 페이지 URL을 함께 기록한다.
6. **로그인 리다이렉트**: 검색 URL 진입 시 로그인 페이지로 이동하면 해당 사이트 세션이 없는 것이다. 사용자에게 로그인을 요청하고, 대기 중에는 로그인 불필요 사이트(대법원 포털·케이스노트·law.go.kr)로 넘어가 검색을 계속한다.
7. **결과 0건 처리**: 동의어·유사 표현으로 검색어를 바꿔 재시도한다. 그래도 없으면 다음 순서 사이트로 넘어가고, 모든 사이트에서 못 찾으면 `[판례 확인 필요 / 검색어: "○○○" / 추가 검색 요망]`으로 명시한다. 검색으로 확인되지 않은 판례번호·요지를 임의로 작성하지 않는다.

### 법고을 절차 (1차-B 병행 검색) — 로그인 불요, 3PC 공통, **Aside 전용**

2026-08-09 노트북에서 실접속 검증 + Playwright(디버그 Chrome) 실전 검증. 2026-09-04 데스크톱에서 Playwright·인앱 브라우저 양쪽 재검증. **2026-09-16 데스크톱에서 Aside `repl`로 재검증**: URL 직접 진입 "배임수재" 392건(2026-09-04와 일치), 페이지 안 `fetch`로 두 검색어 4.4초, 상세 페이지 `fetch`로 전문 10,209자, 문헌 목록 200(523건), `#search_txt` `fill` + `#btn_search` `click()`으로 UI 검색 61건까지 모두 정상. 아래 절차·주의사항은 전부 검증된 것만 기재.

**URL 직접 진입이 기본 (2026-09-04 변경)**: 검색 결과 URL(`/search/precedent/get/list?search_txt=...`)로 바로 들어간다. 공통 수칙 1과 같다. UI 조작이 필요 없어 실패 지점이 없고, 스냅샷을 찍지 않아도 되어 토큰도 크게 아낀다.

**⚠️ 파라미터를 다 붙여야 한다 (2026-09-09 확인)**: `search_txt`만 붙이면 HTTP 400 "Invalid input provided."가 돌아온다. UI 검색이 만드는 URL 그대로 `search_txt=...&order_by=des&order_column=d&tab_idx=0&page_no=1&display=100&search_mode=simple`을 붙이면 정상이다(판례 목록 200). **문헌은 파라미터가 다르다**: `/search/literature/get/list?search_txt=...&pdf_search_yn=Y&order_by=DESC&order_column=PUB_YEAR&tab_idx=0&page_no=1&display=10&search_mode=simple` (정확도 정렬은 `order_column=SCORE`). 판례용 파라미터(`order_by=des&order_column=d`)를 문헌에 붙이면 500 서버장애 화면이 돌아오므로, 500이 나면 서버 장애가 아니라 파라미터를 의심한다. `fetch`로 부를 때도 같은 규칙이고, `display=100`도 정상이다. 파라미터를 모르는 목록은 UI에서 검색 버튼을 JS `click()`으로 한 번 눌러 이동한 URL을 읽어 가져온다.

2026-08-09에는 URL 직접 진입이 항상 "총 0건"을 반환했으나(UI 검색 478건 대비), 2026-09-04 재검증에서 사라진 것을 확인했다. 같은 키워드 "배임수재"로 URL 직접 진입 392건, UI 검색 392건으로 일치했고 Playwright·인앱 브라우저 양쪽에서 같았다. 문헌·상세 페이지도 직접 진입이 된다.

다만 되살아날 수 있으므로 **0건이 나오면 UI 검색으로 한 번 교차 확인**한 뒤에 "판례 없음"으로 판단한다. **2026-10-18 08:30(일요일 아침)에 재발**: 직접 진입·UI 검색·새 탭·검색어("배임수재"·"권리금 회수 방해") 불문 전부 "총 0건", 점검 안내 없음, `LSPaging` 정상, 상세 페이지 직접 진입도 본문 없는 7천 자 껍데기만 왔다(같은 문서가 같은 날 오전에는 23,540자). 사이트 쪽 상태로 보인다(추론: 조건을 다 바꿔도 모두 0건). **모든 검색어가 0건이면 함정으로 보고 시간을 두고 다시 시도하며, 그 상태에서는 "판례 없음"으로 판단하지 않는다.** 상세 페이지 본문이 평소보다 크게 짧아도 같은 신호다.

**⚠️ 구문 검색이 안 된다 (검색어를 좁혀도 건수가 안 줄어든다)**: 법고을은 검색어를 단어로 쪼개 OR로 묶는다. "사용승인 취소"와 "사용승인취소"가 똑같이 2,784건이고, 큰따옴표로 묶으면 0건이 된다 (2026-09-04 확인). 검색어를 길게 써서 좁히려는 시도는 헛수고이고, 오히려 관련 없는 판례가 섞여 들어온다. 좁히는 수단은 아래 상세검색 파라미터와 사후 걸러내기 두 가지다.

**상세검색 파라미터를 URL에 붙일 수 있다**: `search_mode=detail`과 함께 쓴다. 2026-09-04에 "사용승인 취소" 2,784건이 행정 필터로 914건, 행정+대법원으로 252건까지 줄었다.

| 파라미터 | 뜻 | 값 |
|---|---|---|
| `lawGbnCd` | 사건 유형 | 민사·형사·가사·특허·조세, 행정=`06` |
| `bubGradeCd` | 법원 등급 | 대법원=`01`, 고등법원=`03`, 하급심=`04`, 헌재 |
| `sngoDayStDt` / `sngoDayEdDt` | 선고일자 범위 | |
| `display` | 페이지당 건수 | 최대 100 |

값 전체가 필요하면 상세검색 팝업(`#detail_search_pop_detail`)의 input·select를 `p1.evaluate`로 읽어 확인한다.

**검색 범위 (2026-10-17 Aside 확인)**: 판례 탭의 상세검색에는 검색 범위 항목이 없다. 범위를 고르지 않아도 **판례 탭은 본문까지 찾는다** (2026-10-17 Aside에서 확인). 요약정보가 없는 하급심 판결 두 건으로 시험했다. ① 2024. 9. 25. 선고 2023고단5097 판결 [모해위증](문서ID 2026000034145)과 2023. 11. 13. 선고 2021나16928 판결 [손해배상(기)](문서ID 3331441)이 "배임수재" 검색 첫 쪽에 나왔다. 두 판결 모두 사건명에 '배임수재'가 없고, 전문에서 '배임수재'는 이유 본문에 한 번씩만 나온다. ② 반대로 두 판결의 이유 본문에만 있는 낱말 "해임무효확인소송"(441건)과 "마을회"(31건)로 검색하자 각 판결이 첫 쪽에 나왔다. 따라서 판례 탭 결과에는 본문에만 검색어가 든 판결이 섞여 있으므로, 사건명·요지에 핵심어가 든 것만 남기는 사후 걸러내기(아래 "판례에는 정확도 정렬이 없다")가 필요하다. 범위를 고르는 칸은 아래 두 곳에만 있다.
- **법령 검색**(`/search/ordinance`): 상세검색 팝업(`#detail_search_pop01_01`)의 「법령명」·「본문검색」 단추가 URL의 `search=1`·`search=2`가 된다. 엘박스의 「조문제목·내용」에 해당하는 것이 「본문검색」(`search=2`)이다(추론: 법고을 화면에는 '조문제목'이라는 말이 없고, `search=2` 결과가 법령명에 검색어가 없는 법령까지 잡는다는 점으로 보아 본문 검색으로 보임). URL은 `/search/ordinance/get/list?search_txt=...&search=2&order_by=des&order_column=n&tab_idx=0&page_no=1&display=10&search_mode=detail`. "제3자 제공"으로 `search=1`은 0건, `search=2`는 2,374건. "개인정보 보호법"으로 `search=1`은 2건(법·시행령), `search=2`는 1,306건. `search_mode=simple`(검색어만)은 "제3자 제공"에서 0건이었다. 법령 목록의 정렬 값은 판례와 달리 `l`(법령명)·`d`(공포일자)·`n`(공포번호)·`ef`(시행일자)다.
  - ⚠️ 팝업에서 「검색」 단추로 제출하면 고르지 않은 제개정 종류 `rrClsCd=300201`(제정)이 URL에 붙어 결과가 크게 줄었다(같은 조건에서 88건, 빼면 2,374건). 원인은 미확인이다. URL로 직접 부를 때는 `rrClsCd`를 넣지 않는다.
- **전국법원주요판결 탭** (`tab_idx=3`, 2026-10-17 Aside에서 상세검색 제출 URL을 읽고 `fetch`로 검증): 상세검색의 「사건명」·「요약정보」·「본문」 체크박스가 `search_scope=title`·`summary`·`content`가 되고, 여럿을 고르면 `search_scope=title,summary,content`처럼 쉼표로 잇는다. URL은 `/search/precedent/get/list?search_txt=...&search_judgment_type=&search_case_type_code=&search_scope=summary&order_column=JUDGMENT_DATE&order_by=desc&tab_idx=3&page_no=1&display=10&search_mode=detail`. 정렬 값이 판례 탭과 다르다(`order_column=JUDGMENT_DATE`·`order_by=desc`).
  - 사건명 범위는 판결 제목 줄(법원·선고일·사건번호·[죄명·사건명])을 찾는다. "배임수재" 166건, "권리금 회수 방해" 1건.
  - 요약정보 범위는 판결마다 붙은 요약 문단을 찾는다. "배임수재" 32건, "권리금 회수 방해" 10건.
  - ⚠️ **본문(`content`) 범위는 쓸 수 없다.** "판결"·"피고인"·"원고"·"손해배상"처럼 어느 판결에나 있을 낱말도 0건이고, 화면에서 체크박스로 골라 제출해도 0건이었다. 사이트 쪽에서 이 범위가 작동하지 않는 것으로 보인다(추론: 흔한 낱말 네 개와 화면 제출 모두 0건). `summary,content`로 함께 고르면 `summary` 단독과 건수가 같다. 판결 본문에서 찾아야 하면 판례 탭(`tab_idx=0`)을 쓴다. 판례 탭 검색은 본문까지 찾는다(아래 "판례 탭은 본문까지 찾는다").
  - 범위를 고르지 않은 검색(`search_mode=simple`, 또는 `detail`에서 `search_scope` 생략)은 `search_scope=title,summary`와 건수가 같았다("판결" 28,800건, "피고인" 6,284건, "권리금 회수 방해" 10건, "배임수재" 166건). 따라서 기본 검색은 사건명과 요약정보를 함께 찾는 것으로 보인다(추론: 네 검색어 모두 건수 일치).
  - 이 탭의 정렬 선택지에는 판례 탭에 없는 `score`(정확도)와 `REG_DATE`(입력일)가 있다. `order_column=score`로 부르는 것은 시험하지 않았다.

**⚠️ 판례에는 정확도 정렬이 없다**: 정렬 항목이 사건명(`l`)과 선고일자(`d`)뿐이다. 문헌에는 정확도(SCORE) 정렬이 있으나 판례에는 없다. 따라서 **날짜순 목록을 여러 페이지 받아 사건명·요지에 핵심어가 실제로 든 것만 걸러내는 방식**으로 처리한다. 2026-09-04에 600건을 훑어 9건이 남았다.

**`fetch`로 여러 검색어를 한 번에 돌린다**: 목록·상세 모두 서버가 HTML로 내려주므로 페이지를 이동할 필요가 없다. `p1.evaluate` 안에서 `fetch`로 여러 URL을 받아 `DOMParser`로 파싱하면 한 번의 도구 호출로 검색어 여러 개를 비교하거나 여러 페이지를 훑을 수 있다. 2026-09-04 검색 한 건이 도구 호출 7회로 끝났다. **걸러내기와 요약을 페이지 안에서 끝내고 결과만 반환**해야 토큰이 절약된다.

**⚠️ 스크립트 로드 실패 함정**: 첫 진입 시 콘솔에 `LSPaging is not defined` 오류가 있으면 검색 버튼·Enter가 전부 무반응이 된다 (스크립트 로드 경합). 검색이 무반응이면 **같은 URL로 1회 재진입**하면 해결된다 (Playwright 시절 검증). Aside에는 콘솔을 읽는 도구가 없으므로 `p1.evaluate(() => typeof LSPaging)`이 `'undefined'`인지로 이 증상을 가른다(Aside에서 이 증상을 만난 기록은 아직 없다).

**검색 절차 (Aside, 2026-09-16 검증)**:
1. URL 직접 진입: `const p1 = await openTab('https://lx.scourt.go.kr/search/precedent/get/list?search_txt=...&order_by=des&order_column=d&tab_idx=0&page_no=1&display=100&search_mode=simple')`. 여러 검색어·여러 페이지는 탭을 더 열지 않고 같은 탭의 `p1.evaluate` 안에서 `fetch`로 받는다(위 "`fetch`로 여러 검색어를 한 번에 돌린다").
2. 로딩 대기: `openTab` 직후 `document.body`가 null일 수 있으므로 `evaluate` 안에서 null을 막고 1초 간격으로 폴링한다. 목록은 6~8초 안에 "총 N건"이 뜬다.
3. UI 검색이 필요할 때(0건 교차 확인, 파라미터를 모르는 목록): `https://lx.scourt.go.kr/search/precedent`(문헌은 `/search/literature`)를 열고 `await p1.locator('#search_txt').fill('검색어')` → `await p1.locator('#btn_search').click()`.
   - 검색창은 페이지에 3개 존재 (`#search_txt` 메인 / `#search_again_txt` 결과 내 재검색 / `#search_txt_detail` 상세검색) — **메인 `#search_txt`를 지정**해서 입력
   - `fill`은 기존 값을 지우고 넣으므로 앞 검색어가 이어붙지 않는다. (Playwright `browser_type`은 이어붙였다. 2026-09-04에 `배임수재권리금 회수 방해`가 된 사고)
   - Aside의 `#btn_search` `click()`은 시간 초과 없이 된다(2026-09-16, UI 검색 61건). Playwright MCP의 `browser_click` 5초 시간 초과 증상은 Aside에 없다
   - 클릭이 무반응이면 `await p1.locator('#search_txt').press('Enter')`로 제출한다. **Aside에서는 Enter 제출도 된다**(2026-10-17 데스크톱 확인: 판례 화면 "배임수재" 394건, 같은 탭 결과 화면에서 `fill`로 바꿔 넣은 "권리금 회수 방해" 63건(앞 검색어가 남지 않음), 문헌 화면 "배임수재" 209건. 셋 다 `/get/list?...` 주소로 이동하고 "총 N건"이 떴다). 2026-08-09 Playwright에서 겪은 문헌 화면 Enter 무반응은 Aside에서 재현되지 않았다
4. 검색 성공 판정: URL이 `/get/list?search_txt=...`로 바뀌고 "총 N건" 표시. 재검색도 `#search_txt`에 `fill`로 넣는다.
5. **문헌 병행**: 판례 수집 후 문헌 탭으로 이동해 같은 키워드 검색. 탭 링크에 검색어가 승계되는 경우도 있으나 **보장되지 않으므로** 문헌 페이지에서 재검색하는 것이 안전.
6. 판례 하위 탭: 판례·특허법원주요판결·헌법재판소판례·전국법원주요판결·영문판례·중문판례

**판례 상세 열람**:
- 결과 항목 클릭은 팝업 뷰어(`showViewerPopup`) 방식 — 팝업이 차단되면 항목의 onclick 속성에서 문서ID를 추출해 `https://lx.scourt.go.kr/search/detail/precedent/0/[문서ID]`로 직접 이동 (상세 페이지는 직접 진입 가능 — 검색과 다름)
- 상세 페이지 제공: 판시사항·판결요지·전문 + 참조판례·본문참조판례·원심판결·참조조문 패널
- 상세 페이지도 `fetch`로 바로 받아진다. 판결 전문 수집에 페이지 이동이 필요 없다
- **로그인 없이 판결 전문이 열린다** (2026-09-04 확인. 페이지의 `getSessionId()`가 빈 값인 비로그인 상태에서 서울고법 판결 전문 18,362자 수집)
- 하급심(고법·지법) 판결 수록. 하급심은 요약정보가 없는 경우가 있다. **"요약정보가 존재하지 않습니다"는 판시사항·판결요지 요약이 없다는 뜻이지 본문이 없다는 뜻이 아니다.** 목록만 보고 넘기지 말고 상세 페이지를 열어 확인할 것
- 상세 페이지의 【원심판결】란으로 상하심을 이을 수 있다. 대법원 판결이 원고적격만 판단하고 각하한 경우, 원심이 본안(이익교량 등)까지 설시해 두었을 수 있어 방어 쪽 논거로 쓸모가 있다

**문헌(학설·논문) 검색**:
- 자료유형: 논문·평석·단행본. 필터: 자료유형·소장처·발행처·저자·발행연도
- 정렬 기본값이 발행연도 내림차순이므로 법리 연구 시 **정확도(SCORE) 정렬로 변경** 후 수집
- 자료유형 필터는 드릴다운 방식 — 하나를 선택하면 다른 유형이 목록에서 숨겨진다. 논문·평석을 모두 보려면 필터를 해제 후 유형별로 순차 확인
- **원문 열람 가능 여부가 자료마다 다르다** (2026-09-04 확인). 법원도서관이 직접 발행·디지털화한 자료(대법원판례해설, 판례와실무 등)는 "원문보기"가 붙고 PDF 경로(`/data_lib/.../*.PDF`)가 있다. 외부 학술지 논문은 서지정보와 「권호정보」(법원도서관 소장 여부)만 있고 원문이 없다. 두 건을 보고 세운 추정이라 전체 규칙인지는 미확인
- 원문 유무는 목록 항목의 `summary_pdf_path` 값이 비어 있는지로 가른다. 비어 있으면 원문이 없다. 「권호정보」만 있고 "원문보기"가 없는 항목도 마찬가지
- 원문이 없으면 RISS·KISS 등 외부에서 따로 구해야 한다고 사용자에게 알린다. 법고을 문헌 화면의 RISS 하위 탭은 URL 직접 진입이 안 되고, 2026-09-04에 탭 이동을 시도하다 페이지가 오류로 떨어졌다
- "원문보기"의 법고을 자체 PDF 뷰어에 열람 로그인이 필요한지는 **여전히 미확인**. 원문이 있는 자료로 따로 시험할 것
- 문헌 수집 시 서지 정보(저자·게재지/발행처·발행연도)를 함께 기록

**본문 추출 주의**: 로딩 오버레이("자료를 조회중입니다") 때문에 단순 본문 추출이 오버레이만 잡을 수 있다. 로딩 대기 후 `snapshot` 또는 `p1.evaluate`로 추출한다.

### 사이트별 절차 (2차 보충)

#### ① 엘박스 (lbox.kr) — 판례 1순위, 로그인 필요, 모든 PC 사용 (위 "엘박스는 모든 PC에서 쓴다" 참조), **Aside 전용**

**Aside 경로 검증 완료 (2026-09-16, 데스크톱)**: 접속 확인 → 내부 API `fetch`(판례 4,786건 0.5초, 사건번호 1건, 논문 200건) → 전문 진입(`/case/대법원/2018도7709` 13,136자 3.3초) → UI 검색(제출 1초 뒤 `/task/…` 이동)까지 모두 정상. 엘박스는 Aside로만 검색한다(2026-10-17 사용자 지시). 아래 코드의 `p1`은 `openTab('https://lbox.kr/')`로 연 탭이다.

- **로그인은 Aside 안에서 한다.** `lboxToken` 쿠키를 Aside 프로필에서 읽으므로, 디버그 Chrome에 로그인해 두어도 쓸 수 없다.
- **로그인 전에 다른 PC의 엘박스 탭을 전부 닫는다.** 2026-09-16에 랩탑에 엘박스 탭이 열린 채 데스크톱 Aside에서 로그인했더니, 검색 도중(3분 안에) 데스크톱 세션이 끊겨 `lboxToken`이 사라졌다. 랩탑 탭을 닫고 다시 로그인한 뒤에는 재현되지 않았다. 검색 도중 비로그인 화면이 나오면 이것부터 의심한다.
- **UI 검색 절차(Aside)**: 「검색」 라디오는 `locator('button[role=radio][data-track-props*="search"]').click()`이 시간 초과 없이 된다. 검색어는 `locator('div[contenteditable=true]').first()`를 클릭한 뒤 `fill('검색어')`로 넣는다(`pressSequentially`도 된다. 둘 다 2026-09-16 확인. 첫 시도에서 `fill` 뒤 제출이 안 넘어간 것은 기기 충돌로 세션이 끊긴 탓이었다). 제출은 `evaluate(() => document.querySelector('button[aria-label="제출"]').click())`. 1초 안에 `/task/{id}`로 이동한다.
- 전문 페이지 상단의 상하심 목록은 「상**•**하위 판결」로 가운뎃점이 U+2022(•)다. 정규식에 `·`(U+00B7)만 넣으면 못 잡는다.
- 판결 전문은 `evaluate`가 돌려준 문자열을 `console.log`로 받는다.
- Aside에는 `browser_network_requests`에 해당하는 도구가 없다. 새 API type 값을 알아내는 방법은 아래 "새 type 값·옵션 값을 알아내는 방법"에 적었다.

**⚠️ 2026-09-09 사이트 개편 확인**: 종전 `https://lbox.kr/v2/search/...?query=` URL은 모두 "존재하지 않거나 삭제된 페이지"로 떨어진다. 검색은 홈 화면의 통합 입력창(모드: 자동·검색·질의·문서)에서 「검색」 모드로 실행되며, 결과는 `/task/{id}` 작업 페이지에 판례·결정례·유권해석·주석·실무서·법령·행정규칙·자치법규·내규·지침·논문·법률칼럼 탭으로 나온다. 아래 API·URL은 그날 랩탑(THOMAS_LT)에서 Playwright로 검증했고, 2026-09-16 데스크톱 Aside에서 다시 확인했다.

접속 확인: `openTab('https://lbox.kr/')` → `p1.evaluate`로 `document.body.innerText` 앞부분을 읽어 사용자 이름·플랜이 보이면 로그인 상태. 로그인 페이지가 뜨면 공통 수칙 6에 따라 처리.

**검색은 내부 API를 `fetch`로 직접 부르는 것이 기본** (UI 조작 불요, 한 번의 `p1.evaluate`로 검색어 여러 개·여러 유형 처리 가능):

```js
// lbox.kr 탭 안에서 실행. 토큰은 lboxToken 쿠키에 있다.
const tok = document.cookie.split(';').map(c=>c.trim()).find(c=>c.startsWith('lboxToken=')).slice(10);
const r = await fetch('/gw/research/api/v1/search', {method:'POST',
  headers:{'content-type':'application/json','authorization':'Bearer '+tok},
  body: JSON.stringify({type:'PRECEDENT', query:'투표증감', paging:{page:1,size:20,sort:'SCORE:DESC'}, requiresCorrection:true})});
const j = await r.json();   // j.count, j.result[]
```

**type 값 전체 (2026-10-17 데스크톱 Aside에서 결과 탭 요청을 가로채 확인하고 API 직접 호출로 검증)**. 아래 `options`가 붙은 유형은 `options`를 빼면 400이다(`STATUTE`를 `options` 없이 보내 400이 난 것을 확인. 예전에 `STATUTE`를 400으로 적은 원인으로 보임(추론: 2026-09-09 기록에 options를 붙였다는 기재가 없음)).

| `type` 값 | 카테고리(결과 탭) | 추가로 보낼 값 | 결과 항목의 주요 필드 |
|---|---|---|---|
| `PRECEDENT` | 판례 | | `mainTitle`(법원·선고일·사건번호·죄명), `snippet`(`<b>` 강조 포함), `textSubInfo.id`(예: `인천지방법원부천지원-2014고합271`), `textSubInfo.confirmed_info`(상급심 사건번호·결과) |
| `DECISION` | 결정례 | | `documentId`, `mainTitle`, `snippet`, `documentPageType`, `textSubInfo`, `isPdfViewer` |
| `INTERPRETATION` | 유권해석 | | `documentId`, `mainTitle`, `snippet`, `documentPageType`, `textSubInfo`, `isPdfViewer` |
| `SCHOLAR` | 주석·실무서 | `requiresCorrection:false` | `documentId`, `mainTitle`(절 제목), `snippet`, `textSubInfo`. 화면 탭이 쓰는 값. 예전 값 `COMMENTARY`도 같은 결과(33건 대 33건)를 돌려준다 |
| `STATUTE` | 법령 | `options:{statuteSearchType:'NAME', statuteStatuses:['CURRENT']}` | `statuteName`, `statuteNameShort`, `statuteType`, `responsibleAgency`, `precedentCount`, `children` |
| `STATUTE_ADMIN` | 행정규칙 | `options:{statuteAdminSearchType:'NAME', statuteAdminStatuses:['CURRENT']}` | `docGroupId`, `statuteName`, `fullStatuteType`, `responsibleAgency`, `children` |
| `STATUTE_ORDIN` | 자치법규 | `options:{statuteOrdinSearchType:'NAME', statuteOrdinStatuses:['CURRENT']}` | `docGroupId`, `statuteName`, `fullStatuteType`, `responsibleAgency`, `children` |
| `RULES` | 내규·지침 | `options:{searchType:'NAME', isCurrent:true}` | `title`, `org`, `children` |
| `JOURNAL` | 논문 | `requiresCorrection:false` | `docId`, `paperId`, `title`, `subTitle`, `authors`, `snippet`, `journalName`, `publicationYear`, `volumeNumber`. 화면 탭이 쓰는 값 |
| `JOURNAL_KCI` | 논문(KCI) | `requiresCorrection:false` | `url`(KCI), `title`, `authors`, `publisher`, `journal`, `publicationDate`, `hasPdf`. 화면 탭은 이 값을 쓰지 않는다. 같은 검색어로 `JOURNAL` 17,604건, `JOURNAL_KCI` 39,729건이라 수록 범위가 다르다. 둘이 어떻게 다른지는 미확인이므로 논문은 두 값을 모두 돌린다 |
| `LEGAL_COLUMN` | 법률칼럼 | | `id`, `title`, `subtitle`, `publishedAt`, `authors`, `categories`, `keywords`, `institution` |

- `BOOK`·`REFERENCE`·`PAPER`·`TRIAL_DECISION`은 400(INVALID_INPUT, 2026-09-09).
- **검색 범위 값 (2026-10-17 Aside에서 결과 탭의 범위 단추를 눌러 요청을 가로채고 API 직접 호출로 검증)**: 법령·행정규칙·자치법규·내규·지침 탭에는 범위 단추가 셋 있다. 첫째 단추(법령 탭은 「법령명」, 행정규칙은 「행정규칙명」, 자치법규는 「자치법규명」, 내규·지침은 「규정명」)가 기본값 `NAME`, 「조문제목·내용」이 `CONTENT`, 「별표·서식」이 `APPENDIX`다. 값은 위 표의 `options` 안 검색 유형 키(`statuteSearchType`·`statuteAdminSearchType`·`statuteOrdinSearchType`·`searchType`)에 넣는다. "개인정보 제3자 제공"으로 `NAME`은 네 유형 모두 0건이었고, `CONTENT`는 법령 362건·행정규칙 552건·자치법규 18,540건·내규 14건이었다. `APPENDIX`는 "개인정보"로 법령 30건·내규 5건. `CONTENT` 결과의 `children[]`에는 맞은 조문이 `indexPath`(예: `본문 > 제7조`)와 `content`(조문 본문)로 들어 있어, 법령명을 모르고 조문 문언으로 찾을 때 쓴다. `CONTENT`의 앞쪽 결과에는 어선법 시행규칙·태권도법 시행규칙 같은 법령이 나왔다. 실제로 관련 조문인지는 보지 않았으나 판례 검색처럼 낱말 단위로 넓게 잡히는 것으로 보이므로(추론: 같은 API의 판례 검색이 낱말 단위였고, 검색어와 거리가 먼 법령명이 앞에 나옴) `children[].content`를 정규식으로 걸러낸다.
- **새 type 값·옵션 값을 알아내는 방법 (2026-10-17 Aside에서 검증)**: Aside에는 `browser_network_requests`에 해당하는 도구가 없으므로 페이지의 `fetch`를 감싼다. 엘박스 앱은 `fetch`에 **`Request` 객체**를 넘기므로 `init.body`가 비어 있다. `input instanceof Request`이면 `input.clone().text()`로 본문을 읽어야 한다(처음에 `init.body`만 읽어 본문이 null로 잡혔다). 절차는 ① `/task/{id}` 결과 페이지에서 `p1.evaluate`로 `window.fetch`를 감싸 `gw/research`로 가는 요청의 주소와 본문을 `window.__lboxReq` 배열에 모은다 ② 결과 탭 버튼을 JS `click()`으로 누른다(탭 이름이 왼쪽 메뉴에도 있으면 마지막 요소가 결과 탭이다) ③ 3~4초 뒤 배열을 읽는다. 이미 한 번 불러온 탭은 다시 눌러도 요청이 나가지 않을 수 있다(2026-10-17 판례·법률칼럼 탭에서 요청이 잡히지 않음). `XMLHttpRequest`는 쓰지 않았다.
- **검색은 구문 검색이 아니다.** "투표위조"가 1,315건, "공직선거법 제249조"가 15,924건처럼 낱말 단위로 넓게 잡히므로, 결과를 페이지 안에서 정규식으로 걸러 관련 건만 반환한다 (snippet에 핵심어가 실제로 든 것만). 주석·실무서는 수록 도서가 한정되어 있어(형법·민법·상법·민사집행법·헌법론 등) 특별법 조문 해설은 없을 수 있다.
- **판결 전문**: `https://lbox.kr/case/[법원명 공백 없이]/[사건번호]`로 직접 진입 (예: `/case/인천지방법원부천지원/2014고합271`, `/case/대법원/2015도5474`). 법원명에 공백을 넣으면 404. 진입 후 `p1.evaluate`로 `document.body.innerText`를 받아 `console.log`로 꺼낸다. 본문은 좌측 메뉴·작업 목록 뒤, 「새 작업」 앞에 있다.
- 판결 페이지 상단의 「상·하위 판결」에 1심·항소심·상고심 사건번호와 결과(항소기각·상고기각 등)가 있어 상하심을 바로 잇는다.
- **UI로 검색해야 할 때**: 위 "UI 검색 절차(Aside)"를 따른다. Enter만으로는 제출되지 않았으므로(2026-09-09) 제출은 `제출` 버튼을 JS `click()`으로 누른다.
- **사건번호 검색**: `PRECEDENT` 검색의 query에 사건번호(예: `2018도7709`)를 그대로 넣으면 1건으로 정확히 잡힌다.
- **검색 범위 전환**: 법령·행정규칙·자치법규·내규·지침은 기본 검색 범위가 이름(`NAME`)이므로, 조문 문언으로 찾을 때는 처음부터 `CONTENT`로 API를 부른다. 화면에서는 「조문제목·내용」 단추(체크박스가 아니라 `role=radio` 단추)를 JS `click()`으로 누르면 바로 다시 검색된다

#### ② 대법원 종합법률정보 (portal.scourt.go.kr) — 로그인 불필요

- 진입: `https://portal.scourt.go.kr/pgp/index.on?m=PGP1001M01&l=N&c=900`
- SPA 구조라 URL 쿼리 검색이 불가 → 검색창에 키워드 입력 후 Enter(submit). Playwright는 스냅샷으로 검색창 ref를 확인해 `browser_type`
- **Aside 검증(2026-09-16)**: 검색창은 `#mf_mainFrame_ibx_srchwd`(title "판례 검색 입력창"), 검색 버튼은 `#mf_mainFrame_btn_srch`. `locator('#mf_mainFrame_ibx_srchwd')`에 `fill` → `press('Enter')`로 "권리금 회수 방해" 61건. 결과 건수는 `판례 : 61` 형식이고 선고일은 `2022.08.11`처럼 점 사이에 공백이 없다. 정규식을 그에 맞춘다
- 결과 화면의 판례/법령 등 탭 전환은 스냅샷 기반 클릭
- 구 glaw.scourt.go.kr 은 사용 불가

#### ③ 케이스노트 (casenote.kr) — 로그인 불필요

- 키워드 검색: `https://casenote.kr/search/?q=[키워드]`
- 판례 직접 조회: `https://casenote.kr/[법원명]/[사건번호]` (예: `https://casenote.kr/대법원/2018도7709`, 하급심은 `https://casenote.kr/서울중앙지방법원/[사건번호]`)
- 두 URL 형식 모두 2026-09-16 Aside에서 확인: 키워드 검색 "권리금 회수 방해" 총 9,309건(정확도순·최신순, "공개판결문만 표시" 필터, 일부 항목에 PRO 표지), `/대법원/2018도7709` 전문 19,230자(판시사항 포함, 열람 제한 없음)
- URL 직접 진입이 실패하면 메인 페이지(`https://casenote.kr`) 검색창을 스냅샷 기반으로 이용
- 열람 제한 안내가 나오면 해당 판례는 엘박스·대법원 포털로 전환

#### ④ law.go.kr — 법령 보충 전용, 로그인 불필요

- 법령 전문: `https://www.law.go.kr/법령/[법령명]` (예: `https://www.law.go.kr/법령/민법`)
- 특정 조문: `https://www.law.go.kr/법령/[법령명]/[제N조]` (예: `https://www.law.go.kr/법령/민법/제750조`)
- 조문 단위 URL은 2026-09-16 Aside에서 확인(`/법령/상가건물 임대차보호법/제10조의4` → 해당 조문 페이지). **본문이 iframe(`lsSideInfoP.do?…&joNo=0010&joBrNo=04`) 안에 있어** 바깥 `document.body.innerText`는 비어 있다. `evaluate` 안에서 `document.querySelector('iframe').src`를 `fetch`해 `DOMParser`로 읽으면 조문 전문(16,873자)이 나온다. `contentDocument`로 읽으면 1,300자만 잡히므로 `fetch` 쪽을 쓴다
- 판례는 law.go.kr 대신 1차 API(동일한 법제처 소스)를 사용한다.

### 트러블슈팅

| 증상 | 조치 |
|------|------|
| `mcp__aside__repl`이 ToolSearch에서 안 잡힘 | 0단계 A의 안내(CLI 설치 여부, Claude 앱 완전 재시작). 그동안 대법원 포털·케이스노트·law.go.kr은 B 경로, 법고을·엘박스는 Aside 연결 뒤로 미룬다 |
| Aside `openTab` 실패, `profile … is not connected to the daemon` | Aside 브라우저 앱이 꺼져 있다. 사용자에게 실행 요청(CLI가 앱을 띄우지 않는다). 켜지면 바로 재시도. 안 되면 대법원 포털·케이스노트·law.go.kr만 B 경로로 가고, 법고을·엘박스는 0단계의 미실행 표시를 남긴다 |
| Aside `repl`에서 `Identifier ... has already been declared` | 앞 호출과 같은 변수 이름을 썼다. 새 이름으로 다시 |
| Aside `repl`에서 `Cannot read properties of null (reading 'innerText')` | `openTab` 직후 `document.body`가 아직 없다. null 방어 후 폴링 |
| Aside `waitForLoadState` 시간 초과 | 부르지 않는다. `openTab`이 이미 기다린다 |
| Aside `REPL session not found` 또는 앞 호출의 변수가 `not defined` | REPL 스코프가 초기화됐다(2026-09-16에 몇 분 쉰 뒤 발생). `listBrowserTabs()`로 탭을 찾아 `attachBrowserTab()`으로 다시 붙이고 새 변수 이름으로 계속한다. 브라우저 탭은 살아 있다 |
| 엘박스 검색 도중 비로그인 화면·`lboxToken` 소실 | 다른 PC에 엘박스 탭이 열려 있는지 확인(기기 제한). 닫고 Aside에서 다시 로그인 |
| `browser_navigate` 실패, CDP 연결 오류 (B 경로) | 0단계 B로 돌아가 9222 포트 확인 → Chrome 재실행 안내 |
| Playwright 도구가 ToolSearch에서 검색 안 됨 (B 경로) | 아래 "Playwright MCP 미로드 시 대처" |
| 페이지가 빈 화면 | `browser_wait_for` → 재스냅샷 → 같은 URL 1회 재진입 |
| 로그인 페이지로 리다이렉트 | 공통 수칙 6 |
| 검색 결과 0건 | 공통 수칙 7 |
| 법고을에서 0건 | UI 검색으로 교차 확인 후 판단 (법고을 절차의 "URL 직접 진입이 기본") |
| 법고을 건수가 너무 많고 관련 없는 판례가 섞임 | 구문 검색이 안 되므로 검색어를 늘리지 말고 상세검색 파라미터로 좁힌 뒤 사후 걸러내기 |
| 법고을 목록에 "요약정보가 존재하지 않습니다" | 요약만 없는 것이므로 상세 페이지를 열어 본문 확인 |
| 법고을 문헌에 원문보기가 없음 | 외부 학술지라 원문 미제공. RISS·KISS에서 따로 구하도록 안내 |
| 법고을 재검색 결과가 이상함 | `#search_txt`에 앞 검색어가 남아 이어붙었는지 확인 (법고을 절차 3항) |

---

## 판례 인용 전 폐기·변경 검증 의무 (2026-08-09 신설)

**서면에 인용할 핵심 판례는 인용 전에 `legal_analysis(mode='cite_check', caseNumber=...)`로 폐기·변경 여부를 검증한다.** 후속 판례의 인용 계보를 역추적해 "변경·폐기 신호"를 감지하는 도구다 (전원합의체 변경 문구 등 본문 정밀 스캔 포함).

- **"변경·폐기 신호 감지" 판정 시**: 해당 판례 인용 금지. 신호를 낸 후속 판례를 확인하고 현재 법리로 대체한다.
- **"계속 인용 추정" 판정 시**: 인용 적격. 검색 결과 정리와 `strategy.md`에 검증일과 함께 기록한다.
- 부수 활용: cite_check가 반환하는 후속 인용 판례 목록은 최신 법리·유사 사안 발굴 소스로도 유용하다.
- 적용 범위: 서면 인용 예정 판례는 필수, 참고용 판례는 선택. 하급심 판례는 상급심에서 뒤집혔는지 특히 주의.

## 법령 조문 인용 전 검색 의무

법령 조문은 "알고 있다"고 판단하더라도 반드시 검색·확인한 후 기재한다.
- **기본**: `search_law` + `get_law_text`로 확인
- **API 결과 불충분 시**: law.go.kr 또는 엘박스 법령 검색(Aside)으로 보충
- **검색 없이 기재 절대 금지.** 불확실하면 `[조문 확인 필요]`로 표시.
- **서면 완성 후 일괄 검증**: 작성된 서면 텍스트를 `legal_analysis(mode='verify_citations', text=...)`에 넣으면 조문 인용의 실존 여부를 법제처 DB로 교차검증할 수 있다 (조문 인용 전용 — 판례 인용은 검증하지 못함).

## korean-law-mcp 미연결 시 대처

korean-law-mcp 도구가 사용 불가하면 브라우저 경로로 fallback한다(법고을·엘박스는 Aside, 그 밖의 사이트는 Aside, 없으면 Playwright). 단, 브라우저 경로도 모두 사용 불가하면 검색 작업을 중단한다.

## Playwright MCP 미로드 시 대처

Aside가 없으면 법고을·엘박스는 Playwright로 대신하지 않는다(0단계). Aside도 없고 Playwright MCP 도구(`mcp__playwright__browser_navigate` 등)도 ToolSearch에서 검색되지 않으면, WebFetch/WebSearch를 대체 수단으로 사용하지 않는다. 사용자에게 "브라우저 MCP가 로드되지 않았습니다. `/mcp`에서 aside 또는 playwright 서버를 재연결해 주세요."라고 안내하고, 재연결 완료까지 브라우저 검색을 진행하지 않는다.

## 검색 완료 후 브라우저 정리

Aside든 Playwright든 브라우저를 사용한 검색이 끝나도 탭을 닫지 않는다. 사용자가 직접 관리한다.
