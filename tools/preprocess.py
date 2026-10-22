r"""
사건 자료 목록과 텍스트 만들기 (2026-10-22 개편: NotebookLM 대신 자료를 직접 읽는 구조)

사건 자료는 이 PC의 파일을 직접 읽는다. 이 도구는
  ① 사건 폴더의 sources.json(자료 목록)에 자료를 등록하고 — input\ 아래 파일은 그대로, 수사기록처럼 큰
     바깥 원본은 복사하지 않고 경로만 적는다
  ② 자료마다 쪽별 텍스트를 _text\<자료 ID>\ 에 만든다 — 텍스트 PDF는 글자 층을 뽑고, 스캔 PDF·글자 없는
     쪽은 Windows 내장 한국어 OCR(${CLAUDE_PLUGIN_ROOT}/tools/ocr)로 읽는다. 스캔 PDF는 표·사진 쪽 확인용 PDF도 만든다
  ③ 원본 대조용으로 원본의 특정 쪽을 그림으로 꺼낸다(원본 대조 1.5층)
경위·OCR 시험 결과: ${CLAUDE_PLUGIN_ROOT}/tools/ocr/README.md, ${CLAUDE_PLUGIN_ROOT}/rules/structure.md '사건 자료 준비'.

사용
  py preprocess.py <사건 폴더>                          input\ 파일을 등록하고 텍스트가 없는 자료를 모두 처리
  py preprocess.py <사건 폴더> --add <파일|폴더> [--group 증거] [--start 기록 시작쪽]
                                                         바깥 원본을 경로로 등록(복사 안 함). 폴더면 그 안 PDF 전부
  py preprocess.py <사건 폴더> --only S001,S002          일부 자료만 처리
  py preprocess.py <사건 폴더> --status                  자료별 텍스트 상태
  py preprocess.py <사건 폴더> --page S001 130 [--dpi 200]
                                                         원본 PDF의 130쪽을 그림으로 꺼내 경로를 알려 준다(Read로 연다)
  py preprocess.py <파일>                               자료 목록 없이 파일 하나만 같은 폴더의 <이름>.txt 로(양식 샘플 등)

만들어지는 것 (사건 폴더 기준)
  sources.json                  자료 목록(ID·제목·원본 경로·묶음·종류·쪽수·기록 시작쪽·텍스트 상태)
  _text\<ID>\pNNNN.txt          PDF n쪽의 텍스트(스캔은 OCR, 같은 높이의 줄을 합쳐 문·답·표의 행을 한 줄로)
  _text\<ID>\all.txt            쪽 머리 '=== <제목> PDF n쪽 (기록 약 m쪽) ===' 를 붙여 이은 전문(검색용)
  _text\<ID>\tables.json        스캔 PDF의 표·사진 쪽 판정
  _text\<ID>\표사진_확인용.pdf  표·사진 쪽만 원본 그대로 모은 것(사용자 확인용)
  _text\_page\                  --page 로 꺼낸 원본 쪽 그림
"""

import argparse
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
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
BATCH = 40          # 스캔 PDF를 이만큼씩 그림 → OCR → 지움(디스크 절약)
DPI = 300
SCAN_CHARS = 30     # 글자 층이 이보다 적은 쪽은 OCR로 읽는다
RANGE = re.compile(r"\(\s*(\d+)\s*[~\-]\s*(\d+)\s*(?:쪽)?\s*(?:[,，][^)]*)?\)")
KIND_BY_EXT = {".pdf": "PDF", ".docx": "DOCX", ".hwp": "HWP", ".hwpx": "HWPX",
               ".jpg": "이미지", ".jpeg": "이미지", ".png": "이미지", ".txt": "텍스트", ".md": "텍스트"}


# ──────────────────────────────────────────
# 자료 목록
# ──────────────────────────────────────────

def load(case: Path) -> dict:
    p = case / "sources.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"version": 1, "sources": []}


def save(case: Path, data: dict) -> None:
    tmp = case / "sources.json.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, case / "sources.json")


def natural_key(p: Path):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p.name)]


def record_start(path: Path, pages: int | None, start: int | None):
    """원본 이름의 '(2~648)' 쪽 범위가 PDF 쪽수와 맞으면 기록 시작쪽으로 쓴다."""
    if start is not None:
        return start
    m = RANGE.search(path.name)
    if m and pages and int(m.group(2)) - int(m.group(1)) + 1 == pages:
        return int(m.group(1))
    return None


def register(case: Path, data: dict, files: list[Path], group: str, start: int | None) -> list[str]:
    known = {s["path"] for s in data["sources"]}
    added = []
    for f in files:
        kind = KIND_BY_EXT.get(f.suffix.lower())
        if not kind:
            continue
        try:  # 사건 폴더 안이면 상대 경로로 적는다(PC마다 드라이브가 달라도 맞게)
            rel = f.resolve().relative_to(case.resolve()).as_posix()
        except ValueError:
            rel = f.resolve().as_posix()
        if rel in known:
            continue
        pages = None
        if kind == "PDF":
            with pymupdf.open(str(f)) as d:
                pages = d.page_count
        sid = "S%03d" % (len(data["sources"]) + 1)
        data["sources"].append({
            "id": sid, "title": f.stem, "path": rel, "group": group, "type": kind, "pages": pages,
            "record_start": record_start(f, pages, start), "text": "_text/" + sid, "status": "대기",
            "added": datetime.date.today().isoformat()})
        known.add(rel)
        added.append(sid)
    return added


def src_path(case: Path, s: dict) -> Path:
    p = Path(s["path"])
    return p if p.is_absolute() else case / p


# ──────────────────────────────────────────
# 텍스트 만들기
# ──────────────────────────────────────────

def ocr_pages(pdf: Path, pages: list[int], out: Path, detect: bool) -> list[dict]:
    """PDF의 지정 쪽을 BATCH 쪽씩 그림 → OCR → 줄 맞춤 → (표 판정) → 그림 삭제."""
    work = out / "_work"
    results = []
    for i in range(0, len(pages), BATCH):
        batch = pages[i:i + BATCH]
        png, raw = work / "png", work / "raw"
        for d in (png, raw):
            shutil.rmtree(d, ignore_errors=True)
            d.mkdir(parents=True)
        subprocess.run([PY, str(OCR_DIR / "render.py"), str(pdf), str(png), str(DPI),
                        ",".join(map(str, batch))], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(OCR_DIR / "ocr.ps1"), str(png), str(raw)], check=True, stdout=subprocess.DEVNULL)
        subprocess.run([PY, str(OCR_DIR / "rows.py"), str(raw), str(out)], check=True)
        if detect:
            tj = work / "tables.json"
            subprocess.run([PY, str(OCR_DIR / "detect_tables.py"), str(png), str(raw), str(tj)],
                           check=True, stdout=subprocess.DEVNULL)
            results += json.loads(tj.read_text(encoding="utf-8"))
        print("    OCR %d/%d쪽" % (min(i + BATCH, len(pages)), len(pages)), flush=True)
    shutil.rmtree(work, ignore_errors=True)
    return results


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
    with pymupdf.open(str(pdf)) as d:
        for i, page in enumerate(d, 1):
            t = page.get_text().strip()
            if len(t) >= SCAN_CHARS:
                (out / ("p%04d.txt" % i)).write_text(t, encoding="utf-8")
            else:
                scan.append(i)
    s["ocr_pages"] = len(scan)
    s["type"] = "스캔PDF" if len(scan) > 0.5 * (s["pages"] or 1) else "텍스트PDF"
    if scan:
        print("  글자 층이 없는 %d쪽을 OCR한다" % len(scan), flush=True)
        tables = ocr_pages(pdf, scan, out, detect=True)
        (out / "tables.json").write_text(json.dumps(tables, ensure_ascii=False, indent=1), encoding="utf-8")
        if any(t["class"] in ("표", "사진") for t in tables):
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
    work = out / "_work"
    shutil.rmtree(work, ignore_errors=True)
    (work / "png").mkdir(parents=True)
    with pymupdf.open(str(img)) as d:  # 어떤 형식이든 PNG로 맞춘다
        d[0].get_pixmap(dpi=DPI).save(str(work / "png" / "p0001.png"))
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    str(OCR_DIR / "ocr.ps1"), str(work / "png"), str(work / "raw")], check=True,
                   stdout=subprocess.DEVNULL)
    subprocess.run([PY, str(OCR_DIR / "rows.py"), str(work / "raw"), str(out)], check=True)
    shutil.rmtree(work, ignore_errors=True)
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
        raise RuntimeError("pyhwp2md가 없다(pip install pyhwp2md). 한글 파일은 PDF로 바꿔 등록해도 된다")


def process_text(case: Path, s: dict) -> None:
    out = case / s["text"]
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src_path(case, s), out / "all.txt")


HANDLERS = {"PDF": process_pdf, "스캔PDF": process_pdf, "텍스트PDF": process_pdf, "DOCX": process_docx,
            "HWP": process_hwp, "HWPX": process_hwp, "이미지": process_image, "텍스트": process_text}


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
            save(case, data)
            continue
        try:
            shutil.rmtree(case / s["text"], ignore_errors=True)
            HANDLERS[s["type"]](case, s)
            s["status"] = "완료"
            s.pop("error", None)
            s["done"] = datetime.datetime.now().isoformat(timespec="seconds")
            print("  완료%s" % (" — 표 %d쪽·사진 %d쪽, 확인용 PDF: %s" % (s.get("table_pages", 0), s.get(
                "photo_pages", 0), s["review_pdf"]) if s.get("review_pdf") else ""))
        except Exception as e:
            s["status"], s["error"] = "실패", ("%s: %s" % (type(e).__name__, e))[:300]
            print("  실패: " + s["error"])
        save(case, data)


def show_status(data: dict) -> None:
    for s in data["sources"]:
        extra = ""
        if s.get("review_pdf"):
            extra = "  표 %d·사진 %d쪽 → %s" % (s.get("table_pages", 0), s.get("photo_pages", 0), s["review_pdf"])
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


def single_file(f: Path) -> None:
    """자료 목록 없이 파일 하나만 텍스트로 바꾼다(양식저장 스킬 등). 결과는 같은 폴더의 <이름>.txt."""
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
    ap.add_argument("--group", default="증거", help="자료 묶음(우리측·상대방·증거·참고자료 등)")
    ap.add_argument("--start", type=int, help="기록 시작 쪽(파일 하나를 --add 할 때)")
    ap.add_argument("--only", help="이 자료 ID만 처리(쉼표 구분, 완료된 것도 다시 만든다)")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--page", nargs=2, metavar=("ID", "PDF쪽"))
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--no-process", action="store_true", help="등록만 하고 텍스트는 만들지 않는다")
    a = ap.parse_args()

    case = Path(a.case)
    if case.is_file():  # 파일 하나(양식 샘플 등): 같은 폴더에 <이름>.txt 를 만든다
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

    if a.add:
        p = Path(a.add)
        files = sorted([f for f in p.rglob("*") if f.suffix.lower() == ".pdf"], key=natural_key) if p.is_dir() else [p]
        if p.is_dir() and a.start is not None:
            sys.exit("--start 는 파일 하나를 등록할 때만 쓴다")
        added = register(case, data, files, a.group, a.start)
    else:
        inp = case / "input"
        added = []
        if inp.is_dir():
            for f in sorted(inp.rglob("*"), key=natural_key):
                if f.is_file() and not f.name.startswith("_"):
                    rel = f.relative_to(inp)  # input\증거\a.pdf → 묶음 '증거'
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
