# -*- coding: utf-8 -*-
"""문체 검사 기록(2026-11-19 사용자 지시: "그 기록을 확인하기 쉬운 곳에 저장해줘야겠네").

답변 사후 검사(stop_hook.py, 차단 없이 기록만)와 파일 전달 전 검사(deliver_hook.py)가 걸린 표현을
PC별 마크다운 표 한 파일에 추가한다. 출력 문체의 「법률 문체 규칙」 절이 실제로 지켜지는지 확인하고,
자주 걸리는 낱말의 대체어 안내(rules.py GUIDE)를 보강하는 자료로 쓴다.

- 위치: 저장소 안이면 `_config/문체검사_기록/<PC 이름>.md`. git으로 모든 PC의 기록을 함께 볼 수 있고,
  PC마다 파일을 나눠 병합 충돌을 막는다.
- 저장소가 없는 배포본 PC: `~\\.claude\\rules_sync\\stylecheck_state\\문체검사_기록.md`
"""
import datetime, os, platform, re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_CONFIG = os.path.normpath(os.path.join(HERE, '..', '..', '..', '_config'))
STATE = os.path.join(os.path.expanduser('~'), '.claude', 'rules_sync', 'stylecheck_state')


def pc_name():
    return re.sub(r'[^\w.-]', '_', os.environ.get('COMPUTERNAME') or platform.node() or 'PC')


def record_path():
    if os.environ.get('STYLECHECK_RECORD'):  # 시험용 경로
        return os.environ['STYLECHECK_RECORD']
    if os.path.isdir(REPO_CONFIG) and os.path.isfile(os.path.join(REPO_CONFIG, 'SYNC_PLAN.md')):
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
    """rows: [(구분, 규칙 이름, 문맥)]. 기록한 파일 경로를 돌려준다. 실패해도 예외를 내지 않는다."""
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
                # 규칙 이름과 걸린 표현은 「」 안에 넣는다. 둘 다 금지 낱말을 담고 있어, 이 기록 파일을 전달할 때
                # 파일 전달 전 검사가 다시 잡지 않게 하기 위해서다
                rule = cell(re.sub(r'^[^:]+:\s*', '', rule)).replace('「', '‘').replace('」', '’')
                ctx = cell(ctx).replace('「', '‘').replace('」', '’')
                f.write(f'| {now} | {cell(kind)} | {cell(cwd)} | 「{rule}」 | 「…{ctx}…」 |\n')
        return p
    except Exception:
        return None
