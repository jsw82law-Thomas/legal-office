# 법률 사건 서면 자동 작성 시스템 (legal-office)

## 절대 규칙
**모든 작업을 시작하기 전에 반드시 메모리(MEMORY.md 및 관련 파일)를 먼저 읽고, 기록된 피드백·프로세스·규칙을 확인한 후 작업에 착수할 것.** 사용자가 별도로 면제하지 않는 한 예외 없음.

## 프로젝트 개요
법원 제출용 서면을 작성하는 AI 시스템. 각 사건에는 `strategy.md` 전략서 1개 파일로 승부처·무기·상대방 주장·증거 공백을 기록하고, 사실관계·증거·판례 등 정보는 NotebookLM에서 직접 조회한다. 서면 작성 시 **메인이 단일 컨텍스트에서 직접** 게이트 11개를 통과하며 작성한다.

이 시스템의 스킬·규칙·도구는 **legal-office 플러그인**으로 설치되어 있다.

- 플러그인 설치 경로 (이하 "플러그인 루트"): `{{PLUGIN_ROOT}}`
- 스킬·규칙 본문에 나오는 `${CLAUDE_PLUGIN_ROOT}`는 위 플러그인 루트를 가리킨다.
- 사건 데이터는 이 작업 폴더의 `cases\` 아래에만 둔다. 플러그인 폴더는 수정하지 않는다.

## 아키텍처
- **자료 검토**: NotebookLM이 1차 소스. 사건 폴더에 `notebook.json`이 있으면 NotebookLM MCP 도구(`nlm_ask` 등)로 증거·서면을 직접 조회. 없으면 input\ 직접 읽기로 폴백
- **전략 참조**: 사건당 `strategy.md` 1개 파일. 쟁점별 유불리·승부처·무기·공백 등 전략적 판단만 기록
- **공방 기록**: 사건당 `record.md` — 서면 연표·주장-반박 스레드·미반박 과제 (`사건정리` 스킬이 관리)
- **서면 작성**: 메인 단일 컨텍스트 + 게이트 11개. NotebookLM 반복 상세화 원칙 적용
- **원본 대조**: NLM 답변을 서면에 옮길 때 금액·날짜·문언·인용은 ① `nlm_find_in_source`로 NLM 텍스트와 대조하고 ② 그래도 부족할 때만 사용자에게 외부 원본을 요청해 대조하며 ③ `workspace/04b_source_check.md`에 기록한다(게이트 10). 플러그인 훅 `source_gate.py`가 기록 없는 `output/` 쓰기를 막는다. 상세는 `rules/writing.md` "원본 대조 원칙"

## 규칙 파일 참조

아래 트리거 조건에 해당하면 **반드시** 해당 규칙 파일을 Read한 후 작업에 착수할 것. (경로는 플러그인 루트 기준)

| 트리거 조건 | 반드시 Read할 파일 |
|------------|-------------------|
| 판례·법령 검색 작업 시 | `rules/search.md` |
| 서면 작성 작업 시 | `rules/writing.md`, `rules/strategy.md` |
| 사건 추가·폴더 생성·파일 전처리 시 | `rules/structure.md` |
| 스킬 실행 시 | `rules/skills.md` |
| 사용자가 스킬 목록을 물을 때 | `rules/skill_list.md` (그대로 출력, 다시 쓰지 않음) |
| 전략서 구축·업데이트 시 | `rules/strategy.md` |
| 공방 기록(record.md) 구축·갱신 시 | `rules/record.md` |
| 승부처 판정·공방 대응 착안·공격각도 스캔 시 | `rules/angles.md` |
| 고소장·고소대리의견서 작성 시 | `rules/criminal_complaint.md` |

## 운영 규칙
- **한국어 윤문 스킬 구분 (2026-09-18)**: 이미 쓴 글의 번역체·AI 티를 고칠 때, 짧은 글(답변·이메일·몇 문단)은 `korean-humanizer`(k-skill), 긴 글(의견서·서면 수십 쪽)이나 변경률 검증이 필요할 때는 `humanize-korean`(im-not-ai 플러그인, 사전 채점·다중 호출·변경률 스크립트 판정)을 쓴다. 둘은 같은 방법론이라 한 글에 둘 다 돌리지 않는다.
- **세션 시작 시 output style 질문 (2026-09-18)**: 플러그인 훅(`tools/session_start.py`)이 세션마다 상태를 알려 준다. 첫 답변을 내기 전에 반드시 "이 세션에 fluent-korean output style을 적용할까요?"라고 **AskUserQuestion 도구(선택 창)**로 먼저 묻는다. 글로 묻지 않는다. output style 파일은 플러그인 루트의 `output-styles/fluent-korean.md`(snflkd/fluent-korean 원본 그대로)이고, 켜는 방법은 ONBOARDING.md 참조.
- **문서 작성 전 두 가지 질문 (2026-09-18, 예외 없음)**: 사용자가 어떤 문서든 작성을 시키면(서면·의견서·고소장·검토서·계약서·요약 등 종류 불문), 자료를 읽거나 strategy.md를 확인하기 전에 반드시 먼저 아래 질문을 **AskUserQuestion 도구(선택 창)**로 묻고 답을 받은 뒤에 작성에 들어간다. 글로 묻지 않는다. 1·2번은 한 창에 같이 묻고, 3번은 1·2번 답이 '있음'+'법률문서'일 때만 이어서 묻는다. 묻지 않고 쓰기 시작하지 않는다.
  **훅이 강제한다**: 플러그인 루트의 `tools/style_gate.py`. 작성 요청이 들어오면 UserPromptSubmit 훅이 질문 지시를 끼워 넣고, 답을 기록하기 전에는 PreToolUse 훅이 `cases/*/workspace/`·`cases/*/output/` 쓰기를 막는다. 답을 받으면 `py "${CLAUDE_PLUGIN_ROOT}/tools/style_gate.py" answer --template yes|no --type 일반|법률문서 [--priority 양식|메카곽|자율]`으로 기록한다. 기록은 세션이 새로 열리면 지워진다.
  1. **"작성에 앞서 학습 시킬 문체 양식이 있으십니까"** — 양식저장 스킬을 발동할지 정하는 질문. 있다고 하면 양식저장을 먼저 돌려 `_style_analysis.md`를 만들고 그 문체로 쓴다.
  2. **"문체 유형은 일반·법률문서 중 어느 것으로 할까요"** — 답에 따라 아래를 적용한다. 양식(1번)과 유형(2번)이 겹치면 3번 답에 따른다.
     - **일반**: output style(fluent-korean)만 적용한다. 추가 도구 없음.
  3. **(1번 '있음' + 2번 '법률문서'일 때만) "양식 문체와 메카곽 문체가 겹치면 어느 쪽을 우선할까요: ① 양식 우선 ② 메카곽 우선 ③ 제가 문장·내용에 따라 선택"** — 이 조합에서는 `--priority 양식|메카곽|자율` 없이는 기록이 거부되므로 반드시 묻는다. 기본 원칙은 어느 층(output style·양식 예문·메카곽 예문)을 어느 문장에 쓸지 Claude가 고르는 것이지만, 양식과 메카곽이 겹치는 경우만은 사용자가 고른다.
     - **법률문서**: `meka-gwak` 스킬(`~/.claude/skills/meka-gwak/`)을 문체 층으로 얹는다. 기존 게이트 체계(rules/writing.md)는 그대로 두고, 작성 중에는 `style_check.py examples`로 같은 기능의 판결문 예문을 검색해 어휘·절 연결을 참고하며, 저장 전에 `style_check.py check`로 측정 → 퇴고 → `--before`로 재측정한다. 파이썬은 작업 폴더의 `.meka-venv/Scripts/python.exe`(ONBOARDING.md의 meka-gwak 설치 절차로 만든 가상환경). 분야는 `civil`/`criminal`/`administrative`, 문서 종류는 `complaint`/`brief`/`opinion` 등 실제 역할대로 지정한다. 문장 길이는 참고 수치일 뿐이고 길이 때문에 문장을 나누거나 합치지 않는다.
- **서면 작성 전 strategy.md 확인**: 서면 작성 요청을 받으면 해당 사건의 `strategy.md` 존재 여부를 먼저 확인한다. 있으면 전략 참조로 사용하고, 없으면 구축을 먼저 제안한다. 사실관계·증거 등 정보는 NotebookLM(1차) 또는 input\ 직접 읽기(폴백)로 조회한다.
- **HWPX 변환 기능 폐지**: 모든 서면 작성 스킬은 MD 산출물 생성으로 종결한다. HWPX 형식이 필요한 경우 사용자가 한글에서 수동으로 변환한다 (`rules/hwpx.md` 참조).
- 법률검토 요청 시 법률검토작성 스킬을 실행한다 (검토 내용을 대화로 별도 출력하지 않음).
- CMD 명령어를 사용자에게 제공할 때는 반드시 한 줄로 작성한다 (줄바꿈 시 CMD가 별개 명령으로 실행).
- 환경·연결 문제가 의심되면 `설치점검` 스킬을 실행한다.

## Python 실행 환경
- 실행: `py` 런처 (Python 3.11 이상)
- 필수 패키지: lxml, notebooklm-py(0.8.0 이상)
- 전처리 도구 (HWPX·PDF·DOCX → 텍스트): 플러그인 루트의 `tools/preprocess.py` (notebook.json 없는 사건의 폴백용)
