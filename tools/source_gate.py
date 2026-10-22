# -*- coding: utf-8 -*-
"""
원본 대조 게이트 훅 (2026-09-19 사용자 지시).

사건 자료가 연결된 사건(sources.json 또는 옛 notebook.json 있음)의 최종 서면을 cases/<사건>/output/ 에 쓰기 전에,
workspace/04b_source_check.md(원본 대조 기록)가 갖춰져 있는지 확인한다. 규칙 본문은
${CLAUDE_PLUGIN_ROOT}/rules/writing.md "원본 대조 원칙"과 게이트 10.

동작
  write   (PreToolUse: Write|Edit|MultiEdit)
          cases/<사건>/output/ 아래에 쓰려는데 그 사건에 sources.json(2026-10-22 기본형) 또는
          notebook.json이 있고 workspace/04b_source_check.md 가 없거나 비어 있으면 막는다.
  check   (Claude가 Bash로 실행) 특정 사건의 기록이 게이트를 통과하는지 미리 본다.
            py source_gate.py check --case <사건 폴더 경로>

통과 조건: 04b_source_check.md 안에
  - 표 머리글 "| 서면 기재 항목 |" 과 데이터 행이 한 줄 이상 있거나
  - "대조 항목 없음" 이라는 문구와 그 사유가 있어야 한다.
"""

import argparse
import io
import json
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")

CHECK_FILE = "04b_source_check.md"
HEADER = "| 서면 기재 항목 |"
NONE_MARK = "대조 항목 없음"

_PLUGIN = os.environ.get("CLAUDE_PLUGIN_ROOT")
SELF = (os.path.join(_PLUGIN, "tools", "source_gate.py") if _PLUGIN
        else "${CLAUDE_PLUGIN_ROOT}/tools/source_gate.py").replace("\\", "/")


def case_dir_of(path: str):
    """cases/<사건>/output/... 경로에서 사건 폴더를 뽑는다. 아니면 None."""
    norm = os.path.abspath(path).replace("\\", "/")
    m = re.search(r"^(.*/cases/[^/]+)/output/", norm, re.IGNORECASE)
    return m.group(1) if m else None


def verdict(case_dir: str):
    """(통과 여부, 사유) — 통과면 사유는 빈 문자열."""
    # 자료 직접 확인형(sources.json, 2026-10-22 기본형)과 옛 NLM 연결 사건(notebook.json)이 대상이다
    if not any(os.path.exists(os.path.join(case_dir, f)) for f in ("sources.json", "notebook.json")):
        return True, ""
    check = os.path.join(case_dir, "workspace", CHECK_FILE)
    if not os.path.exists(check):
        return False, "workspace/%s 가 없다." % CHECK_FILE
    try:
        text = open(check, encoding="utf-8").read()
    except Exception as e:
        return False, "workspace/%s 를 읽지 못했다: %s" % (CHECK_FILE, e)
    if NONE_MARK in text:
        # "대조 항목 없음" 뒤에 사유가 한 글자라도 있어야 한다
        tail = text.split(NONE_MARK, 1)[1].strip(" :：-\n\t")
        if tail:
            return True, ""
        return False, "'%s' 뒤에 사유가 없다." % NONE_MARK
    if HEADER not in text:
        return False, "표 머리글 '%s' 이 없다." % HEADER
    lines = text.splitlines()
    start = next(i for i, ln in enumerate(lines) if HEADER in ln) + 1
    data_rows = [ln for ln in lines[start:]
                 if ln.strip().startswith("|")
                 and not re.match(r"^\s*\|[\s\-:|]+\|\s*$", ln)   # 구분선
                 and ln.strip("| \t")]
    if not data_rows:
        return False, "표에 데이터 행이 없다."
    return True, ""


def cmd_write():
    data = json.load(sys.stdin)
    path = (data.get("tool_input") or {}).get("file_path", "") or ""
    case_dir = case_dir_of(path)
    if not case_dir:
        return
    ok, why = verdict(case_dir)
    if ok:
        return
    reason = (
        "[원본 대조 게이트] 최종 서면을 output/ 에 쓰기 전에 원본 대조 기록이 있어야 한다. "
        + why + " ${CLAUDE_PLUGIN_ROOT}/rules/writing.md '원본 대조 원칙'(게이트 10)에 따라 workspace/" + CHECK_FILE
        + " 를 먼저 만든다. 서면에 옮긴 금액·날짜·이름·조항 문언·인용을 전처리 텍스트(_text)와 원본 쪽 그림"
        "(`preprocess.py <사건> --page <자료 ID> <쪽>`)으로 대조하고, 판독이 안 되면 사용자에게 확인을 요청한 뒤, "
        "표 '" + HEADER + " 전처리 텍스트 | 대조 원본 | 일치 여부 | 조치 |' 에 "
        "항목별로 적는다. 대조할 사실 기재가 정말 없으면 '" + NONE_MARK + ": {사유}' 한 줄을 적는다. "
        "미리 확인하려면 `py " + SELF + " check --case <사건 폴더>`."
    )
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))


def cmd_check(args):
    ok, why = verdict(os.path.abspath(args.case))
    print("통과" if ok else "불통과: " + why)
    sys.exit(0 if ok else 1)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("write")
    c = sub.add_parser("check")
    c.add_argument("--case", required=True)
    args = ap.parse_args()
    if args.cmd == "write":
        cmd_write()
    else:
        cmd_check(args)


if __name__ == "__main__":
    main()
