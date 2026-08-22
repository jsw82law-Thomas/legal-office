---
name: 사건생성
description: >
  새 사건 등록 마법사. NLM 연결형(기본) 또는 로컬 자료형 사건 폴더를 생성하고
  notebook.json 매핑·strategy.md 구축까지 안내한다. "새 사건 추가해줘",
  "사건 만들어줘", "사건 등록", "새 사건" 등의 요청 시 자동 활성화.
user-invocable: true
allowed-tools: Read, Write, Glob, Bash, AskUserQuestion
---

# 사건생성 스킬 (새 사건 등록 마법사)

작업 폴더의 `cases\` 아래에 새 사건 폴더를 만든다. 상세 구조 기준은
`${CLAUDE_PLUGIN_ROOT}/rules/structure.md` — 이 파일을 먼저 Read한 후 진행한다.

## 처리 절차

### 1단계: 사건명·유형 확정
- 사건명을 확인한다 (사용자가 이미 말했으면 다시 묻지 않는다).
- 같은 이름의 폴더가 `cases\`에 이미 있으면 중단하고 알린다.
- 유형은 **NLM 연결형이 기본**. 사용자가 "NLM 없이", "로컬로"를 명시한 경우에만 로컬 자료형.

### 2단계-A: NLM 연결형 (기본)
1. `nlm_list_notebooks`로 사용자의 노트북 목록을 조회하여 사건명과 매칭되는 노트북을 찾는다.
2. **노트북이 없으면**: 사용자에게 NotebookLM(notebooklm.google.com)에서 ① 사건 노트북 생성 ② 소송기록·증거·서면 업로드를 안내하고, 완료를 기다렸다가 다시 조회한다.
3. 폴더 생성: `cases\[사건명]\templates\`, `cases\[사건명]\output\`
4. `notebook.json` 생성 (structure.md의 형식: notebook_id, notebook_name, registered_at, source_count)
5. `nlm_list_sources`로 소스 목록을 확인해 연결을 검증한다.

### 2단계-B: 로컬 자료형 ("NLM 없이" 지시 시)
- 민사/형사 구분을 확인한 후 structure.md의 폴백형 구조대로 폴더 생성:
  - 민사: `input\우리측`, `input\상대방`, `input\증거`, `input\참고자료`, `templates`, `output`
  - 형사: `input\우리측`, `input\상대방`, `input\증거\검사측`, `input\증거\변호인측`, `input\참고자료`, `templates`, `output`
- 자료 투입 후 HWPX·스캔PDF가 있으면 전처리 실행을 안내:
  `py "${CLAUDE_PLUGIN_ROOT}/tools/preprocess.py" "cases\[사건명]"`

### 3단계: 후속 작업 제안 (AskUserQuestion)
사건 폴더 생성 완료를 보고하고, 다음 중 무엇을 이어서 할지 묻는다:
1. **전략서(strategy.md) 구축** — `${CLAUDE_PLUGIN_ROOT}/rules/strategy.md` Read 후 절차 수행 (권장)
2. **공방 기록(record.md) 구축** — `사건정리` 스킬 연결
3. **양식 분석** — templates\에 샘플 서면을 넣은 뒤 `양식저장` 스킬 연결
4. **나중에** — 종료

## 주의
- 이 스킬은 폴더·매핑 파일 생성까지만 담당한다. 전략서·공방 기록의 실제 구축은 해당 규칙·스킬이 수행한다.
- 사건 데이터는 작업 폴더 밖(플러그인 폴더 등)에 만들지 않는다.
