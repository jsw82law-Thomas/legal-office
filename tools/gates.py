# -*- coding: utf-8 -*-
"""게이트 훅 디스패처 (2026-10-22).

훅 설정(.claude/settings.json)이 이 파일 하나를 부르고, 이 파일이 다섯 게이트 모듈을 한 프로세스 안에서
차례로 부른다. 전에는 Write·Edit마다 파이썬 프로세스 5개, Bash마다 4개를 따로 띄워 호출마다 약 1초가 들었다.
동작은 그대로다: 각 게이트가 차단(permissionDecision deny)을 내면 그 JSON을 그대로 출력하고 멈춘다
(Claude Code는 가장 제한적인 결정을 따르므로 첫 차단으로 충분하다). 지시문(additionalContext)·기록은 모두 출력한다.

    py gates.py write|bash|prompt|source|log|reset   (stdin: 훅 JSON)

게이트 오류 처리(2026-11-19 변경):
- 게이트가 검사하는 작업(사건 폴더 workspace·output 쓰기, 사건 폴더의 한글·워드 생성 명령)에서 게이트 하나가
  예외로 멈추면 그 작업을 차단하고 오류 내용을 보여 준다. 전에는 stderr에만 흔적을 남기고 통과시켜, 검사가
  누락된 서면이 저장될 수 있었다(시험 G0-1: 요지 대조 표 파일이 깨지자 요지 대조 없이 output 저장이 허용됨).
- 그 밖의 작업(사건 폴더 밖, 세션 시작, 사용자 메시지, NotebookLM 기록)에서는 지금처럼 stderr에 남기고 진행한다.
  무관한 오류로 작업이 막히지 않게 하기 위해서다(2026-11-19 개편안 토론 합의).
- 시험: `py ${CLAUDE_PLUGIN_ROOT}/tools/tests/test_gates.py`. 환경변수 GATES_TEST_RAISE=<게이트 모듈 이름>이면 그 게이트에서
  시험용 오류를 일으킨다(시험 파일만 쓴다).

개별 게이트의 명령(answer·measure·check·extract·record·waive)은 전처럼 각 스크립트를 직접 부른다.
"""
import contextlib
import importlib
import io
import json
import os
import re
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_common import setup_io, load_hook_input, HWPX_GEN, case_dirs_in_command  # noqa: E402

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
DENY = '"permissionDecision": "deny"'


def in_scope(mode, data):
    """게이트가 검사하는 작업인가: 사건 폴더 workspace·output 쓰기, 사건 폴더가 드러난 한글·워드 생성 명령."""
    ti = (data or {}).get("tool_input") or {}
    if mode == "write":
        p = (ti.get("file_path") or "").replace("\\", "/")
        return bool(re.search(r"/cases/[^/]+/(workspace|output)/", p, re.IGNORECASE))
    if mode == "bash":
        cmd = ti.get("command") or ""
        return bool(HWPX_GEN.search(cmd)) and bool(case_dirs_in_command(cmd, (data or {}).get("cwd") or ""))
    return False


def error_deny(mod_name, fn_name, err):
    reason = ("[게이트 실행 창구] 게이트 %s(%s)가 오류로 멈춰 검사를 마치지 못했으므로 이 작업을 막는다. "
              "오류: %s. 오류 원인(깨진 기록 파일, 형식이 다른 표 등)을 확인해 바로잡은 뒤 다시 시도한다."
              % (mod_name, fn_name, err))
    test = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests", "test_gates.py")
    if os.path.isfile(test):  # 저장소에만 있다(배포본에는 시험 파일을 넣지 않음)
        reason += " 게이트 코드를 고쳤으면 `py %s`로 차단 사례를 다시 확인한다." % test.replace("\\", "/")
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": reason}}, ensure_ascii=False)


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ORDER:
        sys.stderr.write("usage: gates.py " + "|".join(ORDER) + "\n")
        return 0
    mode = sys.argv[1]
    data = load_hook_input()
    for mod_name, fn_name in ORDER[mode]:
        buf = io.StringIO()
        failed = None
        try:
            if os.environ.get("GATES_TEST_RAISE") == mod_name:
                raise RuntimeError("시험용 오류(GATES_TEST_RAISE)")
            mod = importlib.import_module(mod_name)
            fn = getattr(mod, fn_name)
            with contextlib.redirect_stdout(buf):
                try:
                    fn(data)
                except SystemExit:
                    pass
        except Exception as e:
            failed = ("%r" % e)[:300]
            sys.stderr.write("%s.%s error: %s\n%s" % (mod_name, fn_name, failed, traceback.format_exc()[-1500:]))
        out = buf.getvalue().strip()
        if failed and in_scope(mode, data) and DENY not in out:
            sys.stdout.write(error_deny(mod_name, fn_name, failed) + "\n")
            sys.stdout.flush()
            break
        if out:
            sys.stdout.write(out + "\n")
            sys.stdout.flush()
            if DENY in out:
                break
    return 0


if __name__ == "__main__":
    sys.exit(main())
