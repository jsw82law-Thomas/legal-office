# -*- coding: utf-8 -*-
"""문서 문체 규칙 검사. 사용: python -I stylecheck.py 파일.hwpx|파일.md|파일.txt|파일.html [...]
hwpx는 본문 문단을, md·txt는 파일 전문을, html은 태그·스크립트·코드를 제외한 글자를 rules.check_text로 검사한다
(md 원고 검사는 2026-11-19 추가: 규칙 시험에서 md 원고를 넣자 zip 오류로 끝났다. html은 같은 날 파일 전달 전
검사 훅 deliver_hook.py를 만들면서 추가). 위반 0건이면 종료 코드 0, 있으면 1, 처리할 수 없는 형식이면 2."""
import html, os, re, sys, zipfile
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

SUPPORTED = ('.hwpx', '.md', '.txt', '.html', '.htm')

def html_text(path):
    s = open(path, encoding='utf-8', errors='replace').read()
    s = re.sub(r'<!--.*?-->', ' ', s, flags=re.S)
    s = re.sub(r'<(script|style|code|pre)\b.*?</\1\s*>', ' ', s, flags=re.S | re.I)
    s = re.sub(r'<br\s*/?>|</(?:p|div|li|tr|td|th|h\d|title)\s*>', '\n', s, flags=re.I)
    s = re.sub(r'<[^>]+>', ' ', s)
    return html.unescape(s)

def check_file(path):
    """형식에 맞게 검사해 [(규칙, 문맥)]을 돌려준다. 처리할 수 없는 형식이면 None."""
    ext = os.path.splitext(path)[1].lower()
    if ext == '.hwpx':
        return check_hwpx(os.path.abspath(path))
    if ext in ('.md', '.txt'):
        return check_text(open(path, encoding='utf-8', errors='replace').read())
    if ext in ('.html', '.htm'):
        return check_text(html_text(path))
    return None

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    total = 0
    bad = False
    for f in sys.argv[1:]:
        h = check_file(f)
        if h is None:
            print(f'== {f}: 처리할 수 없는 형식이다(hwpx·md·txt·html만). hwp는 한글에서 hwpx로 저장한 뒤 검사한다.')
            bad = True
            continue
        total += len(h)
        print(f'== {f}: {len(h)}건')
        for name, ctx in h: print(f'  [{name}] …{ctx}…')
    sys.exit(1 if total else (2 if bad else 0))
