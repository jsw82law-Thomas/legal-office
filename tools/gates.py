import contextlib
import importlib
import io
import json
import os
import re
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_common import (setup_io, load_hook_input, HWPX_GEN, case_dirs_in_command, resolve_path,
                         shell_write_targets)

setup_io()

ORDER = {
    "write": [("style_gate", "cmd_write"), ("rule_stage", "cmd_write"), ("source_gate", "cmd_write"), ("nlm_gate", "cmd_write"),
              ("summary_gate", "cmd_write"), ("logic_gate", "cmd_write")],
    "bash": [("nlm_gate", "cmd_bash"), ("style_gate", "cmd_bash"), ("source_gate", "cmd_bash"),
             ("summary_gate", "cmd_bash"), ("logic_gate", "cmd_bash"), ("rule_stage", "cmd_bash")],
    "prompt": [("style_gate", "cmd_prompt")],
    "source": [("nlm_gate", "cmd_source")],
    "log": [("nlm_gate", "cmd_log")],
    "reset": [("style_gate", "cmd_reset"), ("rule_stage", "cmd_reset")],
    "compact": [("rule_stage", "cmd_compact")],
}
DENY = '"permissionDecision": "deny"'

OUT_DIR = re.compile(r"/cases/[^/]+/output(?:/|$)", re.IGNORECASE)
PY_WRITE = re.compile(r"shutil\.(?:copy|move)|write_text|write_bytes|open\([^)]*['\"][wa]")
PATHLIKE = re.compile(r"[^\s\"'(),=]*output[\\/][^\s\"'(),]*")


def _is_output(path):
    return bool(OUT_DIR.search(path.replace("\\", "/")))


def output_write_target(cmd, cwd):
    for p in shell_write_targets(cmd, cwd):
        if _is_output(p):
            return p
    if PY_WRITE.search(cmd):
        for p in PATHLIKE.findall(cmd):
            if _is_output(resolve_path(p, cwd)):
                return p
    return None


def output_write_deny(target):
    reason = ("[게이트 실행 창구] 사건 output/에는 셸 명령(복사·이동·리디렉션·파일 쓰기)으로 파일을 쓰지 않는다: %s. "
              "원고는 Write 도구로 output/에 저장해 문체·단계 규칙·원본 대조·자료 확인·요지 대조·논리 점검 게이트를 거치게 하고, "
              "한글·워드 파일은 생성 도구로 만든다. output/의 파일을 읽거나 다른 곳으로 복사하는 명령은 막지 않는다." % target)
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": reason}}, ensure_ascii=False)


def in_scope(mode, data):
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
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": reason}}, ensure_ascii=False)


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ORDER:
        sys.stderr.write("usage: gates.py " + "|".join(ORDER) + "\n")
        return 0
    mode = sys.argv[1]
    data = load_hook_input()
    if mode == "write":
        ti = (data or {}).get("tool_input")
        if isinstance(ti, dict) and ti.get("file_path"):
            ti["file_path"] = resolve_path(ti["file_path"], data.get("cwd") or "")
    if mode == "bash":
        cmd = ((data or {}).get("tool_input") or {}).get("command") or ""
        try:
            target = output_write_target(cmd, (data or {}).get("cwd") or "")
        except Exception as e:
            sys.stderr.write("output 쓰기 판별 오류: %r\n" % e)
            target = None
        if target and (not HWPX_GEN.search(cmd) or target.lower().endswith(".md")):
            sys.stdout.write(output_write_deny(target) + "\n")
            sys.stdout.flush()
            return 0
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
