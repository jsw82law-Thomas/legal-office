# 사용: py render.py <PDF> <출력 폴더> <dpi> [쪽 목록 1,2,5 (비우면 전부)]
import sys, time, os, pymupdf
sys.stdout.reconfigure(encoding="utf-8")  # 하위 프로세스로 불릴 때 cp949로 한글·기호를 못 찍는 일 방지
src, out, dpi = sys.argv[1], sys.argv[2], int(sys.argv[3])
os.makedirs(out, exist_ok=True)
d = pymupdf.open(src)
pages = [int(x) for x in sys.argv[4].split(",")] if len(sys.argv) > 4 else range(1, d.page_count + 1)
t = time.time()
for p in pages:
    d[p - 1].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY).save(os.path.join(out, "p%04d.png" % p))
print("rendered", len(pages), "pages in", round(time.time() - t, 1), "s")
