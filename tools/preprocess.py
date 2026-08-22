"""
법률 사건 자료 전처리기 (하이브리드)
- 텍스트 PDF  → .txt 추출
- 스캔 PDF   → .png 이미지 변환 (Claude Vision이 읽음)
- Word DOCX  → .txt 추출
- HWP/HWPX  → .md 변환
- 이미지 파일 → 그대로 유지

사용법: python preprocess.py [사건폴더경로]
예시:   python preprocess.py "cases\2025_임대차"
"""

import sys
import subprocess
from pathlib import Path

try:
    import pdfplumber
    import fitz  # pymupdf
    from docx import Document
    from PIL import Image
except ImportError as e:
    print(f"[오류] 필요한 라이브러리가 없습니다: {e}")
    print("실행: pip install pdfplumber pymupdf python-docx Pillow")
    sys.exit(1)


# ──────────────────────────────────────────
# PDF 처리
# ──────────────────────────────────────────

def is_scanned_pdf(pdf_path, threshold=50):
    """PDF가 스캔본인지 판별 (페이지당 글자수로 판단)"""
    try:
        with pdfplumber.open(pdf_path) as pdf:
            check_pages = pdf.pages[:3]
            total_chars = sum(
                len(page.extract_text() or "")
                for page in check_pages
            )
            avg_chars = total_chars / max(len(check_pages), 1)
            return avg_chars < threshold
    except Exception:
        return True  # 오류 시 스캔본으로 간주


def process_text_pdf(pdf_path, output_path):
    """텍스트 PDF → .txt (이미지 포함 페이지는 PNG 병행 저장)"""
    texts = []
    image_pages = []  # 이미지가 감지된 페이지 번호 목록

    # fitz로 이미지 포함 페이지 감지
    doc = fitz.open(str(pdf_path))
    pages_with_images = set()
    for i, page in enumerate(doc):
        if page.get_images(full=False):
            pages_with_images.add(i)

    # 이미지 포함 페이지 → PNG 변환 (해당 페이지만)
    for i in pages_with_images:
        page = doc[i]
        mat = fitz.Matrix(2.0, 2.0)
        pix = page.get_pixmap(matrix=mat)
        img_path = output_path.parent / f"{pdf_path.stem}_p{i+1:03d}_img.png"
        pix.save(str(img_path))
        image_pages.append((i + 1, img_path.name))
    doc.close()

    # pdfplumber로 텍스트 추출
    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages):
            text = page.extract_text()
            page_header = f"=== {i+1}페이지 ==="
            if i in pages_with_images:
                img_name = f"{pdf_path.stem}_p{i+1:03d}_img.png"
                page_header += f" [이미지 포함 → {img_name} 참조]"
            if text and text.strip():
                texts.append(f"{page_header}\n{text.strip()}")
            elif i in pages_with_images:
                texts.append(f"{page_header}\n(텍스트 없음 — 이미지 파일 참조)")

    if texts:
        content = "\n\n".join(texts)
        if image_pages:
            summary = ", ".join(f"{p}페이지" for p, _ in image_pages)
            content = f"# 이미지 감지: {summary} → PNG 파일 병행 저장됨\n\n" + content
        output_path.write_text(content, encoding="utf-8")
        return True
    return False


def process_scanned_pdf(pdf_path, output_dir):
    """스캔 PDF → PNG 이미지들 (Claude Vision이 읽음)"""
    doc = fitz.open(str(pdf_path))
    image_paths = []

    for i, page in enumerate(doc):
        # 해상도 2배 확대 (선명도 향상)
        mat = fitz.Matrix(2.0, 2.0)
        pix = page.get_pixmap(matrix=mat)

        img_path = output_dir / f"{pdf_path.stem}_p{i+1:03d}.png"
        pix.save(str(img_path))
        image_paths.append(img_path)

    doc.close()

    # 이미지 경로 목록 저장 (Claude Code가 참조)
    manifest_path = output_dir / f"{pdf_path.stem}_pages.txt"
    manifest_path.write_text(
        f"# {pdf_path.name} 스캔 이미지 목록\n" +
        f"# 총 {len(image_paths)}페이지\n\n" +
        "\n".join(str(p.name) for p in image_paths),
        encoding="utf-8"
    )
    return image_paths


# ──────────────────────────────────────────
# Word DOCX 처리
# ──────────────────────────────────────────

def process_docx(docx_path, output_path):
    """DOCX → .txt"""
    doc = Document(str(docx_path))
    texts = []

    for para in doc.paragraphs:
        if para.text.strip():
            texts.append(para.text.strip())

    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(
                cell.text.strip() for cell in row.cells
            )
            if row_text.strip():
                texts.append(row_text)

    output_path.write_text("\n\n".join(texts), encoding="utf-8")
    return True


# ──────────────────────────────────────────
# HWP/HWPX 처리
# ──────────────────────────────────────────

def process_hwp(hwp_path, output_path):
    """HWP/HWPX → .md"""
    try:
        result = subprocess.run(
            ["pyhwp2md", str(hwp_path), "-o", str(output_path)],
            capture_output=True,
            text=True,
            check=True
        )
        return True
    except subprocess.CalledProcessError as e:
        print(f"  [오류] HWP 변환 실패: {e}")
        return False
    except FileNotFoundError:
        print("  [오류] pyhwp2md가 설치되지 않았습니다.")
        print("  실행: pip install pyhwp2md")
        return False


# ──────────────────────────────────────────
# 메인 처리 함수
# ──────────────────────────────────────────

def preprocess_case(case_path_str):
    case_path = Path(case_path_str)

    if not case_path.exists():
        print(f"[오류] 폴더를 찾을 수 없습니다: {case_path}")
        return

    input_dir = case_path / "input"
    if not input_dir.exists():
        print(f"[오류] input 폴더가 없습니다: {input_dir}")
        return

    print(f"\n{'='*50}")
    print(f"  사건 전처리 시작: {case_path.name}")
    print(f"{'='*50}\n")

    stats = {"텍스트PDF": 0, "스캔PDF": 0, "Word": 0,
             "HWP": 0, "건너뜀": 0, "실패": 0}

    # input\ 하위 모든 파일 처리
    all_files = [
        f for f in input_dir.rglob("*")
        if f.is_file() and not f.name.startswith("_")
        and f.suffix.lower() not in [".txt", ".md", ".png", ".jpg", ".jpeg"]
    ]

    if not all_files:
        print("처리할 파일이 없습니다.")
        return

    for file_path in sorted(all_files):
        suffix = file_path.suffix.lower()
        rel_path = file_path.relative_to(input_dir)
        print(f"처리 중: {rel_path}")

        # ── PDF ──
        if suffix == ".pdf":
            if is_scanned_pdf(file_path):
                print(f"  → 스캔 PDF 감지 → 이미지 변환 중...")
                images = process_scanned_pdf(file_path, file_path.parent)
                print(f"  ✅ {len(images)}페이지 이미지로 변환됨")
                stats["스캔PDF"] += 1
            else:
                output = file_path.with_suffix(".txt")
                if process_text_pdf(file_path, output):
                    # 이미지 감지 여부를 txt 첫 줄에서 확인
                    first_line = output.read_text(encoding="utf-8").splitlines()[0]
                    if first_line.startswith("# 이미지 감지"):
                        print(f"  ✅ 텍스트 추출 완료 → {output.name}")
                        print(f"  🖼️  {first_line}")
                    else:
                        print(f"  ✅ 텍스트 추출 완료 → {output.name}")
                    stats["텍스트PDF"] += 1
                else:
                    # 텍스트 추출 실패 시 이미지로 재시도
                    print(f"  ⚠️  텍스트 추출 실패 → 이미지로 재변환...")
                    images = process_scanned_pdf(file_path, file_path.parent)
                    print(f"  ✅ {len(images)}페이지 이미지로 변환됨")
                    stats["스캔PDF"] += 1

        # ── Word ──
        elif suffix == ".docx":
            output = file_path.with_suffix(".txt")
            if process_docx(file_path, output):
                print(f"  ✅ Word 텍스트 추출 완료 → {output.name}")
                stats["Word"] += 1
            else:
                print(f"  ❌ 실패")
                stats["실패"] += 1

        # ── HWP/HWPX ──
        elif suffix in [".hwp", ".hwpx"]:
            output = file_path.with_suffix(".md")
            if process_hwp(file_path, output):
                print(f"  ✅ HWP 변환 완료 → {output.name}")
                stats["HWP"] += 1
            else:
                print(f"  ❌ 실패")
                stats["실패"] += 1

        else:
            stats["건너뜀"] += 1
            continue

    # 결과 요약
    print(f"\n{'='*50}")
    print(f"  전처리 완료!")
    print(f"  텍스트PDF: {stats['텍스트PDF']}개")
    print(f"  스캔PDF:   {stats['스캔PDF']}개 (이미지 변환)")
    print(f"  Word:      {stats['Word']}개")
    print(f"  HWP/HWPX:  {stats['HWP']}개")
    print(f"  실패:      {stats['실패']}개")
    print(f"{'='*50}\n")
    print("✅ Claude Code를 실행할 준비가 됐습니다!")


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "."
    preprocess_case(path)
