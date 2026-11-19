# -*- coding: utf-8 -*-
"""
논리 점검 게이트 (2026-10-21 사용자 지시, ${CLAUDE_PLUGIN_ROOT}/rules/writing.md 「설계」·「전체 점검」의 논리 점검).

계기: 직무유기 검토의 시·도선관위 보고서 결론에 "직무를 수행하기는 하였으므로 부실한 수행에 그쳤다는
반론이 강함"이라고 써, 상대방 항변을 결론으로 올렸다. 직무를 넓게 잡아(인쇄매수 결정) 경고·지시가
요구한 구체적 행위의 불이행을 '부실한 수행'으로 바꿔 버렸고, 같은 사건 중앙 보고서의 승인된 논리와
반대로 적용했다. 사용자: "이딴 피드백으로 안될 것 같아. 뭔가 대책을 더 세워야지."
메모리·규칙은 읽고 따르기를 기대하는 장치라 판단이 흐트러지면 막지 못하므로, 저장·한글 생성 단계에서 막는다.

적용 대상: strategy.md에 `<!-- logic_gate: on -->` 이 있는 사건만.

동작
  check   (Claude가 실행) 원고를 점검해 지적 사항을 출력한다.
            py logic_gate.py check --file 원고.md
  record  (Claude가 실행) 지적 사항이 모두 workspace/04d_logic_check.md 표에 조치와 함께 있고,
          논증표에 사용자 확인·교차 검토 기록이 있으면 원고 해시를 04d 끝에 적는다.
            py logic_gate.py record --file 원고.md
  waive   (Claude가 실행) 사용자가 범위를 정해 지시한 작은 수정(글자 교체 등)에만 쓴다. 지시 원문을 --reason에.
            py logic_gate.py waive --file 원고.md --reason "사용자 지시 원문"
  write   (PreToolUse: Write|Edit|MultiEdit) cases/<사건>/output/ 에 쓰는 문서는 해시 기록이 있어야 한다.
  bash    (PreToolUse: Bash|PowerShell) 대상 사건에서 한글·워드 파일을 만드는 명령(hwp_from_html·
          md_to_lbox_html·gen_*hwpx*·insert_captures·repack·patch_hwpx_text·build_docx)은
          명령에 이름이 나오는 workspace/_원고/*.md의 현재 해시가 04d에 기록되어 있어야 한다
          (이름이 나오는 원고가 없으면 _원고/*.md 전부. 2026-11-19).

점검 항목
  A 결론부 항변 채택 문구  B 반박 없는 예상 항변  C '기록 없음' 뒤 의미를 지우는 문장
  D 검색 범위 없는 '없음'  E 2012도15257을 본문(법리 절 밖)에서 반박 없이 인용
04d 표: | 번호 | 항목 | 위치(문장 앞부분) | 조치 |  — 조치 칸이 비면 통과하지 못한다.
논증표: workspace/_작업자료/논증표_<원고 이름>.md 에 '사용자 확인: YYYY-MM-DD'와 '교차 검토: 반영 완료' 줄
(사용자가 교차 검토를 하지 말라고 했으면 '교차 검토: 생략(사용자 지시 YYYY-MM-DD, 「지시 원문」)', 2026-11-19).
"""
import argparse, datetime, hashlib, io, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_common import setup_io, HWPX_GEN, load_hook_input, self_path, case_dirs_in_command  # noqa: E402

setup_io()
CHECK = "04d_logic_check.md"
MARK = "<!-- logic_gate: on -->"
HASH = "<!-- 논리 점검 원고 해시:"
SELF = self_path("logic_gate.py")

A_PAT = re.compile(r"반론이 (강|설득력)|항변이 (강|설득력)|부실한 수행에 그|형식적(으로)? 수행|소홀한 수행|다툼의 여지가 큼|다툼이 큼|성립(이|하기) 어려|판단을 보류|성립 여부를 보류")
B_DEF = re.compile(r"다툴 수 (있|도)|항변(이|은|도)? (있|예상)|반론(이|은|도)? (있|예상)|주장할 수 있")
B_REB = re.compile(r"그러나|반박|보기 어려|받아들이기 어려|이유 없|해당하지 않|아니라|타당하지 않")
C_NONE = re.compile(r"(기록|기재|자료|흔적)(이|은|도)? 없음|찾지 못하였음|확인되지 않음")
C_UNDO = re.compile(r"^(다만|그러나)?[^.]{0,40}(단정할 수 (는 )?없|단정하기 어렵|알 수 없|확인할 수 없)")
D_SCOPE = re.compile(r"검색 범위|검토 자료 범위|자료 범위|찾은 자료")


def sha(t):
    return hashlib.sha256(re.sub(r"\s+", "", t).encode("utf-8")).hexdigest()


def case_dir_of(p):
    n = os.path.abspath(p).replace("\\", "/")
    m = re.search(r"^(.*?/cases/[^/]+)/", n + "/", re.IGNORECASE)
    return m.group(1) if m else None


def enabled(case_dir):
    try:
        return MARK in open(os.path.join(case_dir, "strategy.md"), encoding="utf-8").read()
    except Exception:
        return False


def sections(md):
    """(절 번호, 제목, 문단 목록)"""
    out, cur = [], ["0", "", []]
    for ln in md.split("\n"):
        m = re.match(r"^##\s+(\d+)\.\s*(.*)", ln)
        if m:
            out.append(cur); cur = [m.group(1), m.group(2), []]; continue
        if ln.strip() and not ln.startswith("|") and not ln.startswith("#"):
            cur[2].append(ln.strip())
    out.append(cur)
    return out


def sentences(p):
    return [s.strip() for s in re.split(r"(?<=[음함됨임])\.\s+|(?<=\))\.\s+", p) if s.strip()]


def findings(md):
    F = []
    secs = sections(md)
    concl_titles = re.compile(r"결론|검토 범위|요지")
    for no, title, paras in secs:
        in_concl = bool(concl_titles.search(title))
        in_law = bool(re.search(r"성립 요건|법리", title))
        for i, p in enumerate(paras):
            ss = sentences(p)
            if in_concl:
                for s in ss:
                    if A_PAT.search(s): F.append(("A 결론부 항변 채택", s[:60]))
            if B_DEF.search(p):
                nxt = paras[i + 1] if i + 1 < len(paras) else ""
                tail = p[B_DEF.search(p).end():]
                if not (B_REB.search(tail) or B_REB.search(nxt[:200])):
                    F.append(("B 반박 없는 항변", p[:60]))
            for j, s in enumerate(ss):
                if C_NONE.search(s) and j + 1 < len(ss) and C_UNDO.search(ss[j + 1]):
                    F.append(("C 기록 없음 무력화", ss[j + 1][:60]))
            if "2012도15257" in p and not in_law and not B_REB.search(p):
                F.append(("E 2012도15257 반박 없음", p[:60]))
    if C_NONE.search(md) and not D_SCOPE.search(md):
        F.append(("D 검색 범위 없는 '없음'", "문서 어디에도 검색 범위·검토 자료 범위가 없음"))
    return F


def table_rows(case_dir):
    p = os.path.join(case_dir, "workspace", CHECK)
    if not os.path.exists(p): return "", []
    t = open(p, encoding="utf-8").read()
    rows = []
    for ln in t.split("\n"):
        c = [x.strip() for x in ln.strip().strip("|").split("|")]
        if ln.startswith("|") and len(c) >= 4 and c[0] not in ("번호", "---", "") and not set(c[0]) <= set("-"):
            rows.append(c)
    return t, rows


def nonzero_argtable(case_dir, stem):
    p = os.path.join(case_dir, "workspace", "_작업자료", "논증표_%s.md" % stem)
    if not os.path.exists(p): return "논증표(%s)가 없다." % os.path.relpath(p, case_dir)
    t = open(p, encoding="utf-8").read()
    # 2026-11-19: 사용자 지시로 확인을 하지 않았으면 '${CLAUDE_PLUGIN_ROOT}/rules/writing.md' 4절의 한 가지 생략 형식도 인정한다(시험 G5-9).
    if not re.search(r"사용자 확인:\s*(?:\d{4}-\d{2}-\d{2}|생략\(사용자 지시\s*\d{4}-\d{2}-\d{2})", t):
        return ("논증표에 '사용자 확인: YYYY-MM-DD' 줄이 없다(사용자에게 논증표를 보여 주고 확인받은 날짜). 사용자가 확인을 하지 "
                "말라고 했으면 '사용자 확인: 생략(사용자 지시 YYYY-MM-DD, 「지시 원문」)'을 기재한다.")
    # 2026-11-19: 사용자가 교차 검토(사건 자료의 외부 전송)를 하지 말라고 하면 그 지시를 기재하고 통과한다.
    # 전에는 기재할 형식이 없어 원고까지만 쓰고 output 저장·한글 생성이 막혔다(회귀 시험, 시험 G5-6~G5-8).
    if not re.search(r"교차 검토:\s*(?:반영 완료|생략\(사용자 지시\s*\d{4}-\d{2}-\d{2})", t):
        return ("논증표에 '교차 검토: 반영 완료' 줄이 없다(${CLAUDE_PLUGIN_ROOT}/rules/angles.md H-3 교차 검토). 사용자가 교차 검토를 하지 말라고 "
                "했으면 '교차 검토: 생략(사용자 지시 YYYY-MM-DD, 「지시 원문」)'을 기재한다.")
    return ""


def verdict(case_dir, md_path, text):
    stem = os.path.splitext(os.path.basename(md_path))[0]
    why = nonzero_argtable(case_dir, stem)
    if why: return False, why
    F = findings(text)
    _, rows = table_rows(case_dir)
    for kind, loc in F:
        ok = any(r[1][:1] == kind[:1] and loc[:15] in r[2] and r[3] for r in rows)
        if not ok: return False, "지적 사항이 04d 표에 조치와 함께 없다: [%s] %s" % (kind, loc)
    return True, ""


def recorded(case_dir, text):
    t, _ = table_rows(case_dir)
    return sha(text) in t


def cmd_check(a):
    text = open(a.file, encoding="utf-8").read()
    F = findings(text)
    print("지적 %d건" % len(F))
    for i, (k, l) in enumerate(F, 1): print("%d | %s | %s" % (i, k, l))
    cd = case_dir_of(a.file)
    if cd:
        ok, why = verdict(cd, a.file, text)
        print("통과" if ok else "미통과: " + why)


def cmd_record(a):
    text = open(a.file, encoding="utf-8").read()
    cd = case_dir_of(a.file)
    ok, why = verdict(cd, a.file, text)
    if not ok:
        print("기록하지 않음: " + why); sys.exit(1)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(os.path.join(cd, "workspace", CHECK), "a", encoding="utf-8") as f:
        f.write("\n%s %s (%s, %s) -->\n" % (HASH, sha(text), os.path.basename(a.file), stamp))
    print("기록함: %s" % os.path.basename(a.file))


def cmd_waive(a):
    """사용자가 범위를 정해 지시한 작은 수정(글자 교체 등)만 예외로 기록한다. 지시 원문을 반드시 적는다."""
    if len(a.reason.strip()) < 8:
        print("예외 사유에 사용자 지시 원문을 적어야 한다."); sys.exit(1)
    text = open(a.file, encoding="utf-8").read()
    cd = case_dir_of(a.file)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(os.path.join(cd, "workspace", CHECK), "a", encoding="utf-8") as f:
        f.write("\n<!-- 예외(사용자 지시: %s) -->\n%s %s (%s, %s, 예외) -->\n" % (a.reason.replace("--", "—"), HASH, sha(text), os.path.basename(a.file), stamp))
    print("예외 기록함: %s" % os.path.basename(a.file))


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": "[논리 점검 게이트] " + reason +
                                             " 절차: 논증표 사용자 확인 → 교차 모델 검토 반영 → `py " + SELF +
                                             " check --file <원고>` → workspace/" + CHECK + " 표(| 번호 | 항목 | 위치 | 조치 |) 작성 → `py " +
                                             SELF + " record --file <원고>`. 규칙: ${CLAUDE_PLUGIN_ROOT}/rules/writing.md 「설계」·「전체 점검」의 논리 점검, 사건 strategy.md 3-2의2."}},
                     ensure_ascii=False))
    sys.exit(0)


def cmd_write(d=None):
    d = load_hook_input(d); ti = d.get("tool_input") or {}
    path = ti.get("file_path", "") or ""
    n = os.path.abspath(path).replace("\\", "/")
    if not re.search(r"/cases/[^/]+/output/", n, re.IGNORECASE): return
    cd = case_dir_of(path)
    if not cd or not enabled(cd): return
    text = ti.get("content") if d.get("tool_name") == "Write" else None
    if text is None:
        try: text = open(path, encoding="utf-8").read()
        except Exception: text = ""
        for e in (ti.get("edits") or [{"old_string": ti.get("old_string", ""), "new_string": ti.get("new_string", "")}]):
            if e.get("old_string"): text = text.replace(e["old_string"], e.get("new_string", ""), 1)
    if not recorded(cd, text): deny("output 문서(%s)의 이 내용으로 논리 점검을 기록한 적이 없다." % os.path.basename(path))


GEN = HWPX_GEN  # 한글·워드 파일 생성 명령(네 게이트 공통 목록, gate_common. 2026-10-22)


def cmd_bash(d=None):
    d = load_hook_input(d)
    cmd = (d.get("tool_input") or {}).get("command", "") or ""
    if not GEN.search(cmd): return
    for cd in case_dirs_in_command(cmd, d.get("cwd", "") or ""):
        if not enabled(cd): continue
        wd = os.path.join(cd, "workspace", "_원고")
        mds = [fn for fn in os.listdir(wd) if fn.endswith(".md")] if os.path.isdir(wd) else []
        if not mds:
            # 2026-11-19: 전에는 _원고 폴더가 없으면 검사 없이 통과했다(시험 G5-4). 원고를 특정할 수 없으면 막는다.
            deny("사건 %s에서 한글·워드 파일을 만들 원고를 특정할 수 없다. 원고를 workspace/_원고/에 두고 "
                 "논리 점검을 기록한 뒤 다시 실행한다(${CLAUDE_PLUGIN_ROOT}/rules/hwpx.md 원고 위치)." % os.path.basename(cd))
        # 2026-11-19: 명령에 이름이 나오는 원고만 본다. 한 사건에 보고서가 여럿이면 지금 변환하지 않는
        # 다른 원고의 해시까지 요구해 한글 생성이 막혔다(규칙 시험 2026-11-18). 이름이 나오는 원고가 없으면 전부 본다.
        named = [fn for fn in mds if os.path.splitext(fn)[0] in cmd]
        for fn in (named or mds):
            t = open(os.path.join(wd, fn), encoding="utf-8").read()
            if not recorded(cd, t): deny("한글·워드 파일 생성 전에 원고 %s의 현재 내용으로 논리 점검을 기록해야 한다." % fn)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="c")
    for c in ("check", "record"):
        p = sp.add_parser(c); p.add_argument("--file", required=True)
    w = sp.add_parser("waive"); w.add_argument("--file", required=True); w.add_argument("--reason", required=True)
    sp.add_parser("write"); sp.add_parser("bash")
    a = ap.parse_args()
    if a.c == "waive":
        cmd_waive(a); sys.exit(0)
    if a.c in ("write", "bash"):
        try:
            {"write": cmd_write, "bash": cmd_bash}[a.c]()
        except SystemExit:
            raise
        except Exception as ex:  # 훅 입력이 이상해도 작업을 멈추지 않는다(다른 게이트와 같은 방식)
            sys.stderr.write("logic_gate 오류(통과 처리): %r\n" % ex)
        sys.exit(0)
    {"check": lambda: cmd_check(a), "record": lambda: cmd_record(a)}[a.c]()
