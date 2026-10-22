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
  py preprocess.py <사건 폴더> --import <다른 자료 폴더> [--only S001,S002]
                                                         다른 자료 폴더에서 이미 만든 텍스트를 가져온다(OCR 다시 안 함)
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

def quality(text: str) -> tuple[bool, float]:
    """(읽기 실패 여부, 점수). 눕혀 스캔한 쪽을 OCR하면 한자 조각·한두 글자 조각만 나온다(2026-10-22 2권 시험:
    547쪽 전부가 90도 누워 있어 거의 모든 쪽이 '卜1 牟 수결' 같은 조각이 됨). 두 글자 이상 한글 낱말의 비율이
    (숫자 포함) 낮거나 한자 조각이 많으면 실패로 본다. 글자가 50자 미만이면 판단하지 않는다(빈 쪽·사진)."""
    chars = [c for c in text if not c.isspace()]
    if len(chars) < 50:
        return False, 0.0
    hanja = sum("一" <= c <= "鿿" for c in chars) / len(chars)
    # 숫자도 정상 글자로 센다(통계표·목록 쪽이 실패로 잡히지 않게). 1~4권 OCR 결과로 맞춘 기준
    good = len("".join(re.findall(r"[가-힣]{2,}|\d+(?:[.,:]\d+)*%?", text))) / len(chars)
    return (hanja > 0.05 or good < 0.4), good - 2 * hanja


def _ocr_dir(png: Path, raw: Path, rows: Path) -> None:
    for d in (raw, rows):
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    str(OCR_DIR / "ocr.ps1"), str(png), str(raw)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([PY, str(OCR_DIR / "rows.py"), str(raw), str(rows)], check=True)


def ocr_pages(pdf: Path, pages: list[int], out: Path, detect: bool) -> dict:
    """PDF의 지정 쪽을 BATCH 쪽씩 그림 → OCR → 줄 맞춤 → (표 판정) → 그림 삭제.

    읽기에 실패한 쪽(quality)과 글자가 거의 없는 가로 쪽은 그림을 90도·270도로 돌려 다시 읽고 가장 잘 읽힌
    방향을 쓴다. 그래도 실패하면 '읽기 실패'로 분류해 확인용 PDF에 넣는다."""
    from PIL import Image
    work = out / "_work"
    results, rotated, unreadable = [], {}, []
    prefer = 90  # 먼저 시도할 회전 각도. 맞은 방향으로 바뀐다
    for i in range(0, len(pages), BATCH):
        batch = pages[i:i + BATCH]
        png, raw, rows = work / "png", work / "raw", work / "rows"
        shutil.rmtree(png, ignore_errors=True)
        png.mkdir(parents=True)
        subprocess.run([PY, str(OCR_DIR / "render.py"), str(pdf), str(png), str(DPI),
                        ",".join(map(str, batch))], check=True, stdout=subprocess.DEVNULL)
        _ocr_dir(png, raw, rows)
        retry = []
        for p in batch:
            name = "p%04d" % p
            bad, _ = quality((rows / (name + ".txt")).read_text(encoding="utf-8"))
            with Image.open(png / (name + ".png")) as im:
                landscape = im.width > im.height
            short = len("".join((rows / (name + ".txt")).read_text(encoding="utf-8").split())) < 50
            if bad or (landscape and short):
                retry.append(name)
        if retry:  # 돌려서 다시 읽는다(PIL rotate 는 반시계 방향)
            # 앞에서 맞았던 방향을 먼저 읽고, 거기서 실패한 쪽만 다른 방향으로 읽는다(한 권은 대개 한 방향으로 눕혀 있다)
            order = (prefer, 360 - prefer)
            best = {n: (0,) + tuple(reversed(quality((rows / (n + ".txt")).read_text(encoding="utf-8"))))
                    for n in retry}  # 이름 → (각도, 점수, 실패 여부)
            todo = list(retry)
            for ang in order:
                if not todo:
                    break
                rp = work / ("png%d" % ang)
                shutil.rmtree(rp, ignore_errors=True)
                rp.mkdir(parents=True)
                for name in todo:
                    with Image.open(png / (name + ".png")) as im:
                        im.rotate(ang, expand=True).save(rp / (name + ".png"))
                _ocr_dir(rp, work / ("raw%d" % ang), work / ("rows%d" % ang))
                for name in todo:
                    b, sc = quality((work / ("rows%d" % ang) / (name + ".txt")).read_text(encoding="utf-8"))
                    if sc > best[name][1]:
                        best[name] = (ang, sc, b)
                todo = [n for n in todo if best[n][2] or best[n][0] == 0]
            for name in retry:
                ang, _, best_bad = best[name]
                if ang:  # 돌린 쪽의 결과·그림으로 바꿔 끼운다(표 판정도 바로 선 그림으로)
                    prefer = ang
                    for kind, ext in (("rows", ".txt"), ("raw", ".txt"), ("png", ".png")):
                        shutil.copyfile(work / ("%s%d" % (kind, ang)) / (name + ext), work / kind / (name + ext))
                    rotated[int(name[1:])] = ang
                if best_bad:
                    unreadable.append(int(name[1:]))
        for f in rows.glob("p*.txt"):
            shutil.copyfile(f, out / f.name)
        if detect:
            tj = work / "tables.json"
            subprocess.run([PY, str(OCR_DIR / "detect_tables.py"), str(png), str(raw), str(tj)],
                           check=True, stdout=subprocess.DEVNULL)
            for r in json.loads(tj.read_text(encoding="utf-8")):
                if r["pdf_page"] in unreadable:  # 잡음 글자로 표를 잘못 판정하지 않게 덮어쓴다
                    r.update({"class": "읽기 실패", "tag": ""})
                results.append(r)
        print("    OCR %d/%d쪽%s" % (min(i + BATCH, len(pages)), len(pages),
                                  " (돌려 읽음 누적 %d쪽)" % len(rotated) if rotated else ""), flush=True)
    shutil.rmtree(work, ignore_errors=True)
    return {"tables": results, "rotated": rotated, "unreadable": sorted(unreadable)}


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
        res = ocr_pages(pdf, scan, out, detect=True)
        tables = res["tables"]
        (out / "tables.json").write_text(json.dumps(tables, ensure_ascii=False, indent=1), encoding="utf-8")
        s["rotated_pages"] = len(res["rotated"])
        s["unreadable_pages"] = res["unreadable"]
        if res["rotated"]:
            (out / "rotated.json").write_text(json.dumps(res["rotated"]), encoding="utf-8")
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
    work = out / "_img"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    pdf = work / "img.pdf"
    with pymupdf.open(str(img)) as d:  # 어떤 형식이든 한 쪽짜리 PDF로 맞춰 같은 OCR 경로를 쓴다
        pdf.write_bytes(d.convert_to_pdf())
    res = ocr_pages(pdf, [1], out, detect=False)
    s["rotated_pages"], s["unreadable_pages"] = len(res["rotated"]), res["unreadable"]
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
            save_entry(case, s)
            continue
        try:
            shutil.rmtree(case / s["text"], ignore_errors=True)
            HANDLERS[s["type"]](case, s)
            s["status"] = "완료"
            s.pop("error", None)
            s["done"] = datetime.datetime.now().isoformat(timespec="seconds")
            print("  완료%s%s" % (" — 돌려 읽음 %d쪽, 읽기 실패 %d쪽" % (s.get("rotated_pages", 0), len(
                s.get("unreadable_pages", []))) if s.get("rotated_pages") or s.get("unreadable_pages") else "",
                " — 표 %d쪽·사진 %d쪽, 확인용 PDF: %s" % (s.get("table_pages", 0), s.get("photo_pages", 0),
                                                    s["review_pdf"]) if s.get("review_pdf") else ""))
        except Exception as e:
            s["status"], s["error"] = "실패", ("%s: %s" % (type(e).__name__, e))[:300]
            print("  실패: " + s["error"])
        save_entry(case, s)


def show_status(data: dict) -> None:
    for s in data["sources"]:
        extra = ""
        if s.get("rotated_pages"):
            extra += "  돌려 읽음 %d쪽" % s["rotated_pages"]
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
