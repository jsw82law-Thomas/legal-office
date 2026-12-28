import argparse
import contextlib
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import claim_check
import logic_gate
import source_gate
import style_gate
import summary_gate
from gate_common import find_record, hook_session_id, setup_io, table_file_for

setup_io()

SKIP = re.compile(r"제\s*\d+\s*(?:조|항|호|장|절)(?:의\s*\d+)?"
                  r"|(?<!\d)\d{2,4}(?:(?![년월일원명건회개쪽권번차억만천])[가-힣]){1,3}\d{1,7}(?!\d)"
                  r"|(?m:^\s*(?:\d+[.)]|[가-힣][.)])\s+)")
NUM = re.compile(r"\d[\d,.]*\d|\d(?=\s*[가-힣%])")


def call(fn, **kw):
    buf, ok = io.StringIO(), True
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            fn(argparse.Namespace(**kw))
        except SystemExit as e:
            ok = e.code in (None, 0)
        except Exception as e:
            ok = False
            buf.write("오류: %r" % e)
    return ok, buf.getvalue().strip()


def last_measure(case_dir, path):
    p, found = os.path.join(case_dir, "workspace", style_gate.LOG_NAME), {}
    if os.path.exists(p):
        for ln in open(p, encoding="utf-8"):
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if isinstance(r, dict) and os.path.basename(r.get("file") or "") == os.path.basename(path) and r.get("domain"):
                found = r
    return found.get("domain"), found.get("doc_type")


def new_numbers(before, text, table):
    have = set(NUM.findall("\n".join(x for x in table.splitlines() if x.lstrip().startswith("|"))))
    old, out = set(x.strip() for x in before.splitlines()), []
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s in old or s.startswith("#"):
            continue
        miss = [n for n in NUM.findall(SKIP.sub(" ", s)) if n not in have]
        if miss:
            out.append((", ".join(dict.fromkeys(miss)), s[:60]))
    return out


def waived(case_dir, text):
    t, _ = logic_gate.table_rows(case_dir)
    return bool(re.search(re.escape(logic_gate.HASH) + r"\s*" + logic_gate.sha(text) + r"\s*\(.*,\s*예외\)", t))


class Undo:

    def __init__(self, files):
        self.keep = {f: (open(f, "rb").read() if os.path.exists(f) else None) for f in files}

    def run(self):
        for f, b in self.keep.items():
            try:
                cur = open(f, "rb").read() if os.path.exists(f) else None
                if cur == b:
                    continue
                if b is None:
                    os.remove(f)
                elif cur is None or cur.startswith(b):
                    open(f, "wb").write(b)
                else:
                    print("[확인 필요] 실행 중 다른 작업이 %s 를 수정해 되돌리지 않았다. 기록 줄을 직접 확인한다." % f)
            except OSError as e:
                print("[확인 필요] %s 를 되돌리지 못했다: %s" % (f, e))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--before")
    ap.add_argument("--domain", choices=["civil", "criminal", "administrative"])
    ap.add_argument("--doc-type", dest="doc_type")
    ap.add_argument("--lint-ok", dest="lint_ok")
    a = ap.parse_args()
    path = os.path.abspath(a.file)
    case_dir = source_gate.case_dir_of(path)
    if not case_dir:
        print("원고가 cases/<사건>/ 아래에 있지 않다.")
        return 1
    text = open(path, encoding="utf-8").read()
    ws = os.path.join(case_dir, "workspace")
    src_tbl = table_file_for(case_dir, source_gate.BASE, path)
    sum_tbl = table_file_for(case_dir, summary_gate.BASE, path)

    use_src = source_gate.target(case_dir)
    use_sum = bool(summary_gate.SUMMARY_HEAD.search(text))
    use_log = logic_gate.enabled(case_dir)
    d0, t0 = last_measure(case_dir, path)
    marker = style_gate.read_marker(hook_session_id())
    use_sty = bool(a.domain) or (marker or {}).get("type") == "법률문서" or (marker is None and bool(d0))

    fail = []
    if use_src:
        ok, why, _ = source_gate.table_check(src_tbl)
        if not ok:
            fail.append(("원본 대조", why))
        ok, why, n_claim = claim_check.verdict(path, text)
        if not ok:
            fail.append(("단정 문장 확인", why))
    if use_sum:
        ok, why, _ = summary_gate.table_check(sum_tbl)
        if not ok:
            fail.append(("요지 대조", why))
    if use_log and not waived(case_dir, text):
        ok, why = logic_gate.verdict(case_dir, path, text)
        if not ok:
            fail.append(("논리 점검", why))
    domain, doc_type = a.domain, a.doc_type
    if use_sty:
        domain, doc_type = domain or d0, doc_type or t0
        if not a.before:
            fail.append(("문체 재측정", "--before <퇴고 전 원고>가 필요하다."))
        elif not os.path.isfile(a.before):
            fail.append(("문체 재측정", "--before 파일이 없다: " + a.before))
        if not domain or not doc_type:
            fail.append(("문체 재측정", "이전 측정 기록이 없으므로 --domain과 --doc-type이 필요하다."))
    if a.before and os.path.isfile(a.before) and use_src and os.path.exists(src_tbl):
        miss = new_numbers(open(a.before, encoding="utf-8").read(), text, open(src_tbl, encoding="utf-8").read())
        if miss:
            print("[알림] 달라진 문장에 있으나 원본 대조 표(04b)에 없는 숫자 %d곳. 대조 대상이면 표에 행을 추가한다:" % len(miss))
            for n, s in miss[:20]:
                print("  - %s: %s…" % (n, s))
    if fail:
        print("통과하지 못한 검사 %d건(아무것도 기록하지 않음):" % len(fail))
        for k, w in fail:
            print("  - %s: %s" % (k, w))
        return 1

    steps, files = [], []
    if use_sty:
        files.append(os.path.join(ws, style_gate.LOG_NAME))
        steps.append(("문체 재측정", style_gate.cmd_measure,
                      dict(file=path, domain=domain, doc_type=doc_type, before=a.before, lint_ok=a.lint_ok),
                      lambda: style_gate.measured_ok(case_dir, text)))
    if use_src:
        files.append(src_tbl)
        steps.append(("원본 대조", source_gate.cmd_record, dict(file=path),
                      lambda: source_gate.verdict(case_dir, text)[0]))
    if use_sum:
        files.append(sum_tbl)
        steps.append(("요지 대조", summary_gate.cmd_record, dict(file=path),
                      lambda: find_record(case_dir, summary_gate.BASE, summary_gate.HASH_MARK, text,
                                          summary_gate.table_check)[0]))
    if use_log:
        files.append(os.path.join(ws, logic_gate.CHECK))
        steps.append(("논리 점검", None if logic_gate.recorded(case_dir, text) else logic_gate.cmd_record,
                      dict(file=path), lambda: logic_gate.recorded(case_dir, text)))
    undo, done, notes = Undo(files), False, []
    try:
        for name, fn, kw, _ in steps:
            ok, out = call(fn, **kw) if fn else (True, "")
            if not ok:
                print("%s에서 멈춤:\n%s" % (name, out))
                return 1
            if name == "문체 재측정":
                notes.append(out)
        bad = [name for name, _, _, chk in steps if not chk()]
        if bad:
            print("기록한 뒤 다시 확인했을 때 통과하지 못한 검사: " + ", ".join(bad))
            return 1
        if open(path, encoding="utf-8").read() != text:
            print("실행하는 동안 원고가 수정되었다. 다시 실행한다.")
            return 1
        done = True
    except Exception as e:
        print("확인하는 중 오류: %r" % e)
        return 1
    finally:
        if not done:
            undo.run()
            print("이번 실행의 기록은 모두 취소했다.")
    for n in notes:
        print(n)
    on = {s[0] for s in steps}
    print("| 검사 | 결과 |\n|---|---|")
    print("| 단정 문장 확인 | %s |" % ("통과(%d문장)" % n_claim if use_src else "해당 없음"))
    for n in ("원본 대조", "요지 대조", "논리 점검", "문체 재측정"):
        print("| %s | %s |" % (n, "통과" if n in on else "해당 없음"))
    if not use_sty and marker is None:
        print("이 세션에 문체 유형 답이 없어 문체 재측정을 하지 않았다. 법률문서이면 --domain·--doc-type·--before를 붙여 다시 실행한다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
