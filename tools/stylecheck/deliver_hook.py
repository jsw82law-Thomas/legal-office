# -*- coding: utf-8 -*-
"""PreToolUse 훅: 만든 파일을 사용자에게 전달(SendUserFile)하거나 게시(Artifact)하기 직전에 문체 규칙을 검사한다.

계기(2026-11-19): 옛 Stop 훅은 답변이 끝날 때마다 드라이브 전체에서 새 hwpx를 찾아 검사하였다. 사용자는
"답변을 할 때마다 모든 파일에 대해 검증할 필요는 없고, 내가 당신에게 작성을 요청해서 당신이 생성을 했다면,
그 파일을 최종적으로 확정하기 전에 문체 검사를 하면 되는 것"이라고 지시하였다. 그래서 파일을 확정해 넘기는
전달 도구 호출 직전에만 검사한다.

- 대상: hwpx·md·txt·html(stylecheck.check_file). 작업 폴더(cwd)의 드라이브가 공통 규칙 적용 드라이브
  (~\\.claude\\rules_sync\\config.json에서 on)일 때만 검사한다.
- 위반이 있으면 도구 호출을 거부하고 위반 목록을 돌려준다. 파일을 정정해 저장한 뒤 다시 전달한다.
- 거부했던 파일을 내용 그대로(같은 해시) 다시 전달하면 거부하지 않고 사용자 화면에 경고만 남긴다.
  사용자가 작성한 원본이나 증거 사본처럼 정정할 수 없는 파일 때문에 전달이 막히지 않게 하기 위해서다.
- 기록: 거부한 위반은 record.py(저장소 `_config/문체검사_기록/<PC 이름>.md`)에 답변 검사 기록과 함께 남긴다.
"""
import hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from stylecheck import check_file, SUPPORTED  # noqa: E402
import record  # noqa: E402

RULES_HOME = os.path.join(os.path.expanduser('~'), '.claude', 'rules_sync')
STATE = os.path.join(RULES_HOME, 'stylecheck_state')
DENIED = os.path.join(STATE, 'deliver_denied.json')


def rules_active(drive):
    try:
        cfg = json.load(open(os.path.join(RULES_HOME, 'config.json'), encoding='utf-8'))
    except Exception:
        return False
    return cfg.get('drives', {}).get(drive) == 'on'


def norm(p, cwd):
    p = str(p).strip()
    m = re.match(r'^/([a-zA-Z])/(.*)$', p)  # Git Bash 경로(/e/...)
    if m:
        p = m.group(1).upper() + ':/' + m.group(2)
    if not os.path.isabs(p):
        p = os.path.join(cwd, p)
    return os.path.normpath(p)


def targets(tool, inp):
    out = []
    if isinstance(inp.get('files'), list):
        out += [x for x in inp['files'] if isinstance(x, str)]
    if isinstance(inp.get('file_paths'), list):
        out += [x for x in inp['file_paths'] if isinstance(x, str)]
    if isinstance(inp.get('file_path'), str):
        out.append(inp['file_path'])
    return out


def sha(path):
    h = hashlib.sha1()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    tool = data.get('tool_name') or ''
    inp = data.get('tool_input') or {}
    if tool == 'Artifact' and inp.get('action') not in (None, 'publish'):
        return
    cwd = (data.get('cwd') or os.getcwd()).replace('/', '\\')
    if not rules_active(cwd[:2].upper()):
        return
    files = [norm(p, cwd) for p in targets(tool, inp)]
    files = [p for p in files if os.path.splitext(p)[1].lower() in SUPPORTED and os.path.isfile(p)]
    if not files:
        return
    try:
        denied = json.load(open(DENIED, encoding='utf-8'))
    except Exception:
        denied = {}
    problems, passed_again, new_denied, rows = [], [], {}, []
    for p in files:
        try:
            h = sha(p)
        except Exception:
            continue
        try:
            hits = check_file(p) or []
        except Exception as e:
            hits = [('검사 실패', f'파일을 열 수 없음: {e}')]
        if not hits:
            continue
        name = os.path.basename(p)
        if denied.get(p) == h:
            passed_again.append(f'{name} {len(hits)}건')
            rows += [(f'파일 재전달(경고만): {name}', rule, ctx) for rule, ctx in hits]
            continue
        new_denied[p] = h
        rows += [(f'파일 전달 거부: {name}', rule, ctx) for rule, ctx in hits]
        problems += [f'[{name}] [{rule}] …{ctx}…' for rule, ctx in hits[:30]]
        if len(hits) > 30:
            problems.append(f'[{name}] … 외 {len(hits) - 30}건')
    record.append(rows, cwd)
    os.makedirs(STATE, exist_ok=True)
    if new_denied:
        denied.update(new_denied)
        json.dump(denied, open(DENIED, 'w', encoding='utf-8'), ensure_ascii=False)
    if problems:
        reason = ('파일 전달 전 문체 검사(공통 규칙 ${CLAUDE_PLUGIN_ROOT}/rules/wording.md)에서 위반이 발견되어 전달을 멈췄습니다. '
                  '파일의 해당 표현을 정정해 저장한 뒤 다시 전달하십시오. 인용 「…」 안의 원문은 검사하지 않습니다. '
                  '사용자가 작성한 원본이나 증거 사본처럼 정정할 수 없는 파일이면 그 사실을 답변에 밝히고 그대로 다시 '
                  '전달하십시오(같은 내용이면 경고만 남고 전달됩니다).\n' + '\n'.join(problems))
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                                 'permissionDecisionReason': reason}}, ensure_ascii=False))
    elif passed_again:
        print(json.dumps({'systemMessage': '문체 위반이 남은 파일을 그대로 전달합니다: ' + ', '.join(passed_again)},
                         ensure_ascii=False))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
