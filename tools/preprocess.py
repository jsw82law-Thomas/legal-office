r"""
사건 자료 목록과 텍스트 만들기 (2026-10-22 개편: NotebookLM 대신 자료를 직접 읽는 구조)

사건 자료는 이 PC의 파일을 직접 읽는다. 이 도구는
  ① 사건 폴더의 sources.json(자료 목록)에 자료를 등록하고 — input\ 아래 파일은 그대로, 수사기록처럼 큰
     바깥 원본은 복사하지 않고 경로만 적는다
  ② 자료마다 쪽별 텍스트를 _text\<자료 ID>\ 에 만든다 — 텍스트 PDF는 글자 층을 뽑고, 스캔 PDF·이미지·글자 없는
     쪽은 evidence-ocr 결과(원본 옆의 <원본 이름.확장자>_final.md)에서 가져온다. OCR은
     evidence-ocr 스킬(PaddleOCR-VL)로만 한다(2026-10-23). 결과가 없으면 'OCR 대기'로 남긴다.
     스캔 쪽 중 표·그림이 있거나 읽지 못한 쪽은 원본 그대로 모은 확인용 PDF를 만든다
  ③ 원본 대조용으로 원본의 특정 쪽을 그림으로 꺼낸다(원본 대조 1.5층)
경위: ${CLAUDE_PLUGIN_ROOT}/rules/structure.md '사건 자료 준비'.

사용
  py preprocess.py <사건 폴더>                          input\ 파일을 등록하고 텍스트가 없는 자료를 모두 처리
  py preprocess.py <사건 폴더> --add <파일|폴더> [--group 증거] [--start 기록 시작쪽] [--pages 10-11,30]
                                                         바깥 원본을 경로로 등록(복사 안 함). 폴더면 그 안 PDF 전부.
                                                         --pages 는 큰 PDF에서 그 쪽들만 등록(쪽 번호는 원본 PDF 쪽)
  받는 형식(2026-11-19 추가): 메일(.eml: 머리·본문·첨부 목록·첨부 문서 텍스트), 엑셀(.xlsx: 시트별 행),
  CSV, 한글(.hwp·.hwpx: pyhwp2md가 없으면 kordoc 명령줄). 텍스트 PDF의 글자 없는 쪽(표지·간지)은
  OCR 결과가 없으면 '글자 없는 쪽'으로 표시하고 빈쪽_확인용.pdf에 모은다(스캔 PDF는 종전대로 OCR 대기).
  py preprocess.py <사건 폴더> --exclude <파일> [--reason 사유]
                                                         원본을 등록 제외 목록에 올린다(인자 없이 실행해도 다시 등록하지 않음).
                                                         등록되어 있으면 자료 목록에서 삭제한다. 새 자료 ID는 기존 최댓값 + 1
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
               ".jpg": "이미지", ".jpeg": "이미지", ".png": "이미지", ".txt": "텍스트", ".md": "텍스트",
               # 2026-11-19: 사건 자료에 흔한 메일·엑셀·CSV(규칙 시험에서 등록하지 못했다)
               ".eml": "메일", ".xlsx": "엑셀", ".xls": "엑셀", ".csv": "CSV"}


def parse_pages(spec: str | None) -> list[int] | None:
    """'10-11,20-22,30' → [10, 11, 20, 21, 22, 30]. 비어 있으면 None."""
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
    """.mcp.json에 고정한 kordoc 버전(모든 PC가 같은 버전을 쓴다). 못 읽으면 버전 없이 부른다."""
    try:
        cfg = json.loads((TOOLS.parent.parent / ".mcp.json").read_text(encoding="utf-8"))
        for a in cfg["mcpServers"]["kordoc"]["args"]:
            if str(a).startswith("kordoc@"):
                return str(a)
    except Exception:
        pass
    return "kordoc"


def kordoc_to_text(src: Path, dst: Path) -> None:
    """kordoc 명령줄(npx)로 HWP·HWPX·XLSX·DOCX를 마크다운 텍스트로 바꾼다."""
    npx = shutil.which("npx")
    if not npx:
        raise RuntimeError("npx(Node.js)가 없어 kordoc을 부를 수 없다. 한글 파일은 PDF로 바꿔 등록해도 된다")
    r = subprocess.run([npx, "-y", kordoc_version(), str(src), "-o", str(dst)], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=600)
    if r.returncode != 0 or not dst.exists():
        raise RuntimeError("kordoc 변환 실패: " + (r.stderr or r.stdout)[-300:])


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


def next_id(data: dict) -> str:
    """새 자료 ID: 기존 ID의 최댓값 + 1. 등록 해제로 결번이 생겨도 기존 ID를 다시 쓰지 않는다
    ('자료 수 + 1'로 매기면 결번이 있을 때 기존 자료를 덮어쓴다)."""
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
    """사건 폴더 안이면 상대 경로로 적는다(PC마다 드라이브가 달라도 맞게). 밖이면 절대 경로."""
    try:
        return f.resolve().relative_to(case.resolve()).as_posix()
    except ValueError:
        return f.resolve().as_posix()


def excluded_paths(data: dict) -> set[str]:
    return {e["path"] for e in data.get("excluded", [])}


def exclude(case: Path, data: dict, f: Path, reason: str | None) -> None:
    """원본을 등록 제외 목록에 올린다. 인자 없이 실행할 때 input\\ 아래 파일을 다시 등록하지 않게 하려는 것이다
    (암호가 걸린 PDF 등). 이미 등록된 항목은 목록에서 삭제하고, 텍스트 폴더와 원본은 그대로 둔다."""
    rel = rel_path(case, f)
    removed = [s["id"] for s in data["sources"] if s["path"] == rel]
    data["sources"] = [s for s in data["sources"] if s["path"] != rel]
    if rel not in excluded_paths(data):
        data.setdefault("excluded", []).append(
            {"path": rel, "reason": reason or "", "date": datetime.date.today().isoformat()})
    save(case, data)
    print("등록 제외: %s%s" % (rel, " (자료 목록에서 삭제: %s, 텍스트 폴더는 남김)" % ", ".join(removed) if removed else ""))


def record_start(path: Path, pages: int | None, start: int | None):
    """원본 이름의 '(1~602)' 쪽 범위가 PDF 쪽수와 맞으면 기록 시작쪽으로 쓴다."""
    if start is not None:
        return start
    m = RANGE.search(path.name)
    if m and pages and int(m.group(2)) - int(m.group(1)) + 1 == pages:
        return int(m.group(1))
    return None


def register(case: Path, data: dict, files: list[Path], group: str, start: int | None,
             pages_spec: str | None = None) -> list[str]:
    # 같은 원본이라도 등록한 쪽 범위가 다르면 다른 자료로 본다(--pages)
    known = {(s["path"], s.get("page_select_text") or "") for s in data["sources"]}
    skip = excluded_paths(data)
    added = []
    for f in files:
        kind = KIND_BY_EXT.get(f.suffix.lower())
        if not kind:
            continue
        rel = rel_path(case, f)
        if rel in skip:  # 등록 제외 목록(--exclude): 원본을 열지도 않는다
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
        if sel:  # 큰 원본에서 이 쪽들만 쓴다. 쪽 번호는 원본 PDF 쪽 번호 그대로(--page 대조가 맞게)
            e["page_select"], e["page_select_text"] = sel, pages_spec
        data["sources"].append(e)
        known.add((rel, pages_spec or ""))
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
    """evidence-ocr(PaddleOCR-VL)이 원본 옆에 만드는 결과 파일."""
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
        raise OcrNeeded("OCR 결과가 없다: %s — evidence-ocr로 원본을 OCR한 뒤 다시 실행" % fm.name)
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
        # 2026-11-19: 글자 층이 있는 텍스트 PDF의 표지·간지·빈 쪽 때문에 자료 전체가 'OCR 대기'로 남지 않게 한다.
        # 글자 없는 쪽은 표시만 남기고 원본 그대로 모은 확인용 PDF를 만든다. 그 쪽에 내용이 있는지는 쪽 그림으로 본다.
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
        # 2026-11-19: pyhwp2md가 없는 PC는 .mcp.json에 고정한 kordoc 명령줄을 쓴다(HWP 3.0 포함)
        kordoc_to_text(src_path(case, s), out / "all.txt")


def process_xlsx(case: Path, s: dict) -> None:
    """엑셀: 시트마다 '## 시트: 이름' 머리 아래 행마다 '칸 | 칸 | 칸' 한 줄. 수식은 저장된 값으로 읽는다."""
    src, out = src_path(case, s), case / s["text"]
    out.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".xls":
        kordoc_to_text(src, out / "all.txt")  # 옛 형식은 kordoc이 읽지 못하면 실패로 남는다(xlsx로 저장해 등록)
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
    """메일: 머리(보낸 사람·받는 사람·참조·날짜·제목), 본문, 첨부 목록과 첨부 문서의 텍스트."""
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
    """다른 자료 폴더(예: D:\자료_OCR)에서 이미 만든 텍스트를 가져온다. OCR을 다시 하지 않는다.
    텍스트 폴더는 복사하고(권당 1MB 안팎), 원본 PDF와 표·사진 확인용 PDF는 그 자리의 절대 경로를 가리킨다."""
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

    dup = duplicate_ids(data)
    if dup:  # 같은 ID가 둘이면 --only 처리와 save_entry가 다른 자료를 덮어쓴다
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
