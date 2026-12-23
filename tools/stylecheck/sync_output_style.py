import os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from rules import RULES, GUIDE

REPO_STYLE = os.path.normpath(os.path.join(HERE, '..', '..', '..', '_config', 'output-styles', 'fluent-korean.md'))
USER_STYLE = os.path.join(os.path.expanduser('~'), '.claude', 'output-styles', 'fluent-korean.md')
START = '<!-- 법률 문체 규칙 시작: ${CLAUDE_PLUGIN_ROOT}/tools/stylecheck/sync_output_style.py가 rules.py에서 자동 생성. 손으로 수정하지 않는다 -->'
END = '<!-- 법률 문체 규칙 끝 -->'


def section() -> str:
    lines = [START, '', '## 법률 문체 규칙 (모든 답변·문서 공통)', '',
             '아래 낱말 규칙은 답변과 문서를 쓰는 처음부터 지킨다. 다 쓴 뒤에 고르는 것이 아니라 처음 문장을 만들 때부터 '
             '이 낱말을 쓰지 않는다. 전문과 예문은 `${CLAUDE_PLUGIN_ROOT}/rules/wording.md`에 있다.', '']
    for name, _ in RULES:
        lines.append('- ' + GUIDE.get(name, re.sub(r'^[^:]+:\s*', '', name)))
    lines += ['', '- 인용 「…」 안의 원문은 정정하지 않는다.',
              '- 답변을 출력하기 전에 위 낱말이 초안에 없는지 확인하고, 있으면 고른 대체어로 다시 쓴 뒤 출력한다.', '', END]
    return '\n'.join(lines)


def apply(path: str, sec: str) -> bool:
    if not os.path.isfile(path):
        return False
    t = open(path, encoding='utf-8').read()
    found = list(re.finditer(r'<!-- 법률 문체 규칙 시작.*?' + re.escape(END), t, re.S))
    if found:
        new = t[:found[0].start()] + sec
        for a, b in zip(found, found[1:]):
            new += t[a.end():b.start()].rstrip()
        new += t[found[-1].end():]
    else:
        new = t.rstrip('\n') + '\n\n\n' + sec + '\n'
    if new != t:
        open(path, 'w', encoding='utf-8', newline='\n').write(new)
        return True
    return False


def sync() -> list:
    sec = section()
    return [p for p in (REPO_STYLE, USER_STYLE) if apply(p, sec)]


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    changed = sync()
    print('갱신: ' + (', '.join(changed) if changed else '없음(이미 최신)'))
