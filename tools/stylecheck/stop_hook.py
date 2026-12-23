import os, sys, json, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from rules import check_text
import record

RULES_HOME = os.path.join(os.path.expanduser('~'), '.claude', 'rules_sync')
RULES_CFG = os.path.join(RULES_HOME, 'config.json')


def rules_active(drive):
    try:
        return json.load(open(RULES_CFG, encoding='utf-8')).get('drives', {}).get(drive) == 'on'
    except Exception:
        return False


def read_tail(path, nbytes=6_000_000):
    with open(path, 'rb') as f:
        f.seek(0, 2); size = f.tell(); f.seek(max(0, size - nbytes))
        data = f.read()
    lines = data.decode('utf-8', 'ignore').splitlines()
    if size > nbytes: lines = lines[1:]
    out = []
    for l in lines:
        try: out.append(json.loads(l))
        except Exception: pass
    return out


def is_prompt(d):
    if d.get('type') != 'user' or d.get('isMeta') or d.get('isCompactSummary'): return False
    o = d.get('origin')
    if isinstance(o, dict) and o.get('kind') != 'human': return False
    c = (d.get('message') or {}).get('content')
    if isinstance(c, str): return bool(c.strip())
    if isinstance(c, list):
        return any(isinstance(x, dict) and x.get('type') == 'text' for x in c) and not any(isinstance(x, dict) and x.get('type') == 'tool_result' for x in c)
    return False


def last_text(entries):
    k = max((i for i, d in enumerate(entries) if is_prompt(d)), default=-1)
    texts = []
    for d in entries[k + 1:]:
        if d.get('type') != 'assistant': continue
        c = (d.get('message') or {}).get('content')
        if isinstance(c, list):
            for x in c:
                if isinstance(x, dict) and x.get('type') == 'text' and x.get('text', '').strip(): texts.append(x['text'])
    return texts[-1] if texts else ''


def main():
    try: data = json.load(sys.stdin)
    except Exception: return
    cwd = (data.get('cwd') or os.getcwd()).replace('/', '\\')
    if not rules_active(cwd[:2].upper()): return
    tp = data.get('transcript_path')
    if not tp or not os.path.exists(tp): return
    text = last_text(read_tail(tp))
    if not text: return
    hits = check_text(text)
    record.append([('답변', name, ctx) for name, ctx in hits], cwd)
    try:
        os.makedirs(record.STATE, exist_ok=True)
        with open(os.path.join(record.STATE, 'last_run.txt'), 'w', encoding='utf-8') as lr:
            lr.write(f'{datetime.datetime.now():%Y-%m-%d %H:%M:%S} 답변 검사 위반 {len(hits)}건\n')
    except Exception:
        pass


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
