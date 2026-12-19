# -*- coding: utf-8 -*-
"""저장 직전 검사 네 가지를 한 번에 실행한다(2026-12-16, ${CLAUDE_PLUGIN_ROOT}/rules/writing.md 게이트 11).

이유: 원고를 수정할 때마다 원본 대조(04b)·요지 대조(04c)·논리 점검(04d)·문체 재측정을 따로 기록해야 해서
하나를 빠뜨리기 쉬웠다. 훅은 저장·한글 생성 때의 기록만 보므로, 기록을 저장 직전 한 번으로 모은다.

    py recheck.py --file <원고.md> [--before <수정 전 원고>] [--domain civil|criminal|administrative]
                  [--doc-type brief|opinion|…] [--lint-ok "사유"]

동작
  1. 대상 검사를 고른다: 원본 대조와 단정 문장 확인(sources.json·notebook.json 사건, claim_check.py), 요지 대조(요지·개요 절이 있는 원고),
     논리 점검(strategy.md에 logic_gate: on인 사건), 문체 재측정(세션의 문체 유형이 법률문서이거나 --domain을 지정한 때,
     세션에 문체 답이 없으면 전에 측정한 원고일 때).
  2. 표와 지적 조치를 먼저 모두 확인한다. 통과하지 못한 것이 있으면 전부 알리고 멈춘다(기록 없음).
  3. 네 기록을 차례로 남기고, 훅이 저장할 때 보는 방식으로 다시 확인한다.
  4. 거부·오류·중단·실행 중 원고 변경이 있으면 이번에 남긴 기록을 모두 되돌린다.

이 도구는 표의 내용이 맞는지 판단하지 않는다. 원고를 수정했으면 달라진 문장에 맞춰 04b·04c·04d 표를 먼저 갱신한다.
--before를 주면 달라진 문장 가운데 04b 표에 없는 숫자를 알린다(막지는 않는다).
--domain·--doc-type을 생략하면 같은 원고의 마지막 측정 기록 값을 쓴다.
종료 코드: 0 통과, 1 통과하지 못함(기록 없음).
"""
import argparse
import contextlib
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import claim_check  # noqa: E402
import logic_gate  # noqa: E402
import source_gate  # noqa: E402
import style_gate  # noqa: E402
import summary_gate  # noqa: E402
from gate_common import find_record, hook_session_id, setup_io, table_file_for  # noqa: E402

setup_io()

# 조문·항목 번호와 사건번호(2012도15257, 2020고단12)는 원본 대조 대상이 아니므로 알림에서 제외한다.
# 날짜·금액·수량의 단위(년·월·일·원 등)는 사건부호로 보지 않는다.
SKIP = re.compile(r"제\s*\d+\s*(?:조|항|호|장|절)(?:의\s*\d+)?"
                  r"|(?<!\d)\d{2,4}(?:(?![년월일원명건회개쪽권번차억만천])[가-힣]){1,3}\d{1,7}(?!\d)"
                  r"|(?m:^\s*(?:\d+[.)]|[가-힣][.)])\s+)")
NUM = re.compile(r"\d[\d,.]*\d|\d(?=\s*[가-힣%])")


def call(fn, **kw):
    """검사 함수를 부른다. (성공 여부, 출력). 검사 함수는 실패하면 sys.exit(1·2)로 끝난다."""
    buf, ok = io.StringIO(), True
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            fn(argparse.Namespace(**kw))
        except SystemExit as e:
            ok = e.code in (None, 0)
        except Exception as e:  # 도구 오류도 기록하지 않음으로 처리한다
            ok = False
            buf.write("오류: %r" % e)
    return ok, buf.getvalue().strip()


def last_measure(case_dir, path):
    """같은 원고의 마지막 측정 기록에서 분야·문서 종류를 가져온다."""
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
    """수정 전 원고에 없던 줄에서 04b 표에 없는 숫자를 찾는다(기록 줄의 해시는 표로 보지 않는다)."""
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
    """사용자 지시로 남긴 논리 점검 예외(logic_gate waive)가 이 원고 내용에 있는가."""
    t, _ = logic_gate.table_rows(case_dir)
    return bool(re.search(re.escape(logic_gate.HASH) + r"\s*" + logic_gate.sha(text) + r"\s*\(.*,\s*예외\)", t))


class Undo:
    """이번 실행에서 남긴 기록을 되돌린다. 기록은 모두 파일 끝에 덧붙으므로, 실행 전 내용으로 시작하는 파일만 되돌리고
    그 사이 다른 작업이 앞부분을 고친 파일은 덮어쓰지 않고 알린다."""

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
    # 세션에 문체 답이 없으면(새 세션) 같은 원고의 이전 측정 기록으로 법률문서인지 판단한다
    use_sty = bool(a.domain) or (marker or {}).get("type") == "법률문서" or (marker is None and bool(d0))

    # 1단계: 기록하지 않고 모두 확인한다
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
    # 표나 논증표가 기록한 뒤 달라졌을 수 있으므로 이미 기록된 원고도 다시 확인한다. 사용자 지시 예외만 건너뛴다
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

    # 2단계: 기록하고 다시 확인한다. 끝까지 성공하지 못하면 되돌린다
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
