import argparse
import datetime
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8")

try:
    import pymupdf
except ImportError:
    import fitz as pymupdf

TOOLS = Path(__file__).resolve().parent
OCR_DIR = TOOLS / "ocr"
PY = sys.executable
SCAN_CHARS = 30
RANGE = re.compile(r"\(\s*(\d+)\s*[~\-]\s*(\d+)\s*(?:쪽)?\s*(?:[,，][^)]*)?\)")
KIND_BY_EXT = {".pdf": "PDF", ".docx": "DOCX", ".hwp": "HWP", ".hwpx": "HWPX",
               ".jpg": "이미지", ".jpeg": "이미지", ".png": "이미지", ".txt": "텍스트", ".md": "텍스트",
               ".eml": "메일", ".xlsx": "엑셀", ".xls": "엑셀", ".csv": "CSV"}


def parse_pages(spec: str | None) -> list[int] | None:
    if not spec:
        return None
    out = []
    for part in spec.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out += list(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return sorted(set(out))


def kordoc_version() -> str:
    try:
        cfg = json.loads((TOOLS.parent.parent / ".mcp.json").read_text(encoding="utf-8"))
        for a in cfg["mcpServers"]["kordoc"]["args"]:
            if str(a).startswith("kordoc@"):
                return str(a)
    except Exception:
        pass
    return "kordoc"


def kordoc_to_text(src: Path, dst: Path) -> None:
    npx = shutil.which("npx")
    if not npx:
        raise RuntimeError("npx(Node.js)가 없어 kordoc을 부를 수 없다. 한글 파일은 PDF로 바꿔 등록해도 된다")
    r = subprocess.run([npx, "-y", kordoc_version(), str(src), "-o", str(dst)], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=600)
    if r.returncode != 0 or not dst.exists():
        raise RuntimeError("kordoc 변환 실패: " + (r.stderr or r.stdout)[-300:])



def load(case: Path) -> dict:
    p = case / "sources.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"version": 1, "sources": []}


def save(case: Path, data: dict) -> None:
    tmp = case / ("sources.json.%d.tmp" % os.getpid())
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    for _ in range(50):
        try:
            os.replace(tmp, case / "sources.json")
            return
        except PermissionError:
            time.sleep(0.2)
    os.replace(tmp, case / "sources.json")


def save_entry(case: Path, s: dict) -> None:
    lock = case / "sources.json.lock"
    for _ in range(300):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            time.sleep(0.1)
    else:
        fd = None
    try:
        data = load(case)
        data["sources"] = [s if x["id"] == s["id"] else x for x in data["sources"]]
        save(case, data)
    finally:
        if fd is not None:
            os.close(fd)
        try:
            os.remove(lock)
        except FileNotFoundError:
            pass


def natural_key(p: Path):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p.name)]


def next_id(data: dict) -> str:
    nums = [int(m.group(1)) for s in data["sources"] if (m := re.fullmatch(r"S(\d+)", s.get("id", "")))]
    return "S%03d" % (max(nums, default=0) + 1)


def duplicate_ids(data: dict) -> list[str]:
    seen, dup = set(), []
    for s in data["sources"]:
        if s["id"] in seen and s["id"] not in dup:
            dup.append(s["id"])
        seen.add(s["id"])
    return dup


def rel_path(case: Path, f: Path) -> str:
    try:
        return f.resolve().relative_to(case.resolve()).as_posix()
    except ValueError:
        return f.resolve().as_posix()


def excluded_paths(data: dict) -> set[str]:
    return {e["path"] for e in data.get("excluded", [])}


def exclude(case: Path, data: dict, f: Path, reason: str | None) -> None:
    rel = rel_path(case, f)
    removed = [s["id"] for s in data["sources"] if s["path"] == rel]
    data["sources"] = [s for s in data["sources"] if s["path"] != rel]
    if rel not in excluded_paths(data):
        data.setdefault("excluded", []).append(
            {"path": rel, "reason": reason or "", "date": datetime.date.today().isoformat()})
    save(case, data)
    print("등록 제외: %s%s" % (rel, " (자료 목록에서 삭제: %s, 텍스트 폴더는 남김)" % ", ".join(removed) if removed else ""))


def record_start(path: Path, pages: int | None, start: int | None):
    if start is not None:
        return start
    m = RANGE.search(path.name)
    if m and pages and int(m.group(2)) - int(m.group(1)) + 1 == pages:
        return int(m.group(1))
    return None


def register(case: Path, data: dict, files: list[Path], group: str, start: int | None,
             pages_spec: str | None = None) -> list[str]:
    known = {(s["path"], s.get("page_select_text") or "") for s in data["sources"]}
    skip = excluded_paths(data)
    added = []
    for f in files:
        kind = KIND_BY_EXT.get(f.suffix.lower())
        if not kind:
            continue
        rel = rel_path(case, f)
        if rel in skip:
            print("등록 제외 목록에 있어 건너뜀: " + rel)
            continue
        if (rel, pages_spec or "") in known:
            continue
        pages = None
        if kind == "PDF":
            with pymupdf.open(str(f)) as d:
                pages = d.page_count
        sel = parse_pages(pages_spec)
        if sel and (kind != "PDF" or sel[-1] > (pages or 0) or sel[0] < 1):
            sys.exit("--pages 는 PDF의 1~%s쪽 안에서만 지정한다: %s" % (pages or "?", pages_spec))
        sid = next_id(data)
        e = {"id": sid, "title": f.stem + (" (PDF %s쪽)" % pages_spec if sel else ""), "path": rel,
             "group": group, "type": kind, "pages": pages,
             "record_start": record_start(f, pages, start), "text": "_text/" + sid, "status": "대기",
             "added": datetime.date.today().isoformat()}
        if sel:
            e["page_select"], e["page_select_text"] = sel, pages_spec
        data["sources"].append(e)
        known.add((rel, pages_spec or ""))
        added.append(sid)
    return added


def src_path(case: Path, s: dict) -> Path:
    p = Path(s["path"])
    return p if p.is_absolute() else case / p



class OcrNeeded(Exception):
    pass


def final_md(src: Path) -> Path:
    return src.with_name(src.name + "_final.md")


def is_ocr_output(f: Path) -> bool:
    if any(part.endswith("_output") for part in f.parent.parts):
        return True
    return f.name.endswith("_final.md") and f.with_name(f.name[:-len("_final.md")]).exists()


FINAL_HEAD = re.compile(r"^## (\d+) 페이지[ \t]*$", re.MULTILINE)
FINAL_SEP = "\n\n---\n\n"
IMG_MARK = "[이미지 생략]"


def read_final(path: Path) -> dict[int, str]:
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    heads = list(FINAL_HEAD.finditer(text))
    pages = {}
    for i, m in enumerate(heads):
        body = text[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        if body.endswith(FINAL_SEP):
            body = body[:-len(FINAL_SEP)]
        pages[int(m.group(1))] = body.strip()
    return pages


def md_to_text(md: str) -> str:
    def table(m):
        rows = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(0), re.S | re.I):
            cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)
            rows.append(" | ".join(html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in cells))
        return "\n".join(rows)
    md = re.sub(r"<table.*?</table>", table, md, flags=re.S | re.I)
    md = html.unescape(re.sub(r"<[^>]+>", "", md))
    return re.sub(r"\n{3,}", "\n\n", md).strip()


def classify(md: str) -> str:
    chars = len(re.sub(r"\s", "", md.replace(IMG_MARK, "")))
    if chars < 10 and IMG_MARK not in md:
        return "읽기 실패"
    if re.search(r"<table", md, re.I):
        return "표"
    if IMG_MARK in md:
        return "사진"
    return ""


def ocr_pages(src: Path, pages: list[int], out: Path) -> dict:
    fm = final_md(src)
    if not fm.exists():
        raise OcrNeeded("OCR 결과가 없다: %s — evidence-ocr로 원본을 OCR한 뒤 다시 실행" % fm.name)
    found = read_final(fm)
    results, unreadable = [], []
    for p in pages:
        md = found.get(p)
        if md is None:
            unreadable.append(p)
            results.append({"pdf_page": p, "class": "읽기 실패", "tag": ""})
            continue
        (out / ("p%04d.txt" % p)).write_text(md_to_text(md), encoding="utf-8")
        k = classify(md)
        if k == "읽기 실패":
            unreadable.append(p)
        results.append({"pdf_page": p, "class": k, "tag": ""})
    return {"tables": results, "unreadable": unreadable, "ocr_file": fm.resolve().as_posix()}


def write_all(out: Path, s: dict) -> None:
    rs = s.get("record_start")
    parts = []
    for f in sorted(out.glob("p*.txt")):
        n = int(f.stem[1:])
        head = "=== %s PDF %d쪽%s ===" % (s["title"], n, " (기록 약 %d쪽)" % (n + rs - 1) if rs else "")
        parts.append(head + "\n" + f.read_text(encoding="utf-8"))
    (out / "all.txt").write_text("\n\n".join(parts), encoding="utf-8")


def process_pdf(case: Path, s: dict) -> None:
    pdf, out = src_path(case, s), case / s["text"]
    out.mkdir(parents=True, exist_ok=True)
    scan = []
    sel = set(s.get("page_select") or [])
    with pymupdf.open(str(pdf)) as d:
        for i, page in enumerate(d, 1):
            if sel and i not in sel:
                continue
            t = page.get_text().strip()
            if len(t) >= SCAN_CHARS:
                (out / ("p%04d.txt" % i)).write_text(t, encoding="utf-8")
            else:
                scan.append(i)
    total = len(sel) if sel else (s["pages"] or 1)
    s["ocr_pages"] = len(scan)
    s["type"] = "스캔PDF" if len(scan) > 0.5 * total else "텍스트PDF"
    if scan and s["type"] == "텍스트PDF" and not final_md(pdf).exists():
        for p in scan:
            (out / ("p%04d.txt" % p)).write_text(
                "[글자 없는 쪽: 표지·간지·빈 쪽이거나 그림만 있는 쪽. 내용은 빈쪽_확인용.pdf 또는 --page 로 원본 쪽 그림을 확인]",
                encoding="utf-8")
        with pymupdf.open(str(pdf)) as d, pymupdf.open() as rv:
            for p in scan:
                rv.insert_pdf(d, from_page=p - 1, to_page=p - 1)
            rv.save(str(out / "빈쪽_확인용.pdf"))
        s["blank_pages"] = scan
        s["blank_review_pdf"] = (Path(s["text"]) / "빈쪽_확인용.pdf").as_posix()
        print("  글자 층이 없는 %d쪽(%s%s)은 OCR 없이 '글자 없는 쪽'으로 표시했다. 내용이 있는지 빈쪽_확인용.pdf로 확인할 것"
              % (len(scan), ",".join(map(str, scan[:8])), "…" if len(scan) > 8 else ""), flush=True)
        scan = []
    if scan:
        print("  글자 층이 없는 %d쪽은 evidence-ocr 결과에서 가져온다" % len(scan), flush=True)
        res = ocr_pages(pdf, scan, out)
        tables = res["tables"]
        (out / "tables.json").write_text(json.dumps(tables, ensure_ascii=False, indent=1), encoding="utf-8")
        s["ocr_file"] = res["ocr_file"]
        s["unreadable_pages"] = res["unreadable"]
        if any(t["class"] in ("표", "사진", "읽기 실패") for t in tables):
            review = out / "표사진_확인용.pdf"
            subprocess.run([PY, str(OCR_DIR / "build_review_pdf.py"), str(pdf), str(out / "tables.json"),
                            str(review), s["title"], str(s.get("record_start") or 1)],
                           check=True, stdout=subprocess.DEVNULL)
            s["review_pdf"] = (Path(s["text"]) / review.name).as_posix()
            s["table_pages"] = sum(t["class"] == "표" for t in tables)
            s["photo_pages"] = sum(t["class"] == "사진" for t in tables)
    write_all(out, s)


def process_image(case: Path, s: dict) -> None:
    img, out = src_path(case, s), case / s["text"]
    out.mkdir(parents=True, exist_ok=True)
    res = ocr_pages(img, [1], out)
    s["ocr_file"], s["unreadable_pages"] = res["ocr_file"], res["unreadable"]
    write_all(out, s)


def process_docx(case: Path, s: dict) -> None:
    from docx import Document
    doc = Document(str(src_path(case, s)))
    texts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            line = " | ".join(c.text.strip() for c in row.cells)
            if line.strip():
                texts.append(line)
    out = case / s["text"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "all.txt").write_text("\n\n".join(texts), encoding="utf-8")


def process_hwp(case: Path, s: dict) -> None:
    out = case / s["text"]
    out.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(["pyhwp2md", str(src_path(case, s)), "-o", str(out / "all.txt")],
                       capture_output=True, text=True, check=True)
    except FileNotFoundError:
        kordoc_to_text(src_path(case, s), out / "all.txt")


def process_xlsx(case: Path, s: dict) -> None:
    src, out = src_path(case, s), case / s["text"]
    out.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".xls":
        kordoc_to_text(src, out / "all.txt")
        return
    from openpyxl import load_workbook
    try:
        wb = load_workbook(str(src), read_only=True, data_only=True)
    except Exception as e:
        raise RuntimeError("엑셀을 열 수 없다(암호·DRM 파일일 수 있음): %s" % e)
    parts = []
    for ws in wb.worksheets:
        rows = []
        for r in ws.iter_rows(values_only=True):
            cells = ["" if v is None else str(v).strip() for v in r]
            while cells and not cells[-1]:
                cells.pop()
            if any(cells):
                rows.append(" | ".join(cells))
        parts.append("## 시트: %s (%d행)\n%s" % (ws.title, len(rows), "\n".join(rows)))
    wb.close()
    (out / "all.txt").write_text("\n\n".join(parts), encoding="utf-8")


def process_csv(case: Path, s: dict) -> None:
    import csv
    src, out = src_path(case, s), case / s["text"]
    out.mkdir(parents=True, exist_ok=True)
    raw = src.read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "replace")
    rows = [" | ".join(c.strip() for c in r) for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    (out / "all.txt").write_text("\n".join(rows), encoding="utf-8")


def process_eml(case: Path, s: dict) -> None:
    import tempfile
    from email import policy
    from email.parser import BytesParser
    src, out = src_path(case, s), case / s["text"]
    out.mkdir(parents=True, exist_ok=True)
    msg = BytesParser(policy=policy.default).parse(open(src, "rb"))
    head = ["%s: %s" % (k, msg.get(k, "")) for k in ("From", "To", "Cc", "Date", "Subject") if msg.get(k)]
    body = msg.get_body(preferencelist=("plain", "html"))
    btxt = ""
    if body is not None:
        btxt = body.get_content()
        if body.get_content_subtype() == "html":
            btxt = html.unescape(re.sub(r"<br\s*/?>|</p>|</div>|</tr>", "\n", btxt, flags=re.I))
            btxt = re.sub(r"<[^>]+>", "", btxt)
        btxt = re.sub(r"\n{3,}", "\n\n", btxt).strip()
    parts = ["## 메일 머리\n" + "\n".join(head), "## 본문\n" + btxt]
    atts = list(msg.iter_attachments())
    if atts:
        parts.append("## 첨부 목록\n" + "\n".join("- %s (%d바이트)" % (a.get_filename() or "(이름 없음)",
                                                                   len(a.get_payload(decode=True) or b"")) for a in atts))
    with tempfile.TemporaryDirectory() as tmp:
        for i, a in enumerate(atts, 1):
            name = a.get_filename() or ("첨부%d" % i)
            ext = Path(name).suffix.lower()
            data = a.get_payload(decode=True) or b""
            f = Path(tmp) / ("a%d%s" % (i, ext))
            f.write_bytes(data)
            try:
                if ext == ".pdf":
                    with pymupdf.open(str(f)) as d:
                        t = "\n".join(pg.get_text().strip() for pg in d)
                    if len(t.strip()) < SCAN_CHARS:
                        t = "[글자 층이 없는 PDF 첨부: 텍스트가 필요하면 첨부를 꺼내 따로 등록해 OCR]"
                elif ext in (".hwp", ".hwpx", ".docx", ".xlsx"):
                    kordoc_to_text(f, Path(tmp) / ("a%d.md" % i))
                    t = (Path(tmp) / ("a%d.md" % i)).read_text(encoding="utf-8", errors="replace")
                elif ext in (".txt", ".csv"):
                    t = data.decode("utf-8", "replace")
                else:
                    continue
            except Exception as e:
                t = "[첨부 텍스트 추출 실패: %s]" % str(e)[:200]
            parts.append("## 첨부 %d: %s\n%s" % (i, name, t.strip()))
    (out / "all.txt").write_text("\n\n".join(parts), encoding="utf-8")


def process_text(case: Path, s: dict) -> None:
    out = case / s["text"]
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src_path(case, s), out / "all.txt")


HANDLERS = {"PDF": process_pdf, "스캔PDF": process_pdf, "텍스트PDF": process_pdf, "DOCX": process_docx,
            "HWP": process_hwp, "HWPX": process_hwp, "이미지": process_image, "텍스트": process_text,
            "메일": process_eml, "엑셀": process_xlsx, "CSV": process_csv}


def process(case: Path, data: dict, only: set[str] | None) -> None:
    todo = [s for s in data["sources"] if (only is None and s["status"] != "완료") or (only and s["id"] in only)]
    if not todo:
        print("처리할 자료가 없다(모두 완료).")
    for s in todo:
        print("[%s] %s (%s%s)" % (s["id"], s["title"], s["type"], ", %d쪽" % s["pages"] if s["pages"] else ""),
              flush=True)
        if not src_path(case, s).exists():
            s["status"], s["error"] = "실패", "원본이 없다: " + s["path"]
            print("  실패: " + s["error"])
            save_entry(case, s)
            continue
        try:
            shutil.rmtree(case / s["text"], ignore_errors=True)
            HANDLERS[s["type"]](case, s)
            s["status"] = "완료"
            s.pop("error", None)
            s["done"] = datetime.datetime.now().isoformat(timespec="seconds")
            print("  완료%s%s" % (" — 읽기 실패 %d쪽" % len(s["unreadable_pages"]) if s.get("unreadable_pages") else "",
                " — 표 %d쪽·사진 %d쪽, 확인용 PDF: %s" % (s.get("table_pages", 0), s.get("photo_pages", 0),
                                                    s["review_pdf"]) if s.get("review_pdf") else ""))
        except OcrNeeded as e:
            s["status"], s["error"] = "OCR 대기", str(e)
            print("  OCR 대기: " + s["error"])
        except Exception as e:
            s["status"], s["error"] = "실패", ("%s: %s" % (type(e).__name__, e))[:300]
            print("  실패: " + s["error"])
        save_entry(case, s)


def show_status(data: dict) -> None:
    for s in data["sources"]:
        extra = ""
        if s.get("unreadable_pages"):
            u = s["unreadable_pages"]
            extra += "  읽기 실패 %d쪽(%s%s)" % (len(u), ",".join(map(str, u[:8])), "…" if len(u) > 8 else "")
        if s.get("review_pdf"):
            extra += "  표 %d·사진 %d쪽 → %s" % (s.get("table_pages", 0), s.get("photo_pages", 0), s["review_pdf"])
        if s.get("blank_pages"):
            extra += "  글자 없는 쪽 %d → %s" % (len(s["blank_pages"]), s.get("blank_review_pdf", ""))
        if s.get("page_select"):
            extra += "  등록 쪽 %d개(%s)" % (len(s["page_select"]), s.get("page_select_text", ""))
        print("%s  %-4s  %-6s %5s쪽  %s  %s%s" % (s["id"], s["status"], s["type"], s.get("pages") or "-",
                                             s["group"], s["title"], extra))
        if s.get("error"):
            print("        " + s["error"])
    done = sum(s["status"] == "완료" for s in data["sources"])
    print("자료 %d개, 텍스트 완료 %d개" % (len(data["sources"]), done))


def page_image(case: Path, data: dict, sid: str, page: int, dpi: int) -> None:
    s = next((x for x in data["sources"] if x["id"] == sid), None)
    if not s:
        sys.exit("자료 ID가 없다: " + sid)
    out = case / "_text" / "_page"
    out.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(str(src_path(case, s))) as d:
        if not 1 <= page <= d.page_count:
            sys.exit("쪽 번호가 범위 밖이다(1~%d)" % d.page_count)
        path = out / ("%s_p%04d.png" % (sid, page))
        d[page - 1].get_pixmap(dpi=dpi).save(str(path))
    rs = s.get("record_start")
    print("%s PDF %d쪽%s → %s" % (s["title"], page, " (기록 약 %d쪽)" % (page + rs - 1) if rs else "",
                                 path.as_posix()))


def import_from(case: Path, data: dict, other: Path, only: set[str] | None) -> list[str]:
    src = load(other)
    known = {s["path"] for s in data["sources"]} | excluded_paths(data)
    added = []
    for o in src["sources"]:
        if o.get("status") != "완료" or (only and o["id"] not in only):
            continue
        path = Path(o["path"])
        path = (path if path.is_absolute() else other / path).resolve().as_posix()
        if path in known:
            continue
        sid = next_id(data)
        e = dict(o, id=sid, path=path, text="_text/" + sid, imported_from=other.resolve().as_posix() + "#" + o["id"])
        dst = case / e["text"]
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(other / o["text"], dst, ignore=shutil.ignore_patterns("*.pdf", "_work", "_img"))
        if o.get("review_pdf"):
            e["review_pdf"] = (other / o["review_pdf"]).resolve().as_posix()
        data["sources"].append(e)
        known.add(path)
        added.append(sid)
    return added


def single_file(f: Path) -> None:
    import tempfile
    kind = KIND_BY_EXT.get(f.suffix.lower())
    if not kind:
        sys.exit("처리할 수 없는 형식이다: " + f.suffix)
    with tempfile.TemporaryDirectory() as tmp:
        s = {"id": "F", "title": f.stem, "path": f.resolve().as_posix(), "type": kind,
             "text": "t", "record_start": None, "pages": None}
        if kind == "PDF":
            with pymupdf.open(str(f)) as d:
                s["pages"] = d.page_count
        HANDLERS[kind](Path(tmp), s)
        out = f.with_suffix(".txt")
        shutil.copyfile(Path(tmp) / "t" / "all.txt", out)
    print("텍스트: " + out.as_posix())


def main():
    ap = argparse.ArgumentParser(description="사건 자료 목록과 텍스트 만들기")
    ap.add_argument("case", help="사건 폴더")
    ap.add_argument("--add", help="바깥 원본 파일 또는 폴더를 경로로 등록")
    ap.add_argument("--import", dest="imp", help="다른 자료 폴더(sources.json이 있는 곳)에서 완료된 텍스트를 가져온다")
    ap.add_argument("--group", default="증거", help="자료 묶음(우리측·상대방·증거·참고자료 등)")
    ap.add_argument("--start", type=int, help="기록 시작 쪽(파일 하나를 --add 할 때)")
    ap.add_argument("--pages", help="PDF 하나를 --add 할 때 이 쪽들만 등록(예: 10-11,20-22,30). 쪽 번호는 원본 PDF 쪽")
    ap.add_argument("--only", help="이 자료 ID만 처리(쉼표 구분, 완료된 것도 다시 만든다)")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--page", nargs=2, metavar=("ID", "PDF쪽"))
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--no-process", action="store_true", help="등록만 하고 텍스트는 만들지 않는다")
    ap.add_argument("--exclude", help="이 원본을 등록 제외 목록에 올린다(등록되어 있으면 목록에서 삭제, 원본은 열지 않음)")
    ap.add_argument("--reason", help="--exclude 의 사유(자료 목록에 함께 기재)")
    a = ap.parse_args()

    case = Path(a.case)
    if case.is_file():
        single_file(case)
        return
    if not case.is_dir():
        sys.exit("사건 폴더가 없다: " + str(case))
    data = load(case)

    if a.status:
        show_status(data)
        return
    if a.page:
        page_image(case, data, a.page[0], int(a.page[1]), a.dpi)
        return

    dup = duplicate_ids(data)
    if dup:
        sys.exit("자료 목록에 같은 ID가 두 번 이상 있다: %s — sources.json을 바로잡은 뒤 다시 실행한다" % ", ".join(dup))
    if a.exclude:
        exclude(case, data, Path(a.exclude), a.reason)
        return

    if a.imp:
        only = set(a.only.split(",")) if a.only else None
        added = import_from(case, data, Path(a.imp), only)
        save(case, data)
        print("가져옴: " + (", ".join(added) if added else "없음(이미 있거나 완료된 자료 없음)"))
        show_status(data)
        return
    if a.add:
        p = Path(a.add)
        files = sorted([f for f in p.rglob("*") if f.suffix.lower() == ".pdf"], key=natural_key) if p.is_dir() else [p]
        if p.is_dir() and (a.start is not None or a.pages):
            sys.exit("--start·--pages 는 파일 하나를 등록할 때만 쓴다")
        added = register(case, data, files, a.group, a.start, a.pages)
    else:
        inp = case / "input"
        added = []
        if inp.is_dir():
            for f in sorted(inp.rglob("*"), key=natural_key):
                if f.is_file() and not f.name.startswith("_") and not is_ocr_output(f):
                    rel = f.relative_to(inp)
                    added += register(case, data, [f], rel.parts[0] if len(rel.parts) > 1 else "기타", None)
    save(case, data)
    if added:
        print("등록: " + ", ".join(added))
    if not a.no_process:
        only = set(a.only.split(",")) if a.only else None
        process(case, data, only)
    show_status(data)


if __name__ == "__main__":
    main()
