# 표·사진 쪽 확인용 PDF. 사용: py build_review_pdf.py <원본 PDF> <판정 json> <출력 PDF> <권 이름> <기록 시작쪽>
import json, sys
sys.stdout.reconfigure(encoding="utf-8")  # 하위 프로세스로 불릴 때 cp949로 한글·기호를 못 찍는 일 방지
import pymupdf

src_path, res_path, out_path, vol, start = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5])
FONT = "C:/Windows/Fonts/malgun.ttf"
res = json.load(open(res_path, encoding="utf-8"))
GROUPS = [("표", "", "표(문서 종류 미분류)"), ("사진", "", "사진"), ("사진", "112 신고처리표", "사진(112 신고처리표)"),
          ("표", "112 신고처리표", "112 신고사건처리표"), ("표", "민원 처리카드", "민원 처리카드"),
          ("표", "신분 서류", "신분 서류(주민등록표·가족관계증명서 등)"), ("표", "해시·정보 목록", "해시값·정보 목록"),
          ("읽기 실패", "", "읽기 실패(돌려 읽어도 OCR이 글자를 읽지 못한 쪽, 원본으로 직접 확인)")]
groups = [(title, [r["pdf_page"] for r in res if r["class"] == c and r["tag"] == t]) for c, t, title in GROUPS]
groups = [(t, ps) for t, ps in groups if ps]

src = pymupdf.open(src_path)
out = pymupdf.open()


def text_page(lines):
    p = out.new_page(width=595, height=842)
    p.insert_font(fontname="mg", fontfile=FONT)
    y = 60
    for size, s in lines:
        if y > 800:
            p = out.new_page(width=595, height=842)
            p.insert_font(fontname="mg", fontfile=FONT)
            y = 60
        p.insert_text((50, y), s, fontname="mg", fontsize=size)
        y += size + 8


def wrap(pages, per=14):
    nums = [str(n + start - 1) for n in pages]  # 기록 쪽(대략)
    return [", ".join(nums[i:i + per]) for i in range(0, len(nums), per)]


cover = [(16, f"{vol} 표·사진 쪽 확인용 (OCR 시험, 2026-10-22)"), (10, ""),
         (10, f"원본: {src_path} ({src.page_count}쪽)"),
         (10, "표·사진이 있는 쪽과 OCR이 읽지 못한 쪽을 자동으로 골라 원본 그대로 모았다."),
         (10, "쪽마다 왼쪽 위에 'PDF n쪽 / 기록 약 m쪽 / 분류'를 찍었다."),
         (10, "기록 쪽은 원본 이름의 쪽 범위로 셈한 값이라 1~4쪽 어긋날 수 있다(인쇄된 쪽 번호가 정확)."),
         (10, "자동 판정이라 놓친 표와 잘못 잡은 쪽이 있다(1권 표본에서 확인)."), (10, "")]
for title, ps in groups:
    cover.append((12, f"{title}: {len(ps)}쪽 (기록 약)"))
    cover += [(9, "   " + ln) for ln in wrap(ps)]
    cover.append((9, ""))
text_page(cover)

toc = [[1, "목차", 1]]
for title, ps in groups:
    first = None
    for n in ps:
        out.insert_pdf(src, from_page=n - 1, to_page=n - 1)
        pg = out[-1]
        if first is None:
            first = out.page_count
        pg.insert_font(fontname="mg", fontfile=FONT)
        label = f"PDF {n}쪽 / 기록 약 {n + start - 1}쪽 / {title}"
        # 원본 쪽에 회전값이 있으면 보이는 화면 기준 왼쪽 위에 오도록 좌표를 되돌린다
        m = pg.derotation_matrix
        r = pymupdf.Rect(8, 8, 8 + 9 * len(label), 26) * m
        pg.draw_rect(r, color=(1, 0, 0), fill=(1, 1, 0.85), width=0.8)
        pg.insert_text(pymupdf.Point(12, 21) * m, label, fontname="mg", fontsize=10, color=(0.8, 0, 0),
                       rotate=pg.rotation)
    toc.append([1, f"{title} ({len(ps)}쪽)", first])
out.set_toc(toc)
out.save(out_path, garbage=3, deflate=True)
print("pages", out.page_count, {t: len(p) for t, p in groups})
