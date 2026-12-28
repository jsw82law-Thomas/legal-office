import argparse
import datetime
import hashlib
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_common import (setup_io, HWPX_GEN, load_hook_input, self_path, table_file_for,
                         append_record, find_record, table_files)

setup_io()

BASE = "04c_summary_match"
CHECK_FILE = BASE + ".md"
HEADER = "| 요지 항목 |"
NONE_MARK = "대조 항목 없음"
HASH_MARK = "<!-- 검증 원고 해시:"
SUMMARY_HEAD = re.compile(r"(?m)^#{1,2}\s*(?:(?:\d+\.\s*)?[^\n]*(요지|개요|결론 요약|검토 결과)|1\.\s*[^\n]*결론)")
SUMMARY_TITLE = re.compile(r"요지|개요|결론 요약|검토 결과")

SELF = self_path("summary_gate.py")

KNOWN = [
    "강제집행면탈", "공문서변조", "공문서위조", "명예훼손", "배임수재", "배임증재", "범인도피",
    "변조공문서행사", "사문서변조", "사문서위조", "업무방해", "업무상배임", "업무상횡령", "위조공문서행사",
    "위조사문서행사", "위증교사", "자격모용사문서작성", "재물손괴", "주거침입", "증거인멸", "컴퓨터등사용사기",
    "교사범", "방조범", "공동정범", "공범",
]
ALIAS = {"업무상 횡령": "업무상횡령", "업무상 배임": "업무상배임", "컴퓨터 등 사용사기": "컴퓨터등사용사기"}
LEAD = re.compile(r"^(?:❍|[○●■□](?=[\s(]))")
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
    out = []
    for k in found:
        k = "공범" if k in PARTICIPATION else k
        if k not in out:
            out.append(k)
    return out


def parse_blocks(md):
    lines = md.replace("\r\n", "\n").split("\n")
    summary, sections, conclusions = [], [], {}
    top, top_title, sub, sub_title = "", "", "", ""
    in_summary = False
    cur_block = None
    cur_sec = None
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
            if LEAD.match(body):
                lab = re.match(r"^.\s*\(([^)]*)\)", body)
                cur_block = [lab.group(1) if lab else body[1:20].strip(), body]
                summary.append(cur_block)
            elif cur_block is not None:
                cur_block[1] += "\n" + body
            else:
                cur_block = ["요지", body]
                summary.append(cur_block)
            continue
        if cur_sec is None:
            continue
        cur_sec[2] += "\n" + body
        if body.startswith("|"):
            if not re.match(r"^\|[\s\-:|]+$", body):
                conclusions[cur_sec[0]] = conclusions.get(cur_sec[0], "") + "\n" + body
            continue
        if LEAD.match(body):
            in_concl = bool(re.match(r"^. ?\(소결\)", body))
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
            "채워 불일치를 고친 뒤 `py " + self_path("recheck.py") + " --file <원고>` 로 네 검사를 함께 기록한다"
            "(${CLAUDE_PLUGIN_ROOT}/rules/writing.md 게이트 11 3번). 원고를 고쳤으면 다시 대조·기록한다.")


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
    if not HWPX_GEN.search(cmd):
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
