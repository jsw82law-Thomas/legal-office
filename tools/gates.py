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
    "bash": [("nlm_gate", "cmd_bash"), ("style_gate", "cmd_bash"), ("source_gate", "cmd_bash"),
             ("summary_gate", "cmd_bash"), ("logic_gate", "cmd_bash")],
    "prompt": [("style_gate", "cmd_prompt")],
    "source": [("nlm_gate", "cmd_source")],
    "log": [("nlm_gate", "cmd_log")],
    "reset": [("style_gate", "cmd_reset")],
}
DENY = '"permissionDecision": "deny"'

# 셸 명령으로 사건 output/에 쓰는 우회 차단(2026-11-19 회귀 시험에서 발견: `cp`로 원고를 output에 복사하면
# Write·Edit에 걸린 게이트를 거치지 않았다. 시험 G0-7~G0-11). 한글·워드 생성 명령(HWPX_GEN)은 각 게이트가 따로 본다.
OUT_DIR = re.compile(r"/cases/[^/]+/output(?:/|$)", re.IGNORECASE)
COPY_VERBS = {"cp", "mv", "copy", "move", "xcopy", "robocopy", "copy-item", "move-item", "cpi", "mi", "install", "rsync"}
WRITE_VERBS = {"set-content", "add-content", "out-file", "tee", "tee-object", "new-item", "sc", "ac"}
TOKEN = re.compile(r'"([^"]*)"|\'([^\']*)\'|(\S+)')
SEG = re.compile(r"&&|\|\||[;|\n]")
REDIRECT = re.compile(r"(?<![0-9&<>=-])>{1,2}\s*(\"[^\"]+\"|'[^']+'|[^\s;&|]+)")
PY_WRITE = re.compile(r"shutil\.(?:copy|move)|write_text|write_bytes|open\([^)]*['\"][wa]")
PATHLIKE = re.compile(r"[^\s\"'(),=]*output[\\/][^\s\"'(),]*")


def _is_output(tok, cwd):
    t = (tok or "").strip().strip("\"'")
    if not t or t.startswith("-") or t.startswith("$"):
        return False
    t = os.path.expanduser(t)
    p = os.path.abspath(os.path.join(cwd, t) if cwd else t).replace("\\", "/")
    return bool(OUT_DIR.search(p))


def output_write_target(cmd, cwd):
    """명령이 사건 output/에 파일을 쓰면 그 대상 경로를, 아니면 None을 돌려준다. 읽기·다른 곳으로 복사는 막지 않는다."""
    for m in REDIRECT.finditer(cmd):
        if _is_output(m.group(1), cwd):
            return m.group(1)
    for seg in SEG.split(cmd):
        toks = [a or b or c for a, b, c in TOKEN.findall(seg)]
        if toks and toks[0].lower() == "sudo":
            toks = toks[1:]
        if not toks:
            continue
        verb, args = toks[0].lower(), toks[1:]
        named = {}
        for i, a in enumerate(args[:-1]):
            if a.startswith("-"):
                named[a.lower()] = args[i + 1]
        pos = [a for i, a in enumerate(args) if not a.startswith("-") and not (i and args[i - 1].lower() in named)]
        if verb in COPY_VERBS:
            dest = named.get("-destination") or named.get("-dest") or (pos[-1] if pos else None)
            if dest and _is_output(dest, cwd):
                return dest
        elif verb in WRITE_VERBS:
            dest = named.get("-path") or named.get("-filepath") or named.get("-literalpath") or (pos[0] if pos else None)
            if dest and _is_output(dest, cwd):
                return dest
    if PY_WRITE.search(cmd):
        for p in PATHLIKE.findall(cmd):
            if _is_output(p, cwd):
                return p
    return None


def output_write_deny(target):
    reason = ("[게이트 실행 창구] 사건 output/에는 셸 명령(복사·이동·리디렉션·파일 쓰기)으로 파일을 쓰지 않는다: %s. "
              "원고는 Write 도구로 output/에 저장해 문체·원본 대조·자료 확인·요지 대조·논리 점검 게이트를 거치게 하고, "
              "한글·워드 파일은 생성 도구로 만든다. output/의 파일을 읽거나 다른 곳으로 복사하는 명령은 막지 않는다." % target)
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": reason}}, ensure_ascii=False)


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
    if mode == "bash":
        cmd = ((data or {}).get("tool_input") or {}).get("command") or ""
        if not HWPX_GEN.search(cmd):
            try:
                target = output_write_target(cmd, (data or {}).get("cwd") or "")
            except Exception as e:  # 판별 오류로 무관한 명령이 막히지 않게 한다
                sys.stderr.write("output 쓰기 판별 오류: %r\n" % e)
                target = None
            if target:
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
