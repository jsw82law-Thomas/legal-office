# -*- coding: utf-8 -*-
"""Claude Code Stop 훅: 답변이 끝날 때마다 이번 턴의 마지막 답변 글(인용·코드 제외)을 문체 규칙으로 검사해
걸린 표현을 기록한다. 답변 종료를 막지 않는다.
작업 폴더(cwd)의 드라이브가 공통 규칙 적용 드라이브(~\\.claude\\rules_sync\\config.json에서 on)가 아니면 아무것도 하지 않는다.
기록 위치는 record.py(저장소 `_config/문체검사_기록/<PC 이름>.md`).

2026-11-19 변경(사용자 지시):
- 답변마다 드라이브 전체에서 새 hwpx를 찾아 검사하던 기능과, hwpx를 저장한 턴에 CLAUDE.md를 읽었는지 보던
  절차 검사를 삭제하였다. 사용자 지시: "답변을 할 때마다 모든 파일에 대해 검증할 필요는 없고, 내가 당신에게
  작성을 요청해서 당신이 생성을 했다면, 그 파일을 최종적으로 확정하기 전에 문체 검사를 하면 되는 것".
  만든 파일은 전달 직전에 deliver_hook.py(PreToolUse SendUserFile·Artifact)가 검사한다.
- 답변 문체는 출력 문체(fluent-korean)의 「법률 문체 규칙」 절(sync_output_style.py가 rules.py에서 생성)로
  처음부터 지키게 하였다. 위반이 있을 때 답변 종료를 막으면 정정 답변이 한 번 더 출력되므로 차단을 없애고,
  규칙이 지켜지는지 확인할 기록만 남긴다. 사용자 지시: "그 기록을 확인하기 쉬운 곳에 저장해줘야겠네"."""
import os, sys, json, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from rules import check_text  # noqa: E402
import record  # noqa: E402

RULES_HOME = os.path.join(os.path.expanduser('~'), '.claude', 'rules_sync')
RULES_CFG = os.path.join(RULES_HOME, 'config.json')


def rules_active(drive):
    # 공통 규칙 적용 드라이브인지(설정 파일이 없으면 적용하지 않음)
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
    # 사용자가 직접 입력한 메시지만 턴의 시작으로 본다(요약·훅 피드백·작업 알림 제외)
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
