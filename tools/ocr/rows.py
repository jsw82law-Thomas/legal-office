# OCR 줄(left, top, height, text)을 세로 위치로 묶어 사람이 읽는 줄로 되돌린다.
# 사용: py rows.py <ocr 폴더> <출력 폴더>
import os, sys
sys.stdout.reconfigure(encoding="utf-8")  # 하위 프로세스로 불릴 때 cp949로 한글·기호를 못 찍는 일 방지

src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
for name in sorted(os.listdir(src)):
    items = []
    for ln in open(os.path.join(src, name), encoding="utf-8").read().splitlines():
        parts = ln.split("\t", 3)
        if len(parts) == 4:
            l, t, h, text = int(parts[0]), int(parts[1]), max(1, int(parts[2])), parts[3]
            items.append((t + h / 2, h, l, text))
    items.sort()
    rows = []
    for c, h, l, text in items:
        # 세로 중심이 앞 줄 높이의 절반 안이면 같은 줄로 본다(문·답 표시와 본문, 표의 같은 행)
        if rows and abs(c - rows[-1]["c"]) <= 0.5 * max(h, rows[-1]["h"]):
            rows[-1]["parts"].append((l, text))
        else:
            rows.append({"c": c, "h": h, "parts": [(l, text)]})
    lines = ["  ".join(t for _, t in sorted(r["parts"])) for r in rows]
    open(os.path.join(out, name), "w", encoding="utf-8").write("\n".join(lines))
