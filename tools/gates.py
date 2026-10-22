# -*- coding: utf-8 -*-
"""게이트 훅 디스패처 (2026-10-22).

훅 설정(.claude/settings.json)이 이 파일 하나를 부르고, 이 파일이 다섯 게이트 모듈을 한 프로세스 안에서
차례로 부른다. 전에는 Write·Edit마다 파이썬 프로세스 5개, Bash마다 4개를 따로 띄워 호출마다 약 1초가 들었다.
동작은 그대로다: 각 게이트가 차단(permissionDecision deny)을 내면 그 JSON을 그대로 출력하고 멈춘다
(Claude Code는 가장 제한적인 결정을 따르므로 첫 차단으로 충분하다). 지시문(additionalContext)·기록은 모두 출력한다.

    py gates.py write|bash|prompt|source|log|reset   (stdin: 훅 JSON)

게이트 하나가 예외로 죽어도 나머지는 돈다(비차단, stderr에 흔적). 개별 게이트의 명령(answer·measure·check·
extract·record·waive)은 전처럼 각 스크립트를 직접 부른다.
"""
import contextlib
import importlib
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_common import setup_io, load_hook_input  # noqa: E402

setup_io()

ORDER = {
    "write": [("style_gate", "cmd_write"), ("source_gate", "cmd_write"), ("nlm_gate", "cmd_write"),
              ("summary_gate", "cmd_write"), ("logic_gate", "cmd_write")],
    "bash": [("nlm_gate", "cmd_bash"), ("style_gate", "cmd_bash"), ("summary_gate", "cmd_bash"),
             ("logic_gate", "cmd_bash")],
    "prompt": [("style_gate", "cmd_prompt")],
    "source": [("nlm_gate", "cmd_source")],
    "log": [("nlm_gate", "cmd_log")],
    "reset": [("style_gate", "cmd_reset")],
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ORDER:
        sys.stderr.write("usage: gates.py " + "|".join(ORDER) + "\n")
        return 0
    data = load_hook_input()
    for mod_name, fn_name in ORDER[sys.argv[1]]:
        buf = io.StringIO()
        try:
            mod = importlib.import_module(mod_name)
            fn = getattr(mod, fn_name)
            with contextlib.redirect_stdout(buf):
                try:
                    fn(data)
                except SystemExit:
                    pass
        except Exception as e:  # 한 게이트의 오류로 작업 전체가 멈추지 않게 하되 흔적은 남긴다
            sys.stderr.write("%s.%s error: %r\n" % (mod_name, fn_name, e))
        out = buf.getvalue().strip()
        if out:
            sys.stdout.write(out + "\n")
            sys.stdout.flush()
            if '"permissionDecision": "deny"' in out:
                break
    return 0


if __name__ == "__main__":
    sys.exit(main())
