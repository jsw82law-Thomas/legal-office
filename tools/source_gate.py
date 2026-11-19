# -*- coding: utf-8 -*-
"""
원본 대조 게이트 훅 (2026-09-19 사용자 지시, 2026-11-19 원고 해시 추가).

사건 자료가 연결된 사건(sources.json 또는 옛 notebook.json 있음)의 최종 서면을 cases/<사건>/output/ 에 쓰기 전에,
원본 대조 기록(workspace/04b_source_check.md, 원고가 여럿이면 04b_source_check_<원고 이름>.md)이 갖춰져 있고
그 기록이 지금 저장하는 원고 내용으로 남아 있는지 확인한다. 규칙 본문은 ${CLAUDE_PLUGIN_ROOT}/rules/writing.md "원본 대조 원칙"과 게이트 10.

동작
  write   (PreToolUse: Write|Edit|MultiEdit) cases/<사건>/output/ 아래에 쓸 때 확인한다.
          .md 문서는 그 내용의 해시가 대조 기록에 있어야 하고, 그 밖의 문서는 대조 표만 확인한다.
  record  (Claude가 Bash로 실행) 대조 표가 통과 조건을 갖췄으면 원고 내용의 해시를 표 파일 끝에 기록한다.
            py source_gate.py record --file <원고.md>
          원고를 고치면 다시 대조하고 record 한다. 같은 표를 다른 원고에 그대로 쓰면 기록을 거부한다.
  check   (Claude가 Bash로 실행) 미리 확인한다.
            py source_gate.py check --case <사건 폴더> [--file <원고.md>]

통과 조건(표 파일):
  - 표 머리글 "| 서면 기재 항목 |" 바로 아래에 데이터 행이 한 줄 이상 있다(표가 끝난 뒤의 다른 표는 세지 않는다).
  - '일치 여부' 칸이 '불일치'인 행은 '조치' 칸이 비어 있지 않다.
  - 대조할 사실 기재가 없는 문서는 줄 맨 앞에 "대조 항목 없음: {사유}" 한 줄로 대신한다.

2026-11-19 수정(시험 파일 ${CLAUDE_PLUGIN_ROOT}/tools/tests/test_gates.py G3-3~G3-6에서 확인한 결함):
  다른 문장 속 「대조 항목 없음」으로 통과, 표 아래 다른 표의 행을 데이터로 셈, 불일치 행의 조치가 비어도 통과,
  원고 해시가 없어 다른 원고의 대조 기록으로 통과.
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_common import (setup_io, load_hook_input, self_path, table_file_for, append_record,  # noqa: E402
                         find_record, table_files, content_sha)

setup_io()

BASE = "04b_source_check"
CHECK_FILE = BASE + ".md"
HEADER = "| 서면 기재 항목 |"
NONE_RE = re.compile(r"(?m)^\s*(?:[-*]\s*)?대조 항목 없음\s*[:：]\s*\S.*$")
MARK = "<!-- 원본 대조 원고 해시:"
SEP = re.compile(r"^\s*\|[\s\-:|]+\|\s*$")

SELF = self_path("source_gate.py")


def case_dir_of(path: str):
    """cases/<사건>/... 경로에서 사건 폴더를 뽑는다. 아니면 None."""
    norm = os.path.abspath(path).replace("\\", "/")
    m = re.search(r"^(.*/cases/[^/]+)/", norm, re.IGNORECASE)
    return m.group(1) if m else None


def target(case_dir):
    # 자료 직접 확인형(sources.json, 2026-10-22 기본형)과 옛 NLM 연결 사건(notebook.json)이 대상이다
    return any(os.path.exists(os.path.join(case_dir, f)) for f in ("sources.json", "notebook.json"))


def table_check(path):
    """(통과 여부, 사유, 표 블록) — 표 블록은 기록 줄을 뺀 표 부분(또는 '대조 항목 없음' 줄)."""
    try:
        text = open(path, encoding="utf-8").read()
    except FileNotFoundError:
        return False, "workspace/%s 가 없다." % os.path.basename(path), ""
    m = NONE_RE.search(text)
    if m:
        return True, "", m.group(0).strip()
    if HEADER not in text:
        return False, "표 머리글 '%s' 이 없다." % HEADER, ""
    lines = text.splitlines()
    start = next(i for i, ln in enumerate(lines) if HEADER in ln)
    head = [c.strip() for c in lines[start].strip().strip("|").split("|")]
    block, rows = [lines[start]], []
    for ln in lines[start + 1:]:
        if not ln.strip().startswith("|"):
            break  # 표가 끝남. 그 아래 다른 표는 세지 않는다
        block.append(ln)
        if SEP.match(ln):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if any(cells):
            rows.append(cells)
    if not rows:
        return False, "표에 데이터 행이 없다.", ""
    if "일치 여부" in head and "조치" in head:
        i_ok, i_act = head.index("일치 여부"), head.index("조치")
        for r in rows:
            if len(r) > max(i_ok, i_act) and "불일치" in r[i_ok] and not r[i_act].strip(" -"):
                return False, "불일치 행의 조치 칸이 비어 있다: %s" % r[0], ""
    return True, "", "\n".join(block)


def verdict(case_dir, text=None):
    """(통과 여부, 사유). text가 있으면 그 원고 내용의 기록까지 본다."""
    if not target(case_dir):
        return True, ""
    files = table_files(case_dir, BASE)
    if not files:
        return False, "workspace/%s 가 없다." % CHECK_FILE
    if text is None:
        reasons = []
        for p in files:
            ok, why, _ = table_check(p)
            if ok:
                return True, ""
            reasons.append("%s: %s" % (os.path.basename(p), why))
        return False, "; ".join(reasons)
    return find_record(case_dir, BASE, MARK, text, table_check)


def new_text(path, ti, tool):
    if tool == "Write":
        return ti.get("content") or ""
    try:
        text = open(path, encoding="utf-8").read()
    except Exception:
        text = ""
    edits = ti.get("edits") or [{"old_string": ti.get("old_string", ""), "new_string": ti.get("new_string", ""),
                                 "replace_all": ti.get("replace_all", False)}]
    for e in edits:
        old, new = e.get("old_string", ""), e.get("new_string", "")
        if old:
            text = text.replace(old, new) if e.get("replace_all") else text.replace(old, new, 1)
    return text


def cmd_write(data=None):
    data = load_hook_input(data)
    ti = data.get("tool_input") or {}
    path = ti.get("file_path", "") or ""
    norm = os.path.abspath(path).replace("\\", "/")
    if not re.search(r"/cases/[^/]+/output/", norm, re.IGNORECASE):
        return
    case_dir = case_dir_of(path)
    if not case_dir:
        return
    text = new_text(path, ti, data.get("tool_name", "")) if norm.lower().endswith(".md") else None
    ok, why = verdict(case_dir, text)
    if ok:
        return
    reason = (
        "[원본 대조 게이트] 최종 서면을 output/ 에 쓰기 전에 이 원고 내용으로 원본 대조를 기록해야 한다. "
        + why + " ${CLAUDE_PLUGIN_ROOT}/rules/writing.md '원본 대조 원칙'(게이트 10)에 따라 workspace/" + CHECK_FILE
        + "(원고가 여럿이면 " + BASE + "_<원고 이름>.md)에 서면에 옮긴 금액·날짜·이름·조항 문언·인용을 전처리 텍스트(_text)와 "
        "원본 쪽 그림(`preprocess.py <사건> --page <자료 ID> <쪽>`)으로 대조해 표 '" + HEADER +
        " 전처리 텍스트 | 대조 원본 | 일치 여부 | 조치 |'에 항목별로 기재하고(불일치 행은 조치 기재), "
        "대조할 사실 기재가 없으면 줄 맨 앞에 '대조 항목 없음: {사유}' 한 줄을 기재한 뒤, `py " + SELF +
        " record --file <원고>`로 원고 내용을 기록한다. 원고를 고쳤으면 다시 대조하고 기록한다."
    )
    import json
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))


def cmd_record(args):
    path = os.path.abspath(args.file)
    case_dir = case_dir_of(path)
    if not case_dir:
        print("원고가 cases/<사건>/ 아래에 있지 않다.")
        sys.exit(1)
    table = table_file_for(case_dir, BASE, path)
    ok, why, block = table_check(table)
    if not ok:
        print("기록 거부: " + why)
        sys.exit(1)
    ok, msg = append_record(table, MARK, path, open(path, encoding="utf-8").read(), block)
    print(msg)
    sys.exit(0 if ok else 1)


def cmd_check(args):
    case = os.path.abspath(args.case)
    text = open(args.file, encoding="utf-8").read() if args.file else None
    ok, why = verdict(case, text)
    print("통과" if ok else "불통과: " + why)
    if text is not None:
        print("원고 해시: " + content_sha(text)[:12])
    sys.exit(0 if ok else 1)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("write")
    r = sub.add_parser("record")
    r.add_argument("--file", required=True)
    c = sub.add_parser("check")
    c.add_argument("--case", required=True)
    c.add_argument("--file")
    args = ap.parse_args()
    if args.cmd == "write":
        cmd_write()
    elif args.cmd == "record":
        cmd_record(args)
    else:
        cmd_check(args)


if __name__ == "__main__":
    main()
