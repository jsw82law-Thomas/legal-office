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
except ImportError:
    import fitz as pymupdf

MAX_BYTES = 190 * 1024 * 1024
RANGE = re.compile(r"\(\s*(\d+)\s*[~\-]\s*(\d+)\s*(?:쪽)?\s*(?:[,，][^)]*)?\)")


def numbering(path, pages, start):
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
        out.append((s, s + k - 1))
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
        name = "%s(%d~%d쪽).pdf" % (base, la, lb)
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
