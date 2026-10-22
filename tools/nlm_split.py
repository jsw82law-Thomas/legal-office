# -*- coding: utf-8 -*-
"""
NotebookLM에 올릴 PDF를 150쪽 안팎으로 나누는 도구 (2026-10-22 사용자 지시).

계기: 스캔 PDF를 통째로 올리면 NotebookLM이 앞쪽 약 200쪽만 보관했다(수사기록 1~3·32권은
197~200쪽에서 끊김, 사용자가 다른 600쪽 넘는 자료로 시험해도 200여 쪽만 올라감). Google 도움말은
쪽 수 한도가 없다고 하지만 실제로는 끊기므로, 여유를 두어 150쪽 안팎으로 나눠 올린다.
${CLAUDE_PLUGIN_ROOT}/servers/notebooklm/문제정리_2026-10-22.md 문제 1.

동작
  - 조각 수를 ceil(전체 쪽 ÷ --size)로 정하고 조각 크기를 고르게 맞춘다(조각은 --size 쪽을 넘지 않는다).
    예: 647쪽, --size 150 → 5조각(130·130·129·129·129쪽).
  - 조각이 190MB를 넘으면 그 조각을 반으로 다시 나눈다(공식 업로드 한도 200MB).
  - 이름에 원래 쪽 범위를 넣는다. 원본 이름에 '(2~648쪽)' 같은 기록 쪽 범위가 있고 그 쪽수가 PDF 쪽수와
    같으면 기록 쪽 번호를, --start 를 주면 그 번호부터, 둘 다 아니면 PDF 쪽 번호를 쓴다.
    예: 1권(2~648쪽).pdf → 1권-1(2~131쪽).pdf, 1권-2(132~261쪽).pdf …
  - 원본은 고치지 않는다. 나눈 파일과 manifest.json 을 --out 폴더(scratchpad)에 만든다.
    manifest.json 은 MCP 도구 nlm_add_manifest 가 읽어 차례로 올리고, 올린 결과(source_id·쪽수 확인)를
    다시 적는다.

사용
  py nlm_split.py <PDF 또는 폴더> --out <scratchpad 하위 폴더> [--size 150] [--start 기록 시작쪽]
  폴더를 주면 그 안의 PDF를 이름순으로 모두 나눠 manifest.json 하나에 담는다(--start 는 쓸 수 없다).
"""

import argparse
import io
import json
import math
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8")

try:
    import pymupdf
except ImportError:  # 구버전 PyMuPDF
    import fitz as pymupdf

MAX_BYTES = 190 * 1024 * 1024
# '(2~648쪽)'·'(2~648)'·'(4914~5499, 표지없음)'처럼 괄호 첫머리의 쪽 범위. 뒤의 메모는 이름에서 함께 뺀다
RANGE = re.compile(r"\(\s*(\d+)\s*[~\-]\s*(\d+)\s*(?:쪽)?\s*(?:[,，][^)]*)?\)")


def numbering(path, pages, start):
    """(첫 쪽 번호, 번호 종류, 경고) — 번호 종류는 record(기록 쪽) 또는 pdf(PDF 쪽)."""
    if start is not None:
        return start, "record", None
    m = RANGE.search(os.path.basename(path))
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if b - a + 1 == pages:
            return a, "record", None
        return 1, "pdf", ("이름의 쪽 범위(%d~%d쪽, %d쪽)가 PDF 쪽수(%d쪽)와 달라 PDF 쪽 번호를 썼다. "
                          "기록 쪽 번호가 맞으면 --start 로 시작 쪽을 준다." % (a, b, b - a + 1, pages))
    return 1, "pdf", None


def base_name(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    return RANGE.sub("", stem).strip() or stem


def ranges(pages, size):
    n = max(1, math.ceil(pages / size))
    q, r = divmod(pages, n)
    out, s = [], 0
    for i in range(n):
        k = q + (1 if i < r else 0)
        out.append((s, s + k - 1))  # 0부터 센 PDF 쪽, 양끝 포함
        s += k
    return out


def write_part(src, a, b, path):
    doc = pymupdf.open()
    doc.insert_pdf(src, from_page=a, to_page=b)
    doc.save(path, garbage=3, deflate=True)
    doc.close()
    return os.path.getsize(path)


def split_one(path, out_dir, size, start):
    src = pymupdf.open(path)
    pages = src.page_count
    first, kind, warn = numbering(path, pages, start)
    base = base_name(path)
    parts = []
    todo = ranges(pages, size)
    while todo:
        a, b = todo.pop(0)
        la, lb = first + a, first + b
        name = "%s(%d~%d쪽).pdf" % (base, la, lb)  # 번호는 아래에서 다시 붙인다
        tmp = os.path.join(out_dir, "_tmp_" + name)
        nbytes = write_part(src, a, b, tmp)
        if nbytes > MAX_BYTES and b > a:
            os.remove(tmp)
            mid = (a + b) // 2
            todo[0:0] = [(a, mid), (mid + 1, b)]
            continue
        parts.append({"tmp": tmp, "pdf_from": a + 1, "pdf_to": b + 1, "label_from": la, "label_to": lb,
                      "pages": b - a + 1, "bytes": nbytes})
    src.close()
    one = len(parts) == 1
    for i, p in enumerate(parts, 1):
        name = ("%s(%d~%d쪽).pdf" if one else "%s-%d(%d~%d쪽).pdf") % (
            (base, p["label_from"], p["label_to"]) if one else (base, i, p["label_from"], p["label_to"]))
        final = os.path.join(out_dir, name)
        if os.path.exists(final):
            os.remove(final)
        os.replace(p.pop("tmp"), final)
        p.update({"file": name, "path": final.replace("\\", "/")})
        if p["bytes"] > MAX_BYTES:
            p["warning"] = "한 쪽만으로 190MB를 넘는다. 올리기 전에 해상도를 낮춰야 한다."
    return {"source": os.path.abspath(path).replace("\\", "/"), "pages": pages, "numbering": kind,
            "warning": warn, "parts": parts}


def main():
    ap = argparse.ArgumentParser(description="NotebookLM용 PDF 나누기")
    ap.add_argument("input", help="PDF 파일 또는 PDF가 든 폴더")
    ap.add_argument("--out", required=True, help="나눈 파일을 둘 폴더(scratchpad 하위)")
    ap.add_argument("--size", type=int, default=150, help="조각 최대 쪽수(기본 150)")
    ap.add_argument("--start", type=int, help="기록 시작 쪽 번호(파일 하나일 때만)")
    a = ap.parse_args()

    if os.path.isdir(a.input):
        if a.start is not None:
            sys.exit("--start 는 파일 하나를 나눌 때만 쓴다.")
        files = sorted(os.path.join(a.input, f) for f in os.listdir(a.input) if f.lower().endswith(".pdf"))
    else:
        files = [a.input]
    if not files:
        sys.exit("PDF가 없다: " + a.input)
    if os.path.abspath(a.out) in {os.path.abspath(os.path.dirname(f)) for f in files}:
        sys.exit("--out 은 원본과 다른 폴더여야 한다(원본을 고치지 않기 위해).")
    os.makedirs(a.out, exist_ok=True)

    docs = [split_one(f, a.out, a.size, a.start) for f in files]
    manifest = {"size": a.size, "documents": docs,
                "chunks": [dict(p, document=d["source"]) for d in docs for p in d["parts"]]}
    mpath = os.path.join(a.out, "manifest.json")
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    for d in docs:
        print("%s  %d쪽 → %d조각 (%s 쪽 번호)" % (os.path.basename(d["source"]), d["pages"], len(d["parts"]),
                                             "기록" if d["numbering"] == "record" else "PDF"))
        if d["warning"]:
            print("  경고: " + d["warning"])
        for p in d["parts"]:
            print("  %s  %d쪽  %.1fMB%s" % (p["file"], p["pages"], p["bytes"] / 1048576,
                                          "  경고: " + p["warning"] if p.get("warning") else ""))
    print("조각 합계 %d개, 목록: %s" % (len(manifest["chunks"]), mpath.replace("\\", "/")))


if __name__ == "__main__":
    main()
