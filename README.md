# legal-office — 법률 서면 작성 시스템 (사무실 공용 플러그인)

법원 제출용 서면(준비서면·변론요지서·고소장·법률검토의견서·증인신문사항)을
게이트 기반 프로세스로 작성하는 Claude Code 플러그인.
사실관계·증거는 사건 폴더의 원본 자료를 직접 읽어 확인하고(자료 목록 `sources.json`과 쪽별 텍스트), 전략은 사건별 `strategy.md`로 관리한다. NotebookLM은 사용자가 지시할 때만 보조로 쓴다.

처음 쓰는 분은 `서면작성_길잡이.html`을 브라우저로 열어 보세요. 사용 전 준비, 서면이 완성되는 순서, Claude가 묻는 것, 저장이 막힐 때의 대처를 쉽게 풀어 썼고 질문 찾기 창이 있습니다.

## 구성 요소

| 구성 | 내용 |
|------|------|
| 스킬 | 설치점검, 플러그인업데이트, 사건생성, 사건정리, 사건요약, 양식저장, 서면검토, 판례검색, 준비서면작성, 형사변론작성, 고소장작성, 법률검토작성, 증인신문작성, notebooklm, court-draft(참조), _common(참조) |
| 규칙 | rules/ — 게이트 11개(writing), 전략서(strategy), 공방 기록(record), 검색(search), 착안(angles), 고소장(criminal_complaint), 구조(structure), 스킬(skills), 스킬 목록(skill_list), hwpx |
| MCP 서버 | korean-law(법제처 API), kordoc(한국 문서), aside(엘박스·법고을 판례 검색 브라우저), playwright(Aside를 쓸 수 없을 때 law.go.kr 예비 검색), notebooklm(플러그인 내장 서버, 보조) |
| 훅 | Stop(답변 끝 문체 검사, 걸린 표현을 기록만 함), SessionStart(output style 확인·MCP 새 버전 알림·드라이브별 공통 규칙 동기화·대화가 요약된 뒤 단계별 규칙을 다시 읽으라는 안내), UserPromptSubmit·PreToolUse(문체·단계별 규칙 읽기·원본 대조·자료 확인·요지 대조·논리 점검 게이트. `tools/gates.py`가 여섯을 한 번에 돌리고, 셸 명령으로 사건 output에 쓰는 것도 막는다), PreToolUse(파일 전달 전 문체 검사), PostToolUse(NotebookLM 질의 기록) |
| 템플릿 | templates/CLAUDE.project.md — 작업 폴더용 프로젝트 지침 (설치점검 스킬이 생성) |

## 설치 (동료용)

### 사전 요구사항
- Windows + [Claude Code](https://code.claude.com) 설치
- git 설치 및 GitHub 계정 (이 비공개 저장소에 대한 읽기 권한 초대 필요)
  - 인증은 `gh auth login` 또는 git credential manager 로그인으로 준비
- Python 3.11 이상 (`py` 런처 포함 설치)
- Node.js (npx — MCP 서버 실행용)
- Aside 브라우저 앱과 CLI (엘박스·법고을 판례 검색용, 필수. 설치 절차는 ONBOARDING.md 5-3)
- Chrome (Aside를 쓸 수 없을 때 law.go.kr 예비 검색용, 선택)

### 설치 절차
1. Claude Code에서 마켓플레이스 추가:
   ```
   /plugin marketplace add jsw82law-Thomas/legal-office
   ```
2. 플러그인 설치:
   ```
   /plugin install legal-office@legal-office
   ```
3. Claude Code 재시작.
4. 작업 폴더를 만들고 (예: `C:\legal-work`) 그 폴더에서 Claude Code를 실행한 뒤:
   ```
   설치 점검해줘
   ```
   → `설치점검` 스킬이 Python 패키지·MCP 연결(Aside 포함)·법제처 OC·작업 폴더 구성을 순서대로 점검·안내한다. NotebookLM 로그인은 보조로 쓰려는 사용자만 한다.

### 개인 계정 자원 (각자 준비)
| 자원 | 용도 | 준비 |
|------|------|------|
| Google 계정 + NotebookLM | 사건 자료 조회 보조 (선택, 사용자가 지시할 때만. 사실 확인은 사건 폴더의 원본 자료를 직접 읽어 한다) | 쓰려면 각자 계정으로 노트북 생성. 로그인은 설치점검이 안내 |
| Aside 계정 | 엘박스·법고을 판례 검색 브라우저 (**필수**) | aside.com/download에서 앱 설치 후 구글 계정으로 로그인, 앱 설정 > Developers에서 CLI 설치 (ONBOARDING.md 5-3) |
| ChatGPT 계정 + Codex CLI | 교차 모델 질의 (놓친 쟁점 탐지, 선택) | 무료 티어 가능. "모델 개선에 데이터 사용" 설정 끄기 |
| 엘박스 계정 | 판례 1차 검색 (korean-law와 함께 **필수**, Aside 브라우저로 접속) | 계정별 로그인 기기 제한 있음 — 등록된 PC에서만. 계정이 없으면 검색 결과에 「엘박스 검색 미실행」이 표시된다 |
| 법제처 Open API OC | korean-law MCP 식별자 (**필수**) | [open.law.go.kr](https://open.law.go.kr)에서 OPEN API 활용 신청 후, 승인된 이메일 아이디(@ 앞부분)를 환경변수 `LAW_OC`로 설정. 미설정 시 판례·법령 API 검색 불가 |

## 업데이트

관리자가 수정을 알리면 Claude에게 **「플러그인 업데이트 해줘」**라고 말한다. Claude가 업데이트를 끝까지 실행한다. 끝났다고 알리면 Claude를 완전히 종료했다가 다시 열고 새 대화를 시작한다. 이때 옛 버전 폴더가 삭제되고, 작업 폴더 `CLAUDE.md`의 플러그인 경로와 규칙 문구가 새 버전에 맞게 갱신된다. 직접 추가한 내용은 그대로 남는다. 작업 폴더의 사건 자료(`cases\`)는 업데이트가 건드리지 않는다. 플러그인 폴더 안에 직접 만들거나 수정한 파일이 있으면 삭제하지 않고 사용자 폴더의 `legal-office_보존파일`로 옮긴 뒤 위치를 알린다.

Claude가 이 말을 알아듣지 못하는 옛 버전(0.1.4 이하)에서는 처음 한 번만 CMD에서 아래 한 줄을 실행한다.

```
claude plugin marketplace update legal-office && claude plugin update legal-office@legal-office
```

## 데이터 취급 원칙
- 사건 데이터(`cases\`)는 **각자 작업 폴더에만** 둔다. 이 저장소에는 사건 데이터·의뢰인 정보를 절대 커밋하지 않는다.
- NotebookLM은 보관소가 아니다. 증거 원본은 전자소송·기록 사본 등 별도 원본이 존재한다는 전제.
