# -*- coding: utf-8 -*-
"""
문서 작성 전 두 가지 질문을 강제하는 훅 모음 (2026-09-18 사용자 지시).

질문: ① 학습 시킬 문체 양식이 있는가  ② 문체 유형은 일반·법률문서 중 무엇인가
     ③ (①양식 있음 + ②법률문서일 때만) 양식 문체와 메카곽 문체가 겹치면 무엇을 우선하나
        양식 우선 / 메카곽 우선 / 자율(Claude가 문장·내용에 따라 고름)

동작
  prompt   (UserPromptSubmit) 사용자 메시지가 문서 작성 요청으로 보이고 아직 답을 기록하지
           않았으면, 두 질문을 먼저 하라는 지시를 Claude 앞에 끼워 넣는다.
  write    (PreToolUse: Write|Edit|MultiEdit) 답 기록이 없는데 cases/*/workspace/ 또는
           cases/*/output/ 아래에 쓰려 하면 막는다.
  answer   (Claude가 Bash로 실행) 사용자 답을 기록한다.
             py style_gate.py answer --template yes|no --type 일반|법률문서 [--priority 양식|메카곽|자율]
             --priority 는 양식 yes + 법률문서 조합에서 필수. 없으면 기록을 거부한다.
  reset    (SessionStart) 기록을 지운다.

기록 파일은 %TEMP%/claude-style-gate/<프로젝트 경로 해시>.json 이다. 세션이 아니라 프로젝트
단위로 관리하므로, 같은 프로젝트를 두 세션이 동시에 열면 한쪽이 기록한 답을 다른 쪽도 본다.
"""

import argparse
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")

# 기록은 프로젝트 루트 단위로 둔다. os.getcwd()를 그대로 쓰면 Claude가 Bash에서 cd 한 뒤
# 작업 폴더가 바뀌어 같은 프로젝트인데도 다른 기록 파일을 찾는 사고가 났다(2026-09-19).
# 우선순위: CLAUDE_PROJECT_DIR(훅 실행 시 Claude Code가 넣어 줌) → 현재 폴더에서 위로
# 올라가며 CLAUDE.md 또는 .claude/ 가 있는 첫 폴더 → 현재 폴더.
def _project_root():
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env and os.path.isdir(env):
        return os.path.abspath(env)
    cur = os.path.abspath(os.getcwd())
    while True:
        if os.path.exists(os.path.join(cur, "CLAUDE.md")) or os.path.isdir(os.path.join(cur, ".claude")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return os.path.abspath(os.getcwd())
        cur = parent


PROJECT = _project_root()
GATE_DIR = os.path.join(tempfile.gettempdir(), "claude-style-gate")
# 플러그인으로 설치되면 CLAUDE_PLUGIN_ROOT/tools/ 에, 저장소에서는 ${CLAUDE_PLUGIN_ROOT}/tools/ 에 있다
_PLUGIN = os.environ.get("CLAUDE_PLUGIN_ROOT")
SELF = (os.path.join(_PLUGIN, "tools", "style_gate.py") if _PLUGIN
        else "${CLAUDE_PLUGIN_ROOT}/tools/style_gate.py").replace("\\", "/")

# 문서 작성 요청으로 볼 낱말. 넓게 잡는다. 오탐이면 Claude가 문맥으로 걸러도 된다
DOC_WORDS = r"(준비서면|답변서|소장|항소이유서|상고이유서|의견서|고소장|고발장|검토서|검토의견|계약서|" \
            r"약정서|진술서|신청서|변론|증인신문|요약|보고서|초안|서면|문서)"
WRITE_WORDS = r"(작성|써|쓰|만들|초안|드래프트|정리해|뽑아)"

QUESTIONS = (
    "1. 작성에 앞서 학습 시킬 문체 양식이 있으십니까\n"
    "2. 문체 유형은 일반·법률문서 중 어느 것으로 할까요\n"
    "3. (1번이 '있음'이고 2번이 '법률문서'일 때만) 양식 문체와 메카곽 문체가 겹치면 어느 쪽을 우선할까요: "
    "① 양식 우선 ② 메카곽 우선 ③ 제가 문장·내용에 따라 선택"
)
ANSWER_CMD = ("`py " + SELF + " answer --template yes|no --type 일반|법률문서 "
              "[--priority 양식|메카곽|자율]`")


def marker_path():
    os.makedirs(GATE_DIR, exist_ok=True)
    key = hashlib.md5(PROJECT.lower().encode()).hexdigest()[:12]
    return os.path.join(GATE_DIR, key + ".json")


def read_marker():
    try:
        with open(marker_path(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def is_doc_request(prompt: str) -> bool:
    return bool(re.search(DOC_WORDS, prompt) and re.search(WRITE_WORDS, prompt))


def cmd_prompt():
    data = json.load(sys.stdin)
    prompt = data.get("prompt", "") or ""
    if not is_doc_request(prompt) or read_marker():
        return
    ctx = (
        "[문서 작성 게이트] 이 메시지는 문서 작성 요청으로 보인다. 사용자 지시(2026-09-18, 예외 없음): "
        "자료를 읽거나 strategy.md를 확인하거나 스킬을 부르기 전에, 첫 답변에서 아래 질문을 반드시 AskUserQuestion 도구(선택 창)로 묻고 "
        "답을 기다린다. 답을 받으면 " + ANSWER_CMD + " 으로 기록한 뒤에 작성에 들어간다. "
        "양식 있음+법률문서이면 3번 답(--priority)이 없는 한 기록되지 않는다. 기록 전에는 workspace/·output/에 쓸 수 없다.\n"
        + QUESTIONS
    )
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                             "additionalContext": ctx}}, ensure_ascii=False))


def cmd_write():
    data = json.load(sys.stdin)
    path = (data.get("tool_input") or {}).get("file_path", "") or ""
    norm = path.replace("\\", "/").lower()
    if not re.search(r"/cases/[^/]+/(workspace|output)/", norm):
        return
    if read_marker():
        return
    reason = (
        "[문서 작성 게이트] 문체 질문에 대한 답이 기록되어 있지 않아 산출물 폴더에 쓸 수 없다. "
        "사용자에게 AskUserQuestion 도구(선택 창)로 먼저 묻는다.\n" + QUESTIONS + "\n답을 받으면 " + ANSWER_CMD + " 으로 기록한다."
    )
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))


def cmd_answer(args):
    overlap = args.template == "yes" and args.type == "법률문서"
    if overlap and not args.priority:
        sys.stderr.write("기록 거부: 양식 있음 + 법률문서 조합은 양식 문체와 메카곽 문체가 겹친다. "
                         "사용자에게 '① 양식 우선 ② 메카곽 우선 ③ 제가 선택' 중 하나를 묻고 --priority 로 넘겨라.\n")
        sys.exit(2)
    rec = {"template": args.template, "type": args.type,
           "priority": args.priority if overlap else None,
           "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    with open(marker_path(), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False)
    print(f"기록: 양식={args.template}, 유형={args.type}, 우선={rec['priority'] or '해당 없음'}")


def cmd_reset():
    try:
        os.remove(marker_path())
    except FileNotFoundError:
        pass


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prompt")
    sub.add_parser("write")
    sub.add_parser("reset")
    a = sub.add_parser("answer")
    a.add_argument("--template", choices=["yes", "no"], required=True)
    a.add_argument("--type", choices=["일반", "법률문서"], required=True)
    a.add_argument("--priority", choices=["양식", "메카곽", "자율"])
    args = ap.parse_args()
    {"prompt": cmd_prompt, "write": cmd_write, "reset": cmd_reset}.get(args.cmd, lambda: cmd_answer(args))()


if __name__ == "__main__":
    main()
