# 문체 체계 규칙 (output style · 양식 · meka-gwak · 윤문)

문체 규칙 본문은 `${CLAUDE_PLUGIN_ROOT}/rules/wording.md`에 있고, 이 파일은 문체 질문·문체 유형·윤문 스킬 구분을 정한다.

## 1. 출력 문체 (2026-09-18, 2026-11-19 변경)

출력 문체 fluent-korean은 사용자 설정(`outputStyle`)으로 모든 세션에 적용하고, 세션을 시작할 때 적용 여부를 묻지 않는다(2026-11-19). output style 파일은 `${CLAUDE_PLUGIN_ROOT}/output-styles/fluent-korean.md`(snflkd/fluent-korean 원본 끝에 「법률 문체 규칙」 절을 더한 것. 그 절은 세션 시작 훅이 `${CLAUDE_PLUGIN_ROOT}/tools/stylecheck/rules.py`에서 자동 생성한다)이고, 켜는 방법은 ONBOARDING.md 참조.

플러그인 SessionStart 훅(`${CLAUDE_PLUGIN_ROOT}/tools/session_start.py`)은 출력 문체 설정이나 파일을 갖추지 않은 PC, MCP 패키지 새 버전(하루 한 번), 문체 훅 플러그인 미설치를 알릴 때만 지시문을 넣는다. 이 훅은 **새 세션이 열릴 때(startup)와 `/clear` 때만** 실행된다.

## 2. 문서 작성 전 질문 (2026-09-18, 예외 없음)

사용자가 어떤 문서든 작성을 시키면(서면·의견서·고소장·검토서·계약서·요약 등 종류 불문), 자료를 읽거나 strategy.md를 확인하기 전에 반드시 먼저 아래 질문을 **AskUserQuestion 도구(선택 창)**로 묻고 답을 확인한 뒤에 작성을 시작한다. 글로 묻지 않는다. 1·2·4번은 한 창에 같이 묻고, 3번은 1·2번 답이 '있음'+'법률문서'일 때만 이어서 묻는다. 묻지 않고 쓰기 시작하지 않는다.

**훅이 강제한다**: `${CLAUDE_PLUGIN_ROOT}/tools/style_gate.py`. 작성 요청이 들어오면 UserPromptSubmit 훅이 질문 지시를 끼워 넣고, 답을 기록하기 전에는 PreToolUse 훅이 `cases/*/workspace/`·`cases/*/output/` 쓰기를 막는다. 답을 받으면 `py ${CLAUDE_PLUGIN_ROOT}/tools/style_gate.py answer --template yes|no --type 일반|법률문서 [--priority 양식|메카곽|자율]`으로 기록한다. 기록은 **세션별**로 남아 같은 폴더의 다른 세션이 삭제하지 못하고, 새 세션이 열리면 그 세션의 기록을 새로 시작한다.

**사건 문서 작성 요청이 아니면 묻지 않는다**: 훅은 메시지의 낱말('문서'+'작성' 등)만 보므로 규칙·스킬·시스템 손질, 조사·보고, 자동 알림에도 지시문이 붙는다. 그런 경우는 문맥으로 걸러 이 질문을 하지 않는다. 사건 서류(서면·의견서·고소장·검토서·보고서 등)를 쓰는 요청에는 예외 없이 묻는다.

1. **"작성에 앞서 학습 시킬 문체 양식이 있으십니까"**: 양식을 따를지 정하는 질문. 있다고 하면 `_style_analysis.md`가 있으면 그 파일을, 없으면 첨부 양식을 직접 읽어 따르고, 서면을 넘길 때 양식 저장 여부를 묻는다(규칙 #15, `${CLAUDE_PLUGIN_ROOT}/rules/writing.md` 양식 로드).
2. **"문체 유형은 일반·법률문서 중 어느 것으로 할까요"**: 답에 따라 아래 3절을 적용한다. 양식(1번)과 유형(2번)이 겹치면 3번 답에 따른다.
3. **(1번 '있음' + 2번 '법률문서'일 때만) "양식 문체와 메카곽 문체가 겹치면 어느 쪽을 우선할까요: ① 양식 우선 ② 메카곽 우선 ③ 제가 문장·내용에 따라 선택"**: 이 조합에서는 `--priority 양식|메카곽|자율` 없이는 기록이 거부되므로 반드시 묻는다. 기본 원칙은 어느 층(output style·양식 예문·메카곽 예문)을 어느 문장에 쓸지 Claude가 고르는 것이지만, 양식과 메카곽이 겹치는 경우만은 사용자가 고른다.
4. **"이 문서를 읽을 사람과, 그 사람이 읽고 내리기를 바라는 판단을 아래와 같이 이해했습니다. 어느 것으로 할까요"** (2026-12-13): 자료를 읽기 전이므로 요청에서 이해한 독자와 판단을 첫 선택지(추천)로 두고(예: 「재판장 — 피고의 소멸시효 항변 배척」), 다른 후보 1~2개를 다음 선택지로 둔다. 사용자가 다른 답을 직접 입력할 수 있다. 사용자의 의도를 내가 어떻게 이해했는지 처음부터 확인받으려는 질문이다. 답은 `style_gate.py`에 기록하지 않고, 서면 작성 스킬은 선언서 맨 위 세 줄(`${CLAUDE_PLUGIN_ROOT}/rules/writing.md` 게이트 1), 스킬을 쓰지 않는 문서는 범위 단계(`${CLAUDE_PLUGIN_ROOT}/rules/writing.md` 5절)로 옮긴다. 결론 판단이 없는 서면(기일변경신청·송달장소 신고 등)이면 묻지 않는다.

## 3. 문체 유형별 적용

- **일반**: output style(fluent-korean)만 적용한다. 추가 도구 없음.
- **법률문서**: `meka-gwak` 스킬(`~/.claude/skills/meka-gwak/`)을 문체 층으로 얹는다. 기존 게이트 체계(`${CLAUDE_PLUGIN_ROOT}/rules/writing.md`)는 그대로 두고(판례가 없을 때의 처리처럼 두 규칙이 다르면 `${CLAUDE_PLUGIN_ROOT}/rules/writing.md`를 따른다), 작성 중에는 `style_check.py examples`로 같은 기능의 판결문 예문을 검색해 어휘·절 연결을 참고하며, 저장 전에 `style_check.py check`로 측정 → 퇴고 → `--before`로 재측정한다. 파이썬은 저장소 안 작업 폴더의 `.meka-venv/Scripts/python.exe`(ONBOARDING.md의 meka-gwak 설치 절차로 만든 가상환경). 훅은 프로젝트 폴더 기준으로 찾는다(`MEKA_PYTHON` 환경변수로 변경할 수 있다). 분야는 `civil`/`criminal`/`administrative`, 문서 종류는 `complaint`/`brief`/`opinion` 등 실제 역할대로 지정한다. 문장 길이는 참고 수치일 뿐이고 길이 때문에 문장을 나누거나 합치지 않는다.
  - **훅이 강제한다**: 법률문서 유형에서는 `py ${CLAUDE_PLUGIN_ROOT}/tools/style_gate.py measure --file <원고> --domain … --doc-type … --before <퇴고 전 원고>`로 재측정한 기록(`cases/<사건>/workspace/_style_log.jsonl`, 원고 해시)이 있어야 `output/` 쓰기와 `gen_hwpx.py` 실행이 허용된다. 저장 직전의 재측정은 `recheck.py`가 다른 검사와 함께 실행한다(`${CLAUDE_PLUGIN_ROOT}/rules/writing.md` 게이트 11 3번). `--before`는 내용이 다른 이전본이어야 한다. 양식이 있으면 양식 원문 예문도 같은 도구로 재어 기준으로 삼는다(판결문 분포와 개조식 양식은 다르다). 사용자 지시로 어미·문장 방식을 양식 원문과 다르게 쓰는 사건(예: 합쇼체 양식을 명사형 종결로 쓰는 사건)은 양식 원문이 기준이 될 수 없으므로, 사건 `_style_analysis.md`에 지정된 사용자 승인 기준 문단을 재어 기준으로 삼는다. 기준 문단이 지정되어 있지 않으면 검토 신호를 기록만 하고, 신호 때문에 문장을 변경하지 않는다(2026-11-19).

## 4. 한국어 윤문 스킬 구분 (2026-09-18)

이미 쓴 글의 번역체·AI 티를 수정할 때, 짧은 글(답변·이메일·몇 문단)은 `korean-humanizer`(k-skill), 긴 글(의견서·서면 수십 쪽)이나 변경률 검증이 필요할 때는 `humanize-korean`(im-not-ai 플러그인, 사전 채점·다중 호출·변경률 스크립트 판정)을 쓴다. 둘은 같은 방법론이라 한 글에 둘 다 돌리지 않는다.
