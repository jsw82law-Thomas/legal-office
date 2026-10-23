r"""
사건 자료 목록과 텍스트 만들기 (2026-10-22 개편: NotebookLM 대신 자료를 직접 읽는 구조)

사건 자료는 이 PC의 파일을 직접 읽는다. 이 도구는
  ① 사건 폴더의 sources.json(자료 목록)에 자료를 등록하고 — input\ 아래 파일은 그대로, 수사기록처럼 큰
     바깥 원본은 복사하지 않고 경로만 적는다
  ② 자료마다 쪽별 텍스트를 _text\<자료 ID>\ 에 만든다 — 텍스트 PDF는 글자 층을 뽑고, 스캔 PDF·이미지·글자 없는
     쪽은 evidence-ocr 결과(원본 옆의 <원본 이름.확장자>_final.md)에서 가져온다. OCR은 RTX 4080 PC에서
     evidence-ocr 스킬(PaddleOCR-VL)로만 한다(2026-10-23). 결과가 없으면 'OCR 대기'로 남긴다.
     스캔 쪽 중 표·그림이 있거나 읽지 못한 쪽은 원본 그대로 모은 확인용 PDF를 만든다
  ③ 원본 대조용으로 원본의 특정 쪽을 그림으로 꺼낸다(원본 대조 1.5층)
경위: ${CLAUDE_PLUGIN_ROOT}/rules/structure.md '사건 자료 준비'.

사용
  py preprocess.py <사건 폴더>                          input\ 파일을 등록하고 텍스트가 없는 자료를 모두 처리
  py preprocess.py <사건 폴더> --add <파일|폴더> [--group 증거] [--start 기록 시작쪽]
                                                         바깥 원본을 경로로 등록(복사 안 함). 폴더면 그 안 PDF 전부
  py preprocess.py <사건 폴더> --only S001,S002          일부 자료만 처리
  py preprocess.py <사건 폴더> --status                  자료별 텍스트 상태
  py preprocess.py <사건 폴더> --page S001 130 [--dpi 200]
                                                         원본 PDF의 130쪽을 그림으로 꺼내 경로를 알려 준다(Read로 연다)
  py preprocess.py <사건 폴더> --import <다른 자료 폴더> [--only S001,S002]
                                                         다른 자료 폴더에서 이미 만든 텍스트를 가져온다(OCR 다시 안 함)
  py preprocess.py <파일>                               자료 목록 없이 파일 하나만 같은 폴더의 <이름>.txt 로(양식 샘플 등)

만들어지는 것 (사건 폴더 기준)
  sources.json                  자료 목록(ID·제목·원본 경로·묶음·종류·쪽수·기록 시작쪽·텍스트 상태)
  _text\<ID>\pNNNN.txt          PDF n쪽의 텍스트(스캔 쪽은 evidence-ocr 결과, 표는 행마다 '칸 | 칸' 한 줄로)
  _text\<ID>\all.txt            쪽 머리 '=== <제목> PDF n쪽 (기록 약 m쪽) ===' 를 붙여 이은 전문(검색용)
  _text\<ID>\tables.json        스캔 쪽의 표·사진·읽기 실패 판정
  _text\<ID>\표사진_확인용.pdf  표·사진 쪽만 원본 그대로 모은 것(사용자 확인용)
  _text\_page\                  --page 로 꺼낸 원본 쪽 그림
"""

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
    tmp = case / ("sources.json.%d.tmp" % os.getpid())
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    for _ in range(50):  # 다른 프로세스가 같은 파일을 바꾸는 순간이면 잠시 뒤 다시
        try:
            os.replace(tmp, case / "sources.json")
            return
        except PermissionError:
            time.sleep(0.2)
    os.replace(tmp, case / "sources.json")


def save_entry(case: Path, s: dict) -> None:
    """자료 하나만 갱신한다. 같은 폴더의 다른 자료를 다른 프로세스가 동시에 처리해도(--only) 서로의 결과를
    덮어쓰지 않도록, 저장 직전에 파일을 다시 읽어 이 자료 항목만 바꿔 넣는다(잠금 파일로 차례를 지킨다)."""
    lock = case / "sources.json.lock"
    for _ in range(300):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            time.sleep(0.1)
    else:
        fd = None  # 30초 넘게 잠겨 있으면 남은 잠금 파일로 보고 그냥 진행한다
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

class OcrNeeded(Exception):
    """스캔 쪽이 있는데 evidence-ocr 결과(<원본 이름.확장자>_final.md)가 아직 없다."""


def final_md(src: Path) -> Path:
    """evidence-ocr(PaddleOCR-VL, RTX 4080 PC의 F:/evidence_prep)이 원본 옆에 만드는 결과 파일."""
    return src.with_name(src.name + "_final.md")


def is_ocr_output(f: Path) -> bool:
    """evidence-ocr이 만든 파일인가(<원본>_final.md, <원본>_output 폴더 안의 쪽별 md·그림). 자료로 등록하지 않는다."""
    if any(part.endswith("_output") for part in f.parent.parts):
        return True
    return f.name.endswith("_final.md") and f.with_name(f.name[:-len("_final.md")]).exists()


FINAL_HEAD = re.compile(r"^## (\d+) 페이지[ \t]*$", re.MULTILINE)
FINAL_SEP = "\n\n---\n\n"
IMG_MARK = "[이미지 생략]"


def read_final(path: Path) -> dict[int, str]:
    """_final.md를 '## N 페이지' 머리글로 나눠 {PDF 쪽 번호(1부터): 본문}을 돌려준다."""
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
    """OCR 결과 마크다운을 검색·인용용 텍스트로 바꾼다. HTML 표는 행마다 '칸 | 칸 | 칸' 한 줄로 푼다."""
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
    """확인용 PDF에 넣을 쪽인가. 읽기 실패(글자도 그림도 없음) > 표 > 사진(그림이 있는 쪽) > ''."""
    chars = len(re.sub(r"\s", "", md.replace(IMG_MARK, "")))
    if chars < 10 and IMG_MARK not in md:
        return "읽기 실패"
    if re.search(r"<table", md, re.I):
        return "표"
    if IMG_MARK in md:
        return "사진"
    return ""


def ocr_pages(src: Path, pages: list[int], out: Path) -> dict:
    """스캔 쪽의 텍스트를 evidence-ocr 결과에서 가져와 pNNNN.txt로 쓴다. OCR은 하지 않는다."""
    fm = final_md(src)
    if not fm.exists():
        raise OcrNeeded("OCR 결과가 없다: %s — RTX 4080 PC에서 evidence-ocr로 원본을 OCR한 뒤 다시 실행" % fm.name)
    found = read_final(fm)
    results, unreadable = [], []
    for p in pages:
        md = found.get(p)
        if md is None:  # 결과에 그 쪽이 없다(병합 누락 등)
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
    """다른 자료 폴더(예: E:\기록원본_OCR\수사기록)에서 이미 만든 텍스트를 가져온다. OCR을 다시 하지 않는다.
    텍스트 폴더는 복사하고(권당 1MB 안팎), 원본 PDF와 표·사진 확인용 PDF는 그 자리의 절대 경로를 가리킨다."""
    src = load(other)
    known = {s["path"] for s in data["sources"]}
    added = []
    for o in src["sources"]:
        if o.get("status") != "완료" or (only and o["id"] not in only):
            continue
        path = Path(o["path"])
        path = (path if path.is_absolute() else other / path).resolve().as_posix()
        if path in known:
            continue
        sid = "S%03d" % (len(data["sources"]) + 1)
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
    ap.add_argument("--import", dest="imp", help="다른 자료 폴더(sources.json이 있는 곳)에서 완료된 텍스트를 가져온다")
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
        if p.is_dir() and a.start is not None:
            sys.exit("--start 는 파일 하나를 등록할 때만 쓴다")
        added = register(case, data, files, a.group, a.start)
    else:
        inp = case / "input"
        added = []
        if inp.is_dir():
            for f in sorted(inp.rglob("*"), key=natural_key):
                if f.is_file() and not f.name.startswith("_") and not is_ocr_output(f):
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
