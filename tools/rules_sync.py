# -*- coding: utf-8 -*-
"""공통 규칙 파일(각 드라이브 최상위 CLAUDE.md)의 드라이브별 적용 선택과 자동 동기화.

드라이브 상태(config.json의 drives):
  on   규칙 적용. 드라이브 최상위에 CLAUDE.md 사본을 두고, 다른 적용 드라이브와 같은 내용으로 유지한다.
  off  적용하지 않음. 다시 묻지 않는다.
  없음 세션을 새로 시작할 때마다 적용 여부를 사용자에게 묻게 한다(set <드라이브> ask로 되돌림).

기준 내용
  - PC마다 그 PC에 이미 있는 CLAUDE.md가 기준이다. 처음 적용하는 드라이브에 CLAUDE.md가 있으면 그 내용이 기준이 되고,
    그 뒤 적용하는 드라이브에는 기준 내용을 복사한다. 규칙 내용은 배포하지 않는다.
  - 설정·백업은 PC마다 사용자 폴더(~\\.claude\\rules_sync)에 둔다. 답변 끝 문체 검사(stylecheck\\stop_hook.py)도
    이 설정에서 적용(on)한 드라이브에서만 동작한다.

동기화 원칙
  - 마지막으로 맞춘 내용의 해시(last_hash)와 다른 사본이 하나뿐이면, 그 사본을 기준으로 나머지를 맞춘다.
  - 서로 다르게 수정된 사본이 둘 이상이면 아무것도 덮어쓰지 않고 멈춘다(adopt로 기준 드라이브를 지정).
  - 덮어쓰거나 치우는 사본은 모두 backup 폴더에 남긴다.

명령
  hook-session        SessionStart 훅. 동기화 후, 적용 드라이브면 규칙 전문을 맥락에 넣고, 미정 드라이브면 적용 여부를 묻게 한다.
  hook-posttool       (2026-11-19 훅 등록 해제, 명령만 남김) Write·Edit로 적용 드라이브의 CLAUDE.md를 고치면 곧바로
                      다른 적용 드라이브에 반영한다. hook-session이 세션 시작·재개·압축 때마다 동기화하고 동기화된 전문을
                      맥락에 넣으므로 수정 직후 반영은 필요하지 않다(사본은 그 드라이브의 다음 세션에서만 읽힌다).
  set <드라이브> on|off|ask
  adopt <드라이브>    충돌 때 그 드라이브 사본을 기준으로 맞춘다.
  sync | status | active <경로>
"""
import os, sys, json, hashlib, datetime, re

HOME = os.environ.get('RULES_SYNC_HOME') or os.path.join(os.path.expanduser('~'), '.claude', 'rules_sync')
CFG = os.path.join(HOME, 'config.json')
BAK = os.path.join(HOME, 'backup')
LOG = os.path.join(HOME, 'log.txt')
ROOTS = json.loads(os.environ['RULES_SYNC_ROOTS']) if os.environ.get('RULES_SYNC_ROOTS') else {}  # 시험용 드라이브 대체 경로
ME = os.path.abspath(__file__)
PY = sys.executable
DEFAULT = {'drives': {}, 'last_hash': None}


def root(d): return ROOTS.get(d, d + '\\')
def rpath(d): return os.path.join(root(d), 'CLAUDE.md')
def mounted(d): return os.path.isdir(root(d))
def sha(b): return hashlib.sha256(b).hexdigest()
def now(): return datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def drive_of(s):
    m = re.match(r'^\s*([A-Za-z]):', s or '')
    return (m.group(1).upper() + ':') if m else None


def load():
    try:
        c = json.load(open(CFG, encoding='utf-8'))
        c.setdefault('drives', {})
        return c
    except Exception:
        return json.loads(json.dumps(DEFAULT))


def save(c):
    os.makedirs(HOME, exist_ok=True)
    tmp = CFG + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(c, f, ensure_ascii=False, indent=1)
    os.replace(tmp, CFG)


def log(msg):
    try:
        os.makedirs(HOME, exist_ok=True)
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(f'{now()} {msg}\n')
    except Exception:
        pass


def read(p):
    try:
        with open(p, 'rb') as f:
            return f.read()
    except Exception:
        return None


def backup(d, data, why):
    os.makedirs(BAK, exist_ok=True)
    p = os.path.join(BAK, f'{datetime.datetime.now():%Y%m%d_%H%M%S}_{d[0]}_{why}_CLAUDE.md')
    with open(p, 'wb') as f:
        f.write(data)
    return p


def write(d, data):
    p = rpath(d)
    tmp = p + '.rules_sync_tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, p)


def sync(c, prefer=None, force=False):
    """적용 드라이브 사본을 같은 내용으로 맞춘다. 돌려주는 값: (기준 내용, 갱신한 드라이브, 충돌 드라이브)"""
    on = [d for d, s in sorted(c['drives'].items()) if s == 'on' and mounted(d)]
    copies = {d: read(rpath(d)) for d in on}
    have = {d: b for d, b in copies.items() if b is not None}
    if not have:
        return None, [], []
    last = c.get('last_hash')
    changed = {d: b for d, b in have.items() if sha(b) != last}
    if prefer and prefer in have:
        others = [d for d in changed if d != prefer and sha(changed[d]) != sha(have[prefer])]
        if others and last and not force:
            return None, [], sorted([prefer] + others)
        base = have[prefer]
    elif last is None:
        base = have[max(have, key=lambda d: os.path.getmtime(rpath(d)))]
    else:
        kinds = {sha(b) for b in changed.values()}
        if len(kinds) > 1:
            return None, [], sorted(changed)
        base = next(iter(changed.values())) if changed else next(iter(have.values()))
    h = sha(base)
    upd = []
    for d in on:
        cur = copies[d]
        if cur is not None and sha(cur) == h:
            continue
        try:
            if cur is not None:
                backup(d, cur, 'overwritten')
            write(d, base)
            upd.append(d)
        except Exception as e:
            log(f'쓰기 실패 {d}: {e}')
    if c.get('last_hash') != h or upd:
        c['last_hash'] = h
        c['updated'] = now()
        save(c)
    if upd:
        log('동기화: ' + ', '.join(upd) + ' 갱신')
    return base, upd, []


def conflict_text(conf):
    return ('[공통 규칙 동기화 멈춤] 여러 드라이브의 CLAUDE.md가 서로 다르게 수정되어 자동으로 덮어쓰지 않았다: '
            + ', '.join(rpath(d) for d in conf)
            + '. 사용자에게 이 사실을 알리고, 어느 드라이브의 내용을 기준으로 할지 확인한 뒤(필요하면 두 내용을 합친 뒤) '
            + f'`"{PY}" -I "{ME}" adopt <드라이브>`를 실행한다.')


def stdin_json():
    try:
        s = sys.stdin.buffer.read().decode('utf-8', 'replace') or '{}'
    except Exception:
        return {}
    try:
        return json.loads(s)
    except Exception:
        try:  # 역슬래시가 하나만 들어간 경로(D:\work)도 읽는다
            return json.loads(re.sub(r'\\(?![\\/"bfnrtu])', r'\\\\', s))
        except Exception:
            return {}


def expand_imports(text, depth=0):
    """규칙 전문을 맥락에 다시 넣을 때 `@절대경로` 한 줄 불러오기를 그 파일 내용으로 펼친다(2026-11-18).
    공통 규칙 파일은 문체 규칙 원본(저장소 ${CLAUDE_PLUGIN_ROOT}/rules/wording.md)을 불러오기만 하므로, 펼치지 않으면
    압축 직후 다시 넣는 규칙에 문체 규칙이 빠진다. 상대 경로·없는 파일·3단계 넘는 중첩은 그대로 둔다."""
    out = []
    for line in text.splitlines():
        m = re.match(r'^@(\S+)\s*$', line)
        if m and depth < 3:
            path = m.group(1).replace('/', os.sep)
            if os.path.isabs(path) and os.path.isfile(path):
                try:
                    with open(path, encoding='utf-8') as f:
                        sub = f.read()
                    out.append(f'[불러온 파일: {path}]')
                    out.append(expand_imports(sub, depth + 1))
                    continue
                except Exception as e:
                    log(f'불러오기 실패 {path}: {e}')
        out.append(line)
    return '\n'.join(out)


def emit(event, ctx, sysmsg=None):
    out = {'hookSpecificOutput': {'hookEventName': event, 'additionalContext': ctx}}
    if sysmsg:
        out['systemMessage'] = sysmsg
    print(json.dumps(out, ensure_ascii=False))


def hook_session():
    data = stdin_json()
    d = drive_of(data.get('cwd') or os.getcwd())
    src = data.get('source') or ''
    c = load()
    try:
        base, upd, conf = sync(c)
    except Exception as e:
        log(f'세션 시작 동기화 오류: {e}')
        base, upd, conf = None, [], []
    # 출력 문체(fluent-korean) 끝의 「법률 문체 규칙」 절을 rules.py에서 다시 만든다(2026-11-19 사용자 지시:
    # 답변이 처음부터 규칙을 지킨 문체로 나오게 하고, 모든 드라이브에 적용). 출력 문체는 세션을 시작할 때
    # 읽히므로 rules.py를 변경하면 그다음 세션부터 반영된다. 실패해도 세션 시작을 막지 않는다.
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stylecheck'))
        import sync_output_style
        changed = sync_output_style.sync()
        if changed:
            log('출력 문체 갱신: ' + ', '.join(changed))
    except Exception as e:
        log(f'출력 문체 갱신 오류: {e}')
    if not d:
        return
    parts, sysmsg = [], []
    if conf:
        parts.append(conflict_text(conf))
        sysmsg.append('공통 규칙 파일이 여러 드라이브에서 서로 다르게 수정되어 동기화를 멈췄습니다.')
    if upd:
        sysmsg.append('공통 규칙 파일 동기화: ' + ', '.join(upd) + ' 사본 갱신')
    st = c['drives'].get(d, 'ask')
    if st == 'on':
        rules = read(rpath(d)) or base
        if rules:
            parts.append(f'[공통 규칙 {rpath(d)} 다시 읽기: {src}]\n'
                         '문서 저장 전과 답변 전에 아래 규칙을 지킨다. 만든 파일은 전달(SendUserFile·Artifact) 직전에 '
                         'stylecheck\\deliver_hook.py가 검사하고, 답변은 끝난 뒤 stylecheck\\stop_hook.py가 검사해 '
                         '_config\\문체검사_기록에 기록만 한다.\n\n'
                         + expand_imports(rules.decode('utf-8', 'replace')))
    elif st != 'off' and src in ('startup', 'clear'):
        ons = ', '.join(x for x, s in sorted(c['drives'].items()) if s == 'on') or '없음'
        if base is not None:
            src_note = f'적용하면 다른 적용 드라이브({ons})의 CLAUDE.md 내용을 {rpath(d)}에 복사한다'
        elif read(rpath(d)) is not None:
            src_note = f'아직 이 PC에 적용 드라이브가 없으므로, 적용하면 지금 있는 {rpath(d)}가 이 PC의 기준 규칙 파일이 된다'
        else:
            src_note = f'아직 이 PC에 적용 드라이브도 {rpath(d)}도 없으므로, 적용하면 이 드라이브에 CLAUDE.md를 만들 때부터 기준으로 삼는다'
        parts.append(
            f'[공통 규칙 적용 여부 확인 필요] 이 세션의 작업 드라이브({d})에는 공통 규칙 파일(각 드라이브 최상위 CLAUDE.md, 현재 적용 드라이브: {ons})이 적용되어 있지 않다. '
            f'사용자의 첫 요청을 처리하기 전에 AskUserQuestion으로 "이 드라이브({d})에도 공통 규칙(CLAUDE.md)을 적용할까요?"라고 묻는다({src_note}. 적용한 드라이브에서는 답변 끝 문체 검사도 동작한다). '
            '선택지는 ① 적용(규칙 파일을 맞추고 앞으로 자동 동기화) ② 이번 세션만 적용 안 함(다음 세션에 다시 물음) ③ 이 드라이브는 앞으로도 적용 안 함 세 가지다. '
            f'①이면 `"{PY}" -I "{ME}" set {d} on`, ③이면 `"{PY}" -I "{ME}" set {d} off`를 실행하고, ②이면 아무것도 실행하지 않는다. '
            '①을 실행하면 출력되는 규칙 전문을 읽고 이 세션의 이후 답변과 문서에 바로 적용한다.')
    if parts:
        emit('SessionStart', '\n\n'.join(parts), ' / '.join(sysmsg) or None)
    elif sysmsg:
        print(json.dumps({'systemMessage': ' / '.join(sysmsg)}, ensure_ascii=False))


def hook_posttool():
    data = stdin_json()
    ti = data.get('tool_input') or {}
    p = ti.get('file_path') or ti.get('path') or ''
    if not p:
        return
    p = os.path.normcase(os.path.normpath(p))
    c = load()
    d = next((x for x, s in c['drives'].items() if s == 'on' and os.path.normcase(os.path.normpath(rpath(x))) == p), None)
    if not d:
        return
    base, upd, conf = sync(c, prefer=d)
    if conf:
        emit('PostToolUse', conflict_text(conf), '공통 규칙 파일 동기화를 멈췄습니다(드라이브별 수정 충돌).')
    elif upd:
        msg = f'공통 규칙 파일: {rpath(d)} 수정 내용을 ' + ', '.join(rpath(x) for x in upd) + '에 반영함(덮어쓴 사본은 백업 폴더에 보관).'
        emit('PostToolUse', msg, msg)


def cmd_set(d, state):
    d = drive_of(d)
    if not d or state not in ('on', 'off', 'ask'):
        print('사용법: set <드라이브> on|off|ask')
        return 2
    c = load()
    if state == 'on':
        if not mounted(d):
            print(f'{d} 드라이브를 찾을 수 없습니다.')
            return 2
        base, upd, conf = sync(c)
        if conf:
            print(conflict_text(conf))
            return 2
        cur = read(rpath(d))
        if base is None:
            # 이 PC에 아직 기준이 없다: 이 드라이브에 있는 CLAUDE.md를 기준으로 삼는다(규칙 내용은 배포하지 않음).
            c['drives'][d] = 'on'
            if cur is not None:
                c['last_hash'] = sha(cur)
                c['updated'] = now()
                save(c)
                log(f'{d} 적용(on), 이 드라이브 파일을 기준으로 삼음')
                print(f'{d} 공통 규칙 적용: 이 PC에 다른 적용 드라이브가 없어 {rpath(d)}를 이 PC의 기준 규칙 파일로 삼았습니다.')
                print('----- 규칙 전문(이 세션에 바로 적용) -----')
                sys.stdout.flush()
                print(expand_imports(cur.decode('utf-8', 'replace')))
            else:
                save(c)
                log(f'{d} 적용(on), 기준 파일 없음')
                print(f'{d} 공통 규칙 적용으로 설정했습니다. 다만 이 PC에는 아직 기준이 될 CLAUDE.md가 없습니다. '
                      f'{rpath(d)}를 만들면 그 내용이 기준이 되고, 이후 적용하는 드라이브에 복사됩니다.')
            return 0
        if cur is not None and sha(cur) != sha(base):
            print('기존 파일을 백업함:', backup(d, cur, 'before_on'))
        if cur is None or sha(cur) != sha(base):
            write(d, base)
        c['drives'][d] = 'on'
        save(c)
        log(f'{d} 적용(on)')
        print(f'{d} 공통 규칙 적용: {rpath(d)}에 사본을 두었고, 앞으로 다른 적용 드라이브와 자동 동기화합니다.')
        print('----- 규칙 전문(이 세션에 바로 적용) -----')
        sys.stdout.flush()
        print(expand_imports(base.decode('utf-8', 'replace')))
    elif state == 'off':
        c['drives'][d] = 'off'
        save(c)
        cur = read(rpath(d))
        # 같은 내용이 다른 적용 드라이브에 남아 있을 때만 이 드라이브 사본을 치운다(기준 내용이 사라지지 않게).
        kept = [x for x, s in c['drives'].items() if s == 'on' and x != d and mounted(x)
                and (read(rpath(x)) or b'') and sha(read(rpath(x))) == c.get('last_hash')]
        if cur is not None and c.get('last_hash') and sha(cur) == c['last_hash'] and kept:
            b = backup(d, cur, 'off_removed')
            os.remove(rpath(d))
            print(f'{d} 적용 안 함으로 설정. 이 드라이브의 사본은 치웠습니다(보관: {b}).')
        elif cur is not None:
            print(f'{d} 적용 안 함으로 설정. {rpath(d)}는 그대로 두었습니다(같은 내용이 다른 적용 드라이브에 없거나, 동기화하지 않은 내용임).')
        else:
            print(f'{d} 적용 안 함으로 설정. 앞으로 묻지 않습니다.')
        log(f'{d} 적용 안 함(off)')
    else:
        c['drives'].pop(d, None)
        save(c)
        print(f'{d} 미정으로 되돌림. 다음 세션부터 다시 묻습니다.')
        log(f'{d} 미정(ask)')
    return 0


def cmd_status():
    c = load()
    drives = sorted(set(c['drives']) | {f'{x}:' for x in 'CDEFGHIJ' if mounted(f'{x}:')})
    print('마지막 동기화:', c.get('updated', '-'))
    for d in drives:
        st = {'on': '적용', 'off': '적용 안 함'}.get(c['drives'].get(d), '미정(세션마다 물음)')
        b = read(rpath(d)) if mounted(d) else None
        same = '-' if b is None else ('동기화됨' if sha(b) == c.get('last_hash') else '내용 다름')
        print(f'  {d} {st:<14} 연결={"예" if mounted(d) else "아니오"}  사본={"있음" if b is not None else "없음"}  {same}')


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        return 0
    cmd = a[0]
    try:
        if cmd == 'hook-session':
            hook_session()
        elif cmd == 'hook-posttool':
            hook_posttool()
        elif cmd == 'set' and len(a) == 3:
            return cmd_set(a[1], a[2])
        elif cmd == 'adopt' and len(a) == 2:
            c = load()
            base, upd, conf = sync(c, prefer=drive_of(a[1]), force=True)
            print('기준:', a[1], '/ 갱신:', ', '.join(upd) or '없음')
        elif cmd == 'sync':
            c = load()
            base, upd, conf = sync(c)
            print(conflict_text(conf) if conf else ('갱신: ' + (', '.join(upd) or '없음(모두 같음)')))
        elif cmd == 'status':
            cmd_status()
        elif cmd == 'active' and len(a) == 2:
            d = drive_of(a[1])
            return 0 if d and load()['drives'].get(d) == 'on' else 1
        else:
            print(__doc__)
            return 2
    except Exception as e:
        log(f'{cmd} 오류: {e}')
        if not cmd.startswith('hook'):
            raise
    return 0


if __name__ == '__main__':
    sys.exit(main())
