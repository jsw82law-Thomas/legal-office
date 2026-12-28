import html, os, re, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rules import check_text

def hwpx_paragraphs(path):
    z = zipfile.ZipFile(('\\\\?\\' + path) if os.name == 'nt' and not path.startswith('\\\\') else path)
    out = []
    for n in sorted(x for x in z.namelist() if re.match(r'Contents/section\d+\.xml$', x)):
        s = z.read(n).decode('utf-8', 'ignore')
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
