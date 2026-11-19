# -*- coding: utf-8 -*-
"""
요지(개요)·소결 ↔ 본문 대조 게이트 (2026-10-02 사용자 지시).

계기: 중앙대 '선거관계서류 사후 수정의 범죄 성립 검토' 수사보고에서 본문(3. 7)·4. 2)·4. 3))은
투표록 추가 기재를 공용서류무효로도 검토한다고 썼는데 1. 요지에는 그 범죄명이 없었다. 요지에는
공문서위조·공인부정사용·허위공문서작성·직권남용권리행사방해도 빠져 있었다. 개요 단계에서 떠올린
착안(투표록 공용서류무효)을 판례 검색 결과로 다시 거르지 않고 본문에 남긴 것도 같은 원인이다.
요지는 글 전체의 핵심을 포괄해야 하고, 범죄 성립 검토에서 핵심은 범죄명과 결론이다.
규칙 본문은 ${CLAUDE_PLUGIN_ROOT}/rules/writing.md 「전체 점검」의 요지 대조.

동작
  extract  (Claude가 Bash로 실행) 원고에서 요지 블록·본문 절·소결마다 나오는 범죄명(검토 항목)을
           뽑아 대조용 목록과 '빠진 곳 후보'를 출력한다. 판단은 사람이(Claude가) 하고 결과를
           workspace/04c_summary_match.md 표로 남긴다.
             py summary_gate.py extract --file 원고.md [--terms 추가어1,추가어2]
  record   (Claude가 Bash로 실행) 04c 표가 통과 조건을 갖췄는지 보고, 통과하면 그 원고 내용의
           해시를 04c 끝에 적는다. 원고를 고치면 다시 extract → 표 갱신 → record 해야 한다.
             py summary_gate.py record --file 원고.md
  write    (PreToolUse: Write|Edit|MultiEdit) cases/<사건>/output/ 에 쓰는 .md 내용에 요지·개요
           제목이 있으면, 그 내용의 해시가 04c 에 기록되어 있어야 허용한다.
  bash     (PreToolUse: Bash|PowerShell) gen_*hwpx*.py 로 한글 파일을 만들 때, 인자로 준 원고(.md)에
           요지·개요 제목이 있으면 그 해시가 04c 에 기록되어 있어야 한다. 원고 인자가 없으면
           04c 가 통과 조건을 갖췄는지만 본다.
  check    (Claude가 Bash로 실행) 미리 확인한다.
             py summary_gate.py check --file 원고.md

04c 통과 조건 (원고가 여럿이면 원고마다 04c_summary_match_<원고 이름>.md에 표를 따로 둔다)
  - 2026-11-19: 기록 줄에 그때의 표 해시를 함께 남긴다. 저장할 때 표가 그 뒤 바뀌었으면 다시 record 해야 하고,
    같은 표를 다른 원고에 그대로 쓰는 record는 거부한다(시험 G4-5: 원고A의 표로 원고B가 통과하던 결함).
  - 표 머리글 "| 요지 항목 |" 과 데이터 행이 한 줄 이상 있다.
  - '일치' 칸에 '불일치'가 적힌 행은 '조치' 칸이 비어 있지 않다.
  - 요지가 없는 문서라면 "대조 항목 없음: {사유}" 한 줄로 대신한다.
"""

import argparse
import datetime
import hashlib
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_common import (setup_io, HWPX_GEN, load_hook_input, self_path, table_file_for,  # noqa: E402
                         append_record, find_record, table_files)

setup_io()

BASE = "04c_summary_match"
CHECK_FILE = BASE + ".md"
HEADER = "| 요지 항목 |"
NONE_MARK = "대조 항목 없음"
HASH_MARK = "<!-- 검증 원고 해시:"
# 2026-11-19: 서면 스킬 원고(「## 1. 검토 범위와 결론」처럼 첫 절에 결론을 먼저 쓰는 양식)도 요지 절로 본다.
# 규칙 시험(2026-11-18)에서 이 제목을 인식하지 못해 요지 대조 훅이 원고를 대상에서 놓쳤다.
SUMMARY_HEAD = re.compile(r"(?m)^#{1,2}\s*(?:(?:\d+\.\s*)?[^\n]*(요지|개요|결론 요약|검토 결과)|1\.\s*[^\n]*결론)")
SUMMARY_TITLE = re.compile(r"요지|개요|결론 요약|검토 결과")

SELF = self_path("summary_gate.py")

# 범죄 성립 검토에서 쓰는 검토 항목. '죄'로 끝나는 말은 아래 정규식으로도 잡는다.
KNOWN = [
    "공문서변조", "공문서위조", "허위공문서작성", "변조공문서행사", "위조공문서행사", "허위작성공문서행사",
    "공용서류무효", "공용물건손상", "공인부정사용", "공인위조", "위계공무집행방해", "직권남용권리행사방해",
    "직무유기", "사문서위조", "사문서변조", "위조사문서행사", "업무방해", "증거인멸", "공무상비밀누설",
    "교사범", "방조범", "공동정범", "공범",
]
ALIAS = {
    "위계에 의한 공무집행방해": "위계공무집행방해",
    "직권남용": "직권남용권리행사방해",
}
PARTICIPATION = {"교사범", "방조범", "공동정범"}
CRIME_RE = re.compile(r"([가-힣]{2,})죄")
GENERIC = {"범", "이", "그", "행사", "본", "해당", "동", "같은", "범"}


def sha(text):
    return hashlib.sha256(text.replace("\r\n", "\n").strip().encode("utf-8")).hexdigest()


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def case_dir_of(path):
    m = re.search(r"^(.*/cases/[^/]+)/", os.path.abspath(path).replace("\\", "/"), re.IGNORECASE)
    return m.group(1) if m else None


def terms_in(text, extra):
    found = []
    t = text
    for a, b in ALIAS.items():
        t = t.replace(a, b)
    for k in KNOWN + extra:
        if k and k in t and k not in found:
            found.append(k)
    for m in CRIME_RE.finditer(t):
        w = m.group(1)
        if w in GENERIC or any(w in k or k in w for k in found):
            continue
        if w not in found:
            found.append(w)
    # 교사범·방조범·공동정범은 '공범' 한 항목으로 묶는다(요지는 보통 '공범'으로 줄여 쓴다)
    out = []
    for k in found:
        k = "공범" if k in PARTICIPATION else k
        if k not in out:
            out.append(k)
    return out


def parse_blocks(md):
    """요지 블록, 본문 절, 소결 블록을 뽑는다.
    반환: summary=[(라벨, 텍스트)], sections=[(번호, 제목, 텍스트)], conclusions={번호: 텍스트}"""
    lines = md.replace("\r\n", "\n").split("\n")
    summary, sections, conclusions = [], [], {}
    top, top_title, sub, sub_title = "", "", "", ""
    in_summary = False
    cur_block = None          # 요지 블록 [라벨, 텍스트]
    cur_sec = None            # 본문 절 [번호, 제목, 텍스트]
    in_concl = False

    def close_sec():
        nonlocal cur_sec
        if cur_sec:
            sections.append(tuple(cur_sec))
        cur_sec = None

    for ln in lines:
        s = ln.strip()
        if not s or s.startswith(">") or s.startswith("@") or s.startswith("<!--"):
            continue
        m1 = re.match(r"^#{1,2}\s+(\d+)\.\s*(.*)$", s)
        m2 = re.match(r"^#{2,3}\s+(\d+\)|[가-힣]\.)\s*(.*)$", s)
        # 번호 없는 제목(「## 범죄사실의 요지」 등). 2026-11-19 회귀 시험: 저장 훅(SUMMARY_HEAD)은 이 제목을 요지로
        # 인식하는데 추출은 번호 붙은 제목만 읽어, 요지 대조 표를 손으로 만들어야 했다.
        m0 = None if (m1 or m2) else re.match(r"^#{1,2}\s+(.+)$", s)
        if m0:
            close_sec()
            title = m0.group(1).strip()
            top, top_title, sub, sub_title = title[:12], title, "", ""
            in_summary = bool(SUMMARY_TITLE.search(title))
            cur_block, in_concl = None, False
            if not in_summary:
                cur_sec = [title[:12], title, ""]
            continue
        if m1:
            close_sec()
            top, top_title, sub, sub_title = m1.group(1), m1.group(2), "", ""
            in_summary = bool(SUMMARY_TITLE.search(top_title)) or (top == "1" and "결론" in top_title)
            cur_block, in_concl = None, False
            if not in_summary:
                cur_sec = [top + ".", top_title, ""]
            continue
        if m2:
            close_sec()
            sub, sub_title = m2.group(1).rstrip(").").strip(), m2.group(2)
            cur_sec = ["%s. %s)" % (top, sub), sub_title, ""]
            in_concl = False
            continue
        body = re.sub(r"[+*]{2}", "", s)
        if in_summary:
            if body.startswith("❍"):
                lab = re.match(r"^❍\s*\(([^)]*)\)", body)
                cur_block = [lab.group(1) if lab else body[1:20].strip(), body]
                summary.append(cur_block)
            elif cur_block is not None:
                cur_block[1] += "\n" + body
            else:  # ❍ 없이 문단으로 쓴 요지(서면 스킬 원고, 2026-11-19)
                cur_block = ["요지", body]
                summary.append(cur_block)
            continue
        if cur_sec is None:
            continue
        cur_sec[2] += "\n" + body
        # 절 맨 앞의 요지 표(| 행위 | 행위자 | 죄명 | 판단 |)도 그 절의 결론으로 본다(2026-10-02,
        # 사안 검토를 '요지 표 먼저, 설명 뒤'로 쓰면서 끝의 (소결)을 없앤 구성)
        if body.startswith("|"):
            if not re.match(r"^\|[\s\-:|]+$", body):
                conclusions[cur_sec[0]] = conclusions.get(cur_sec[0], "") + "\n" + body
            continue
        if body.startswith("❍"):
            in_concl = body.startswith("❍ (소결)") or body.startswith("❍(소결)")
        if in_concl:
            conclusions[cur_sec[0]] = conclusions.get(cur_sec[0], "") + "\n" + body
    close_sec()
    return [tuple(b) for b in summary], sections, conclusions


def cmd_extract(args):
    md = read_text(args.file)
    extra = [x.strip() for x in (args.terms or "").split(",") if x.strip()]
    summary, sections, conclusions = parse_blocks(md)
    if not summary:
        print("요지·개요 절(「# 요지」, 「# N. …요지/개요」 등)을 찾지 못했다. 제목을 확인하라.")
        return
    print("## 요지 블록별 검토 항목")
    sum_terms = {}
    for lab, txt in summary:
        sum_terms[lab] = terms_in(txt, extra)
        print("- (%s): %s" % (lab, ", ".join(sum_terms[lab]) or "없음"))
    print("\n## 본문 절별 검토 항목")
    sec_terms = {}
    for no, title, txt in sections:
        sec_terms[no] = (title, terms_in(txt, extra))
        print("- %s %s: %s" % (no, title, ", ".join(sec_terms[no][1]) or "없음"))
    print("\n## 소결별 검토 항목")
    for no, txt in conclusions.items():
        print("- %s 소결: %s" % (no, ", ".join(terms_in(txt, extra)) or "없음"))

    # 빠진 곳 후보: 소결이 있는 절(사안 검토)마다, 라벨이 절 제목에 들어 있는 요지 블록과
    # 어느 절에도 대응하지 않는 공통 블록(공통·범죄명 라벨)을 합쳐 비교한다.
    print("\n## 빠진 곳 후보 (기계 대조, 판단은 직접)")
    def mapped(title):
        hit = []
        for lab, _ in summary:
            toks = [t for t in re.split(r"[\s·]+", lab) if len(t) >= 2]
            if lab and (lab in title or (toks and all(t in title for t in toks))):
                hit.append(lab)
        return hit
    section_titles = [t for _, t, _ in sections]
    common = [lab for lab, _ in summary if not any(
        lab in t or all(x in t for x in re.split(r"[\s·]+", lab) if len(x) >= 2) for t in section_titles)]
    flagged = False
    all_sum = set(x for v in sum_terms.values() for x in v)
    for no, txt in conclusions.items():
        title, sterms = sec_terms[no]
        labs = mapped(title)
        pool = set(x for lab in labs + common for x in sum_terms.get(lab, []))
        for t in sterms:
            if t not in pool:
                flagged = True
                print("- %s %s의 '%s' → 대응 요지 블록(%s)에 없음" % (no, title, t, ", ".join(labs + common) or "없음"))
        cterms = terms_in(conclusions[no], extra)
        for t in sterms:
            # 소결이 '행사죄'처럼 뭉뚱그려 쓴 경우는 행사 항목을 다룬 것으로 본다
            if t not in cterms and not (t.endswith("행사") and "행사" in conclusions[no]):
                flagged = True
                print("- %s %s의 '%s' → 그 절 소결에 없음" % (no, title, t))
    body_all = set(x for _, (_, v) in sec_terms.items() for x in v)
    for t in sorted(all_sum - body_all):
        flagged = True
        print("- 요지의 '%s' → 본문 어느 절에도 없음" % t)
    if not flagged:
        print("- 없음")
    print("\n위 목록을 보고 workspace/%s 표(%s 본문 위치 | 본문 결론 | 요지 결론 | 소결 결론 | 근거(판례·법령) | 일치 | 조치 |)를 채운 뒤 "
          "`py %s record --file <원고>` 로 기록한다." % (CHECK_FILE, HEADER, SELF))


def table_check(path):
    """표 파일 하나를 본다. (통과 여부, 사유, 표 블록). 2026-11-19: 표 블록(기록 줄 제외)을 돌려주어,
    원고 해시를 기록할 때 표 해시를 함께 남기고 저장할 때 표가 바뀌지 않았는지 본다(gate_common.find_record)."""
    if not os.path.exists(path):
        return False, "workspace/%s 가 없다." % os.path.basename(path), ""
    text = read_text(path)
    m = re.search(r"(?m)^\s*(?:[-*]\s*)?" + NONE_MARK + r"\s*[:：]\s*\S.*$", text)
    if m:
        return True, "", m.group(0).strip()
    if NONE_MARK in text and HEADER not in text:
        return False, "'%s' 뒤에 사유가 없다(줄 맨 앞에 '%s: 사유')." % (NONE_MARK, NONE_MARK), ""
    if HEADER not in text:
        return False, "표 머리글 '%s' 이 없다." % HEADER, ""
    lines = text.splitlines()
    start = next(i for i, ln in enumerate(lines) if HEADER in ln)
    head = [c.strip() for c in lines[start].strip().strip("|").split("|")]
    block, rows = [lines[start]], []
    for ln in lines[start + 1:]:
        if not ln.strip().startswith("|"):
            break
        block.append(ln)
        if re.match(r"^\s*\|[\s\-:|]+\|\s*$", ln):
            continue
        rows.append([c.strip() for c in ln.strip().strip("|").split("|")])
    if not rows:
        return False, "표에 데이터 행이 없다.", ""
    if "일치" in head and "조치" in head:
        i_ok, i_act = head.index("일치"), head.index("조치")
        for r in rows:
            if len(r) > max(i_ok, i_act) and "불일치" in r[i_ok] and not r[i_act].strip(" -"):
                return False, "불일치 행에 조치가 비어 있다: %s" % r[0], ""
    return True, "", "\n".join(block)


def table_verdict(case_dir):
    """사건의 요지 대조 표 중 하나라도 통과하면 통과(원고를 특정할 수 없는 한글 생성 명령용)."""
    files = table_files(case_dir, BASE)
    if not files:
        return False, "workspace/%s 가 없다." % CHECK_FILE, ""
    reasons = []
    for p in files:
        ok, why, block = table_check(p)
        if ok:
            return True, "", block
        reasons.append("%s: %s" % (os.path.basename(p), why))
    return False, "; ".join(reasons), ""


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
    ok, msg = append_record(table, HASH_MARK, path, read_text(path), block)
    print(msg)
    sys.exit(0 if ok else 1)


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))
    sys.exit(0)


def block_reason(what, why):
    return ("[요지·본문 대조 게이트] " + what + " 저장 전에 요지(개요)·소결과 본문의 범죄명·결론을 대조한 기록이 있어야 한다. "
            + why + " ${CLAUDE_PLUGIN_ROOT}/rules/writing.md 「전체 점검」의 요지 대조 절차에 따라 `py " + SELF + " extract --file <원고>` 로 항목을 뽑고, "
            "workspace/" + CHECK_FILE + "(원고가 여럿이면 " + BASE + "_<원고 이름>.md) 표('" + HEADER + " 본문 위치 | 본문 결론 | 요지 결론 | 소결 결론 | 근거(판례·법령) | 일치 | 조치 |')를 "
            "채워 불일치를 고친 뒤 `py " + SELF + " record --file <원고>` 로 기록한다. 원고를 고쳤으면 다시 대조·기록한다.")


def check_text(case_dir, text, what):
    if not SUMMARY_HEAD.search(text):
        return
    ok, why = find_record(case_dir, BASE, HASH_MARK, text, table_check)
    if not ok:
        deny(block_reason(what, why))


def cmd_write(data=None):
    data = load_hook_input(data)
    ti = data.get("tool_input") or {}
    path = ti.get("file_path", "") or ""
    norm = os.path.abspath(path).replace("\\", "/")
    if not re.search(r"/cases/[^/]+/output/", norm, re.IGNORECASE) or not norm.lower().endswith(".md"):
        return
    case_dir = case_dir_of(path)
    if data.get("tool_name") == "Write":
        text = ti.get("content") or ""
    else:
        try:
            text = read_text(path)
        except Exception:
            text = ""
        edits = ti.get("edits") or [{"old_string": ti.get("old_string", ""), "new_string": ti.get("new_string", ""),
                                     "replace_all": ti.get("replace_all", False)}]
        for e in edits:
            old, new = e.get("old_string", ""), e.get("new_string", "")
            if old:
                text = text.replace(old, new) if e.get("replace_all") else text.replace(old, new, 1)
    check_text(case_dir, text, "output/ 원고(" + os.path.basename(path) + ")")


def cmd_bash(data=None):
    data = load_hook_input(data)
    cmd = (data.get("tool_input") or {}).get("command", "") or ""
    if not HWPX_GEN.search(cmd):  # 한글·워드 파일 생성 명령(네 게이트 공통 목록, 2026-10-22)
        return
    toks = re.findall(r'"([^"]+)"|\'([^\']+)\'|(\S+)', cmd)
    args = [a or b or c for a, b, c in toks]
    mds = [a for a in args if a.lower().endswith(".md") and os.path.isfile(a)]
    if mds:
        for md in mds:
            cd = case_dir_of(md)
            if cd and os.path.isdir(cd):
                check_text(cd, read_text(md), "한글 파일 생성 원고(" + os.path.basename(md) + ")")
        return
    # 원고 인자가 없으면 명령에 적힌 사건 output 경로로 사건을 찾는다(실제 있는 사건 폴더만)
    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    names = set(re.findall(r"cases[\\/]+([^\\/\"'\s]+)[\\/]+output[\\/]", cmd))
    for name in names:
        cd = os.path.join(root, "cases", name)
        if not os.path.isdir(cd):
            continue
        ok, why, _ = table_verdict(cd)
        if not ok:
            deny(block_reason("한글 파일(사건 " + name + ")", why))


def cmd_check(args):
    case_dir = case_dir_of(args.file)
    text = read_text(args.file)
    if not SUMMARY_HEAD.search(text):
        print("요지·개요 제목이 없는 원고라 대상이 아니다.")
        return
    if not case_dir:
        print("불통과: 사건 폴더 밖")
        sys.exit(1)
    ok, why = find_record(case_dir, BASE, HASH_MARK, text, table_check)
    print("통과" if ok else "불통과: " + why)
    sys.exit(0 if ok else 1)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--file", required=True)
    e.add_argument("--terms")
    r = sub.add_parser("record")
    r.add_argument("--file", required=True)
    sub.add_parser("write")
    sub.add_parser("bash")
    c = sub.add_parser("check")
    c.add_argument("--file", required=True)
    a = ap.parse_args()
    {"extract": lambda: cmd_extract(a), "record": lambda: cmd_record(a), "write": cmd_write,
     "bash": cmd_bash, "check": lambda: cmd_check(a)}[a.cmd]()


if __name__ == "__main__":
    main()
