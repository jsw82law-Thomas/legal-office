# -*- coding: utf-8 -*-
"""hwpx 문서 문체 규칙 검사. 사용: python -I stylecheck.py 파일.hwpx [...]
위반 0건이면 종료 코드 0, 있으면 1."""
import os, re, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rules import check_text

def hwpx_paragraphs(path):
    z = zipfile.ZipFile(('\\\\?\\' + path) if os.name == 'nt' and not path.startswith('\\\\') else path)
    out = []
    for n in sorted(x for x in z.namelist() if re.match(r'Contents/section\d+\.xml$', x)):
        s = z.read(n).decode('utf-8', 'ignore')
        # 한글 메모(사용자 검토 의견)는 문서 본문이 아니므로 검사하지 않는다(2026-11-08)
        s = re.sub(r'<hp:fieldBegin [^>]*type="MEMO".*?</hp:fieldBegin>', '', s, flags=re.S)
        for p in re.findall(r'<hp:p [^>]*>(?:(?!<hp:p ).)*?</hp:p>', s, re.S):
            t = ''.join(re.findall(r'<hp:t>(.*?)</hp:t>', re.sub(r'<hp:(?:fwSpace|lineBreak)/>', ' ', p), re.S))
            t = re.sub(r'<[^>]+>', '', t).strip()
            if t: out.append(t)
    return out

def check_hwpx(path):
    hits = []
    for t in hwpx_paragraphs(path):
        for name, ctx in check_text(t):
            hits.append((name, ctx))
    return hits

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    total = 0
    for f in sys.argv[1:]:
        h = check_hwpx(os.path.abspath(f))
        total += len(h)
        print(f'== {f}: {len(h)}건')
        for name, ctx in h: print(f'  [{name}] …{ctx}…')
    sys.exit(1 if total else 0)
