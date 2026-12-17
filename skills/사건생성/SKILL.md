---
name: 사건생성
description: >
  새 사건 등록 마법사. 자료 직접 확인형 사건 폴더를 생성하고
  자료 등록(sources.json)·텍스트 만들기·strategy.md 구축까지 안내한다. "새 사건 추가해줘",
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
- 민사/형사 구분을 확인한다.

### 2단계: 폴더 생성과 자료 등록 (2026-10-22 개편 — NotebookLM 연결형 폐지)
1. structure.md의 기본형 구조대로 폴더 생성:
   - 민사: `input\우리측`, `input\상대방`, `input\증거`, `input\참고자료`, `templates`, `output`
   - 형사: `input\우리측`, `input\상대방`, `input\증거\검사측`, `input\증거\변호인측`, `input\참고자료`, `templates`, `output`
2. 사용자에게 자료를 받는다. 사건 폴더 `input\`에 넣게 하거나, 수사기록처럼 큰 원본은 위치(경로)만 받는다(복사하지 않는다).
3. 자료를 등록하고 텍스트를 만든다(structure.md '사건 자료 준비'):
   - input\ 아래: `py "${CLAUDE_PLUGIN_ROOT}/tools/preprocess.py" "cases\[사건명]"`
   - 바깥 원본: `py "${CLAUDE_PLUGIN_ROOT}/tools/preprocess.py" "cases\[사건명]" --add <파일|폴더> --group 수사기록`
   - 스캔 PDF가 수백 쪽이 넘으면 백그라운드로 돌리고, 끝나면 `--status`로 확인해 표·사진 확인용 PDF 위치를 알린다.
4. NotebookLM은 사용자가 지시할 때만 보조로 연결한다(`${CLAUDE_PLUGIN_ROOT}/rules/notebooklm.md`).

### 3단계: 후속 작업 제안 (AskUserQuestion)
사건 폴더 생성 완료를 보고하고, 다음 중 무엇을 이어서 할지 묻는다:
1. **전략서(strategy.md) 구축** — `${CLAUDE_PLUGIN_ROOT}/rules/strategy.md` Read 후 절차 수행 (권장)
2. **공방 기록(record.md) 구축** — `사건정리` 스킬 연결
3. **양식 분석** — templates\에 샘플 서면을 넣은 뒤 `양식저장` 스킬 연결
4. **나중에** — 종료

## 주의
- 이 스킬은 폴더 생성과 자료 등록·텍스트 만들기까지만 담당한다. 전략서·공방 기록의 실제 구축은 해당 규칙·스킬이 수행한다.
- 사건 데이터는 작업 폴더 밖(플러그인 폴더 등)에 만들지 않는다.
