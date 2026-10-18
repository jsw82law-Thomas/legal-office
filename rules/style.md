# 문체 체계 규칙 (output style · 양식 · meka-gwak · 윤문)

2026-10-16 CLAUDE.md 운영 규칙에서 옮겨 왔다. 내용은 옮기기 전과 같다.

## 1. 세션 시작 시 output style 질문 (2026-09-18)

`.claude/settings.json`의 SessionStart 훅(`${CLAUDE_PLUGIN_ROOT}/tools/session_start.py`)이 세션마다 상태를 알려 준다. 첫 답변을 내기 전에 반드시 "이 세션에 fluent-korean output style을 적용할까요?"라고 **AskUserQuestion 도구(선택 창)**로 먼저 묻는다. 글로 묻지 않는다. output style 파일은 `_config/output-styles/fluent-korean.md`(snflkd/fluent-korean 원본 그대로)이고, 다른 PC 설정은 `_config/SYNC_PLAN.md` 참조.

## 2. 문서 작성 전 질문 (2026-09-18, 예외 없음)

사용자가 어떤 문서든 작성을 시키면(서면·의견서·고소장·검토서·계약서·요약 등 종류 불문), 자료를 읽거나 strategy.md를 확인하기 전에 반드시 먼저 아래 질문을 **AskUserQuestion 도구(선택 창)**로 묻고 답을 받은 뒤에 작성에 들어간다. 글로 묻지 않는다. 1·2번은 한 창에 같이 묻고, 3번은 1·2번 답이 '있음'+'법률문서'일 때만 이어서 묻는다. 묻지 않고 쓰기 시작하지 않는다.

**훅이 강제한다**: `${CLAUDE_PLUGIN_ROOT}/tools/style_gate.py`. 작성 요청이 들어오면 UserPromptSubmit 훅이 질문 지시를 끼워 넣고, 답을 기록하기 전에는 PreToolUse 훅이 `cases/*/workspace/`·`cases/*/output/` 쓰기를 막는다. 답을 받으면 `py ${CLAUDE_PLUGIN_ROOT}/tools/style_gate.py answer --template yes|no --type 일반|법률문서 [--priority 양식|메카곽|자율]`으로 기록한다. 기록은 세션이 새로 열리면 지워진다.

1. **"작성에 앞서 학습 시킬 문체 양식이 있으십니까"**: 양식저장 스킬을 발동할지 정하는 질문. 있다고 하면 양식저장을 먼저 돌려 `_style_analysis.md`를 만들고 그 문체로 쓴다.
2. **"문체 유형은 일반·법률문서 중 어느 것으로 할까요"**: 답에 따라 아래 3절을 적용한다. 양식(1번)과 유형(2번)이 겹치면 3번 답에 따른다.
3. **(1번 '있음' + 2번 '법률문서'일 때만) "양식 문체와 메카곽 문체가 겹치면 어느 쪽을 우선할까요: ① 양식 우선 ② 메카곽 우선 ③ 제가 문장·내용에 따라 선택"**: 이 조합에서는 `--priority 양식|메카곽|자율` 없이는 기록이 거부되므로 반드시 묻는다. 기본 원칙은 어느 층(output style·양식 예문·메카곽 예문)을 어느 문장에 쓸지 Claude가 고르는 것이지만, 양식과 메카곽이 겹치는 경우만은 사용자가 고른다.

## 3. 문체 유형별 적용

- **일반**: output style(fluent-korean)만 적용한다. 추가 도구 없음.
- **법률문서**: `meka-gwak` 스킬(`~/${CLAUDE_PLUGIN_ROOT}/skills/meka-gwak/`)을 문체 층으로 얹는다. 기존 게이트 체계(`${CLAUDE_PLUGIN_ROOT}/rules/writing.md`)는 그대로 두고, 작성 중에는 `style_check.py examples`로 같은 기능의 판결문 예문을 검색해 어휘·절 연결을 참고하며, 저장 전에 `style_check.py check`로 측정 → 퇴고 → `--before`로 재측정한다. 파이썬은 `_system/.meka-venv/Scripts/python.exe`(kiwipiepy 설치본). 분야는 `civil`/`criminal`/`administrative`, 문서 종류는 `complaint`/`brief`/`opinion` 등 실제 역할대로 지정한다. 문장 길이는 참고 수치일 뿐이고 길이 때문에 문장을 나누거나 합치지 않는다.
  - **훅이 강제한다(2026-09-26)**: 문체 답만 기록하고 meka-gwak을 적용하지 않은 사고(김포 수사보고) 뒤, 법률문서 유형에서는 `py ${CLAUDE_PLUGIN_ROOT}/tools/style_gate.py measure --file <원고> --domain … --doc-type … --before <퇴고 전 원고>`로 재측정한 기록(`cases/<사건>/workspace/_style_log.jsonl`, 원고 해시)이 있어야 `output/` 쓰기와 `gen_hwpx.py` 실행이 허용된다. 측정 뒤 원고를 고치면 다시 잰다. `--before`는 내용이 다른 이전본이어야 한다. 양식이 있으면 양식 원문 예문도 같은 도구로 재어 기준으로 삼는다(판결문 분포와 개조식 양식은 다르다).

## 4. 한국어 윤문 스킬 구분 (2026-09-18)

이미 쓴 글의 번역체·AI 티를 고칠 때, 짧은 글(답변·이메일·몇 문단)은 `korean-humanizer`(k-skill), 긴 글(의견서·서면 수십 쪽)이나 변경률 검증이 필요할 때는 `humanize-korean`(im-not-ai 플러그인, 사전 채점·다중 호출·변경률 스크립트 판정)을 쓴다. 둘은 같은 방법론이라 한 글에 둘 다 돌리지 않는다.
