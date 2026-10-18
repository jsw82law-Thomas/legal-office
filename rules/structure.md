# 폴더 구조 및 실행 방법 (legal-office 플러그인)

## 전체 구성

이 시스템은 두 부분으로 나뉜다.

1. **legal-office 플러그인** (`${CLAUDE_PLUGIN_ROOT}`) — 스킬·규칙·스타일·도구·MCP 서버.
   설치·업데이트는 Claude Code 플러그인 체계가 관리하며, 사용자가 내용을 수정하지 않는다.
2. **작업 폴더** (사용자별, 예: `C:\legal-work`) — 사건 데이터와 산출물.
   Claude Code를 이 폴더에서 실행한다. 최초 구성은 `설치점검` 스킬이 안내한다.

작업 폴더 구조:

```
[작업 폴더]\
├── CLAUDE.md        ← 프로젝트 지침 (설치점검 스킬이 템플릿에서 생성)
└── cases\
    └── [사건명]\    ← 아래 두 유형 중 하나
```

## 사건 폴더 유형

### 기본형: NLM 연결 사건 (신규 사건 표준)

증거·서면 원문은 NotebookLM 노트북에 업로드하고, 로컬에는 전략·양식·산출물만 둔다.

```
cases\[사건명]\
├── notebook.json    ← NotebookLM 노트북 연결 (필수 — 이 파일이 있으면 NLM이 1차 소스)
├── strategy.md      ← 전략서 (${CLAUDE_PLUGIN_ROOT}/rules/strategy.md 형식) — 전략 판단
├── record.md        ← 공방 기록 (${CLAUDE_PLUGIN_ROOT}/rules/record.md 형식) — 서면 연표·주장-반박 스레드·미반박 과제
├── templates\       ← 양식 샘플 (로컬 필수 — 번호 체계·서식 등 형식 정보는 NLM 텍스트화 과정에서 손실됨)
├── workspace\       ← 중간 작업 파일 (필요 시 자동 생성)
└── output\          ← 최종 서면 (.md)
```

- 사실관계·증거·서면 원문 조회는 `nlm_ask`·`nlm_get_source_text` 등 NLM MCP 도구로 수행한다.
- 이미지 소스(현장 사진, 캡처, 촬영본 등)도 NLM에 업로드해 조회한다 (MCP 경유 판독 검증 완료 — 사진 내 글자·숫자까지 추출됨). 단, **서면에 직접 인용할 핵심 사진의 세부(날짜·인물·문구·수치)는 작성 시 원본 파일과 대조**한다. 직접 열람이 필요한 파일은 필요할 때만 `workspace\원본\`에 임시로 두고, 대조가 끝나면 지운다. 언제 원본을 요청하고 어떻게 기록하는지는 `rules/writing.md` "원본 대조 원칙"(3층·게이트 10)을 따른다.
- **NLM은 보관소가 아니다.** 증거 원본은 전자소송·기록 사본 등 별도 원본이 존재한다는 전제이며, 이 시스템은 사본을 보관하지 않는다.

### 폴백형: 로컬 자료형 사건 (NLM 미연결)

notebook.json이 없는 사건은 input\ 직접 읽기 방식으로 동작한다.

```
cases\[사건명]\
├── input\
│   ├── 우리측\            ← 우리가 제출한 서면 일체 (형사: 기존 변호인 서면)
│   ├── 상대방\            ← 상대방 제출 서면 일체 (형사: 공소장, 검사 의견서 등)
│   ├── 증거\              ← 증거자료 (형사는 검사측\·변호인측\ 하위 구분)
│   └── 참고자료\          ← 판결문, 양형기준, 메모, 관련 자료
├── strategy.md
├── templates\
├── workspace\
└── output\
```

## 실행 방법

### 새 사건 추가
"새 사건 추가해줘. 사건명: [이름]"
→ `사건생성` 스킬 자동 실행 (기본: NLM 연결형)
→ 절차: ① 사용자가 NotebookLM에 노트북 생성·자료 업로드 (안 되어 있으면 안내)
        ② cases\[이름]\ 생성: templates\, output\ 폴더만
        ③ `nlm_list_notebooks`로 노트북 매칭 → notebook.json 생성 (맞는 노트북이 없으면 사용자 승인 뒤 `nlm_create_notebook`으로 만들고, 자료는 `nlm_add_source`로 올릴 수 있다 — 2026-10-18)
        ④ strategy.md 구축 제안 (${CLAUDE_PLUGIN_ROOT}/rules/strategy.md)
→ 민사/형사 구분은 폴더가 아닌 strategy.md·노트북 내용으로 관리한다.
→ "NLM 없이 로컬로" 지시 시에만 로컬 자료형 구조 생성
  (민사: input\우리측·상대방·증거·참고자료 / 형사: 증거\ 아래 검사측·변호인측 하위 구분)

### 사건 공방 정리 (record.md 구축·갱신)
"[사건명] 사건 정리해줘" 또는 "새 서면 정리해줘", "상대방 준비서면 들어왔어"
→ 사건정리 스킬 자동 실행: 서면 제출 연표 + 서면별 주장·증거·판례 + 공방 스레드 + 미반박 과제를 record.md에 구축·증분 갱신 (${CLAUDE_PLUGIN_ROOT}/rules/record.md)
→ 새 서면이 제출·수신될 때마다 실행하여 기존 정리에 부연

### 양식 스타일 분석
"[사건명] 양식 분석해줘" 또는 "스타일 분석해줘"
→ 양식저장 스킬 자동 실행: cases\[사건명]\templates\의 샘플 서면을 분석하여 `_style_analysis.md` 생성
→ 대표 예문 40~60개·번호 체계·어투·인용 형식 등 추출
→ 이후 서면 작성 스킬의 Step 1이 이 파일을 Read하여 스타일 mimicry에 활용

### 준비서면 작성
"[사건명] 준비서면 작성해줘"
→ 준비서면작성 스킬 자동 실행 (게이트 11개 단일 메인 작성)
→ 출력: MD 파일 (HWPX 변환 기능 폐지 — 필요 시 사용자 수동 변환)

### 법률검토
"[사건명] 법률검토해줘" 또는 법적 쟁점 분석 요청
→ 법률검토작성 스킬 자동 실행

### 전처리 (HWPX/스캔PDF 파일이 있을 때 — 로컬 자료형 사건 전용)
"[사건명] 파일 전처리해줘"
→ `py "${CLAUDE_PLUGIN_ROOT}/tools/preprocess.py" "cases\[사건명]"` 자동 실행

### 전체 사건 목록 확인
"현재 사건 목록 보여줘"

## 처리 가능 파일 형식

| 형식 | 처리 방법 |
|------|----------|
| PDF (텍스트) | Read 도구로 직접 읽기 |
| PDF (스캔본) | preprocess.py 실행 후 생성된 .txt 읽기 |
| Word (.docx) | Read 도구로 직접 읽기 |
| HWPX (.hwpx) | preprocess.py 실행 후 생성된 .txt 읽기 |
| 이미지 (jpg/png) | Read 도구로 직접 열기 (Vision으로 내용 파악) |

preprocess.py는 변환된 텍스트를 `input\[폴더명]\[파일명].txt` 형태로 저장한다.
이미 .txt 파일이 있으면 재실행하지 않아도 된다.

### NotebookLM 노트북 연결
"[사건명] 노트북 연결해줘" + 노트북 이름 또는 ID
→ `nlm_list_notebooks`로 노트북 목록 조회 → 매칭 → `notebook.json` 생성
→ `notebook.json` 형식:
```json
{
  "notebook_id": "노트북 UUID",
  "notebook_name": "노트북 제목",
  "registered_at": "등록일",
  "source_count": 소스 수
}
```
→ `notebook.json`이 있는 사건은 NotebookLM MCP 도구를 1차 소스로 사용
→ `notebook.json`이 없는 사건은 input\ 직접 읽기 방식으로 동작
