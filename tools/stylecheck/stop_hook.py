# -*- coding: utf-8 -*-
"""Claude Code Stop 훅: 답변이 끝날 때마다 공통 규칙(드라이브 최상위 CLAUDE.md)의 문체 규칙을 자동 검사한다.
- 검사 1: 이번 턴의 마지막 답변 글(인용·코드 제외)
- 검사 2: 이번 턴에 작업 드라이브 아래 새로 만든 .hwpx(압수물 원본 폴더·유형 폴더는 건너뜀, 8초 이내)
위반이 있으면 decision=block 으로 답변 종료를 막고 위반 목록을 돌려준다.
같은 턴에서 3번째 차단부터는 막지 않고 사용자 화면에 경고만 남긴다(무한 반복 방지).
작업 폴더(cwd)의 드라이브가 공통 규칙 적용 드라이브(~\\.claude\\rules_sync\\config.json에서 on)가 아니면 아무것도 하지 않는다.
검사 기록은 ~\\.claude\\rules_sync\\stylecheck_state 에 남긴다. 더 건너뛸 폴더 이름은 config.json의 skip_dirs 목록에 둔다."""
import os, sys, json, re, time, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from rules import check_text
from stylecheck import check_hwpx

LP = '\\\\?\\'
SKIP_DIRS = {'Export', 'Bookmark', 'Logical Files', '$RECYCLE.BIN', '$Recycle.Bin', 'System Volume Information',
             '.git', 'node_modules', '_stylecheck', 'stylecheck', '.claude'}
MAX_BLOCKS = 2
RULES_HOME = os.path.join(os.path.expanduser('~'), '.claude', 'rules_sync')
RULES_CFG = os.path.join(RULES_HOME, 'config.json')
STATE = os.path.join(RULES_HOME, 'stylecheck_state')

def load_cfg():
    try: return json.load(open(RULES_CFG, encoding='utf-8'))
    except Exception: return {}

CFG = load_cfg()
SKIP_LOWER = {s.lower() for s in SKIP_DIRS} | {str(s).lower() for s in CFG.get('skip_dirs', [])}

def rules_active(drive):
    # 공통 규칙 적용 드라이브인지(설정 파일이 없으면 적용하지 않음)
    return CFG.get('drives', {}).get(drive) == 'on'

def parse_ts(s):
    try: return datetime.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
    except Exception: return None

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
    # 사용자가 직접 입력한 메시지만 턴의 시작으로 본다(요약·훅 피드백·작업 알림 제외)
    if d.get('type') != 'user' or d.get('isMeta') or d.get('isCompactSummary'): return False
    o = d.get('origin')
    if isinstance(o, dict) and o.get('kind') != 'human': return False
    c = (d.get('message') or {}).get('content')
    if isinstance(c, str): return bool(c.strip())
    if isinstance(c, list):
        return any(isinstance(x, dict) and x.get('type') == 'text' for x in c) and not any(isinstance(x, dict) and x.get('type') == 'tool_result' for x in c)
    return False

def turn_info(entries):
    k = max((i for i, d in enumerate(entries) if is_prompt(d)), default=-1)
    start = parse_ts(entries[k].get('timestamp', '')) if k >= 0 else None
    texts, read_rules = [], False
    for d in entries[k + 1:]:
        if d.get('type') != 'assistant': continue
        c = (d.get('message') or {}).get('content')
        if isinstance(c, list):
            for x in c:
                if not isinstance(x, dict): continue
                if x.get('type') == 'text' and x.get('text', '').strip(): texts.append(x['text'])
                elif x.get('type') == 'tool_use':
                    inp = json.dumps(x.get('input') or {}, ensure_ascii=False).replace('\\\\', '\\').replace('/', '\\').upper()
                    if re.search(r'[A-Z]:\\CLAUDE\.MD', inp) or 'RULES_SYNC' in inp: read_rules = True
    return start, texts, read_rules

def new_hwpx(since, root='E:\\', maxdepth=6, budget=8.0):
    found = []
    deadline = time.time() + budget
    def walk(d, depth):
        if time.time() > deadline: return
        try: it = list(os.scandir(LP + d))
        except Exception: return
        for e in it:
            name = e.name
            p = os.path.join(d, name)
            try:
                if e.is_dir(follow_symlinks=False):
                    if depth < maxdepth and name.lower() not in SKIP_LOWER and not name.startswith('유형 '):
                        walk(p, depth + 1)
                elif name.lower().endswith('.hwpx'):
                    # 만든 시각·수정 시각이 모두 이번 턴 이후인 파일만(복사한 원본은 수정 시각이 예전이라 제외)
                    st = e.stat()
                    if st.st_ctime >= since and st.st_mtime >= since: found.append(p)
            except Exception: pass
    walk(root, 0)
    return found

def main():
    try: data = json.load(sys.stdin)
    except Exception: return
    cwd = (data.get('cwd') or os.getcwd()).replace('/', '\\')
    drv = cwd[:2].upper()
    if not rules_active(drv): return
    tp = data.get('transcript_path')
    if not tp or not os.path.exists(tp): return
    start, texts, read_rules = turn_info(read_tail(tp))
    problems = []
    if texts:
        for name, ctx in check_text(texts[-1]):
            problems.append(f'[답변] [{name}] …{ctx}…')
    if start:
        docs = new_hwpx(start - 5, root=drv + '\\')
        for f in docs:
            try: hits = check_hwpx(f)
            except Exception: continue
            for name, ctx in hits:
                problems.append(f'[문서 {os.path.basename(f)}] [{name}] …{ctx}…')
        if docs and not read_rules:
            problems.append('[절차] 이번 턴에 문서(' + ', '.join(os.path.basename(f) for f in docs[:5]) +
                            ')를 저장했으나 작업 드라이브의 CLAUDE.md를 다시 읽은 기록이 없음: 규칙 파일을 읽고 원고 전체를 직접 대조할 것')
    sid = re.sub(r'[^A-Za-z0-9-]', '', str(data.get('session_id', 'x')))[:60]
    os.makedirs(STATE, exist_ok=True)
    with open(os.path.join(STATE, 'last_run.txt'), 'w', encoding='utf-8') as lr:
        lr.write(f'{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {sid} 위반 {len(problems)}건\n')
    sf = os.path.join(STATE, sid + '.json')
    try: st = json.load(open(sf, encoding='utf-8'))
    except Exception: st = {}
    key = str(start)
    if not problems:
        if st:
            try: os.remove(sf)
            except Exception: pass
        return
    n = st.get(key, 0)
    with open(os.path.join(STATE, 'log.txt'), 'a', encoding='utf-8') as lg:
        lg.write(f'{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {sid} block#{n + 1} {len(problems)}건\n' + '\n'.join(problems[:40]) + '\n')
    if n >= MAX_BLOCKS:
        print(json.dumps({'systemMessage': f'문체 규칙 검사: 정정 후에도 위반 {len(problems)}건이 남아 있습니다({os.path.join(STATE, "log.txt")}).'}, ensure_ascii=False))
        return
    st = {key: n + 1}
    json.dump(st, open(sf, 'w', encoding='utf-8'))
    reason = ('공통 규칙(CLAUDE.md) 문체 규칙 위반이 자동 검사에서 발견되었습니다. 문체 규칙 절을 다시 읽고 아래 표현을 정정하십시오.\n'
              '- 답변 위반: 정정한 답변 전문을 다시 작성하십시오(앞 답변을 대체하는 정정 답변이라고 한 줄로 밝힘).\n'
              '- 문서 위반: 이번 턴에 새로 만든 그 파일을 정정해 다시 저장하고, 정정 사실을 답변에 밝히십시오.\n'
              '인용 「…」 안의 원문은 검사하지 않습니다.\n\n' + '\n'.join(problems[:40]) +
              (f'\n… 외 {len(problems) - 40}건' if len(problems) > 40 else ''))
    print(json.dumps({'decision': 'block', 'reason': reason}, ensure_ascii=False))

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
