# 표가 있는 쪽 고르기(시험용). 사용: py detect_tables.py <쪽 PNG 폴더> <OCR 위치 텍스트 폴더> <결과 json>
# 판정
#   표      : 가로선 3개 이상이 몰린 덩어리 + 그 덩어리를 가로지르는 세로선 3개 이상(바깥 테두리 2개 + 안쪽 칸막이)
#   결재란  : 위 덩어리 안 OCR 글자에 결재·기안·전결 등이 있으면 표가 아니라 결재란으로 본다
#   숫자 목록: 선은 없지만 숫자가 든 짧은 줄이 많이 몰린 쪽
import json, os, re, sys
sys.stdout.reconfigure(encoding="utf-8")  # 하위 프로세스로 불릴 때 cp949로 한글·기호를 못 찍는 일 방지
import numpy as np
from PIL import Image

png_dir, raw_dir, out_path = sys.argv[1:4]
SCALE = 0.5  # 300dpi → 150dpi
GYEOLJAE = re.compile(r"결\s*재|기\s*안|전\s*결|지휘\s*및\s*의견|경\s*로")


def runs(mask_1d):
    """1차원 참/거짓 배열에서 가장 긴 연속 구간의 (길이, 시작)."""
    if not mask_1d.any():
        return 0, 0
    d = np.diff(np.concatenate(([0], mask_1d.astype(np.int8), [0])))
    s, e = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    i = int(np.argmax(e - s))
    return int(e[i] - s[i]), int(s[i])


def h_lines(dark):
    H, W = dark.shape
    rows = []
    for y in range(H):
        n, s = runs(dark[y])
        if n >= 0.25 * W:
            rows.append((y, s, s + n))
    lines = []
    for y, x0, x1 in rows:  # 붙은 행은 선 하나
        if lines and y - lines[-1]["y1"] <= 2:
            L = lines[-1]
            L.update(y1=y, x0=min(L["x0"], x0), x1=max(L["x1"], x1))
        else:
            lines.append({"y0": y, "y1": y, "x0": x0, "x1": x1})
    return lines


def v_lines(dark):
    H, W = dark.shape
    cols = []
    for x in range(W):
        n, s = runs(dark[:, x])
        if n >= 0.06 * H:
            cols.append((x, s, s + n))
    lines = []
    for x, y0, y1 in cols:
        if lines and x - lines[-1]["x1"] <= 2:
            L = lines[-1]
            L.update(x1=x, y0=min(L["y0"], y0), y1=max(L["y1"], y1))
        else:
            lines.append({"x0": x, "x1": x, "y0": y0, "y1": y1})
    return lines


def ocr_lines(path):
    out = []
    for ln in open(path, encoding="utf-8").read().splitlines():
        p = ln.split("\t", 3)
        if len(p) == 4:
            out.append((int(p[0]) * SCALE, int(p[1]) * SCALE, int(p[2]) * SCALE, p[3]))
    return out


result = []
for name in sorted(os.listdir(png_dir)):
    if not name.endswith(".png"):
        continue
    img = Image.open(os.path.join(png_dir, name))
    img = img.resize((int(img.width * SCALE), int(img.height * SCALE)))
    arr = np.asarray(img)
    dark = arr < 185  # 흐린 선도 잡는다
    H, W = dark.shape
    hl, vl = h_lines(dark), v_lines(dark)
    texts = ocr_lines(os.path.join(raw_dir, name[:-4] + ".txt"))
    # 가로선을 세로 간격 12% 이내끼리 묶어 덩어리로
    blocks = []
    for L in sorted(hl, key=lambda l: l["y0"]):
        if blocks and L["y0"] - blocks[-1]["y1"] <= 0.12 * H:
            b = blocks[-1]
            b.update(y1=L["y1"], x0=min(b["x0"], L["x0"]), x1=max(b["x1"], L["x1"]))
            b["n"] += 1
        else:
            blocks.append({"y0": L["y0"], "y1": L["y1"], "x0": L["x0"], "x1": L["x1"], "n": 1})
    kinds = []
    for b in blocks:
        if b["n"] < 2:
            continue
        span = b["y1"] - b["y0"]
        crossing = [v for v in vl if v["x0"] >= b["x0"] - 5 and v["x1"] <= b["x1"] + 5
                    and min(v["y1"], b["y1"]) - max(v["y0"], b["y0"]) >= 0.5 * span]
        if len(crossing) < 3:
            continue
        inside = " ".join(t for l, t0, h, t in texts if b["y0"] - 5 <= t0 + h / 2 <= b["y1"] + 5)
        kinds.append({"kind": "결재란" if GYEOLJAE.search(inside) and span < 0.2 * H else "표",
                      "rows": b["n"], "cols": len(crossing) - 1, "top": round(b["y0"] / H, 2),
                      "height": round(span / H, 2)})
    # 선 없는 숫자 목록
    rows_txt = [t for *_, t in texts]
    # 결재란의 일시(2026.06.08. 19:46)·쪽 번호만 있는 줄은 빼고 센다
    datey = re.compile(r"^[\d\s.:\-~]*$")
    numeric = [t for t in rows_txt if len(t) <= 40 and sum(ch.isdigit() for ch in t) >= max(2, 0.3 * len(t))
               and not datey.match(t)]
    mid = ((arr > 50) & (arr < 200))
    # 사진: 회색 화소가 64x64 칸의 40% 넘게 찬 칸이 쪽의 6% 이상(QR·머리글 띠는 작아서 빠진다)
    hh, ww = (H // 64) * 64, (W // 64) * 64
    cells = mid[:hh, :ww].reshape(hh // 64, 64, ww // 64, 64).mean(axis=(1, 3))
    photo = (cells > 0.4).mean() >= 0.06
    alltext = " ".join(rows_txt)
    tag = ""
    for pat, t in ((r"주민\s*등록|가족\s*관계|기본\s*증명|등\s*본", "신분 서류"),
                   (r"112\s*신고|신고사건\s*처리", "112 신고처리표"),
                   (r"SHA|MD5|Hash|해시|정보\s*목록", "해시·정보 목록"),
                   (r"처리\s*카드", "민원 처리카드")):
        if re.search(pat, alltext, re.I):
            tag = t; break
    page = int(name[1:5])
    k = "표" if any(x["kind"] == "표" for x in kinds) else ("표" if len(numeric) >= 12 else
                                                         ("결재란" if kinds else ""))
    if photo and not any(x["rows"] >= 4 for x in kinds):
        k = "사진"
    result.append({"pdf_page": page, "class": k, "tag": tag if k in ("표", "사진") else "",
                   "blocks": kinds, "numeric_lines": len(numeric), "photo": bool(photo)})

json.dump(result, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
from collections import Counter
print(Counter(r["class"] or "없음" for r in result))
