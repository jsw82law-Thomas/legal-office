import datetime, os, platform, re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_CONFIG = os.path.normpath(os.path.join(HERE, '..', '..', '..', '_config'))
STATE = os.path.join(os.path.expanduser('~'), '.claude', 'rules_sync', 'stylecheck_state')


def pc_name():
    return re.sub(r'[^\w.-]', '_', os.environ.get('COMPUTERNAME') or platform.node() or 'PC')


def record_path():
    if os.environ.get('STYLECHECK_RECORD'):
        return os.environ['STYLECHECK_RECORD']
    if os.path.isdir(REPO_CONFIG) and os.path.isfile(os.path.join(REPO_CONFIG, 'skill_list.md')):
        return os.path.join(REPO_CONFIG, '문체검사_기록', pc_name() + '.md')
    return os.path.join(STATE, '문체검사_기록.md')


def header():
    return (f'# 문체 검사 기록 ({pc_name()})\n\n'
            '출력 문체(fluent-korean)의 「법률 문체 규칙」 절이 실제로 지켜지는지 확인하는 기록이다. '
            '답변은 끝난 뒤 검사해 걸린 표현만 기록하고 차단하지 않는다(H3). '
            '만든 파일은 전달 직전에 검사해 위반이 있으면 전달을 멈추고 여기에 기록한다(H7). '
            '자주 걸리는 낱말은 `${CLAUDE_PLUGIN_ROOT}/tools/stylecheck/rules.py`의 GUIDE 안내를 보강한다. '
            '이 파일은 훅이 자동으로 추가하며, 「걸린 표현」 칸에는 앞뒤 문맥이 함께 기재된다.\n\n'
            '| 일시 | 구분 | 작업 폴더 | 규칙 | 걸린 표현 |\n|---|---|---|---|---|\n')


def cell(s):
    return re.sub(r'\s+', ' ', str(s)).replace('|', '\\|').strip()


def append(rows, cwd):
    if not rows:
        return None
    p = record_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        new = not os.path.isfile(p)
        now = f'{datetime.datetime.now():%Y-%m-%d %H:%M}'
        with open(p, 'a', encoding='utf-8', newline='\n') as f:
            if new:
                f.write(header())
            for kind, rule, ctx in rows:
                rule = cell(re.sub(r'^[^:]+:\s*', '', rule)).replace('「', '‘').replace('」', '’')
                ctx = cell(ctx).replace('「', '‘').replace('」', '’')
                f.write(f'| {now} | {cell(kind)} | {cell(cwd)} | 「{rule}」 | 「…{ctx}…」 |\n')
        return p
    except Exception:
        return None
