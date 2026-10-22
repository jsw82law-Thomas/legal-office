# -*- coding: utf-8 -*-
"""게이트 훅 다섯 개(style·source·nlm·summary·logic)가 함께 쓰는 것 (2026-10-22).

- setup_io(): stdout·stdin을 UTF-8로 한 번만 감싼다(디스패처가 여러 모듈을 불러도 겹겹이 감싸지 않게).
- HWPX_GEN: 한글·워드 파일을 만드는 명령 이름. 네 게이트(style·nlm·summary·logic)가 같은 목록을 본다
  (전에는 게이트마다 달라 문체 재측정 게이트가 hwp_from_html 경로에 걸리지 않았다).
- load_hook_input(): 훅 stdin JSON. 디스패처가 한 번 읽어 넘겨 주면 그것을 쓴다.
- hook_session_id(): 훅 입력의 session_id, 없으면 Bash 도구 환경의 CLAUDE_CODE_SESSION_ID.
- project_root(): CLAUDE_PROJECT_DIR, 없으면 이 파일 기준(${CLAUDE_PLUGIN_ROOT}/tools/의 두 단계 위).
- self_path(): 안내문에 적을 스크립트 경로(플러그인이면 ${CLAUDE_PLUGIN_ROOT}/tools/, 아니면 프로젝트 ${CLAUDE_PLUGIN_ROOT}/tools/).
- case_dirs_in_command(): 명령 문자열과 cwd에서 cases/<사건> 폴더를 찾는다.
"""
import io
import json
import os
import re
import sys

HWPX_GEN = re.compile(
    r"hwp_from_html|md_to_lbox_html|gen_\w*hwpx|insert_captures|repack|patch_hwpx_text|build_docx|md_to_hwpx")


def setup_io():
    if not getattr(sys.stdout, "_gate_wrapped", False):
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
            sys.stdout._gate_wrapped = True
        except Exception:
            pass
    if not getattr(sys.stdin, "_gate_wrapped", False):
        try:
            sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")
            sys.stdin._gate_wrapped = True
        except Exception:
            pass
    if not getattr(sys.stderr, "_gate_wrapped", False):
        try:
            sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
            sys.stderr._gate_wrapped = True
        except Exception:
            pass


def load_hook_input(data=None):
    if data is not None:
        return data
    try:
        return json.load(sys.stdin)
    except Exception:
        return {}


def hook_session_id(data=None):
    sid = (data or {}).get("session_id") if isinstance(data, dict) else None
    return (sid or os.environ.get("CLAUDE_CODE_SESSION_ID") or "").strip()


def project_root():
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env and os.path.isdir(env):
        return os.path.abspath(env)
    return os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


def self_path(name):
    plugin = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if plugin:
        return os.path.join(plugin, "tools", name).replace("\\", "/")
    return os.path.join(project_root(), "_system", "tools", name).replace("\\", "/")


def _norm_drive(p):
    # Git Bash 경로(/e/<폴더>/...)를 Windows 경로로
    m = re.match(r"^/([a-zA-Z])/(.*)$", p)
    if m:
        return m.group(1).upper() + ":/" + m.group(2)
    return p


def case_dirs_in_command(cmd, cwd=""):
    """명령·cwd에 적힌 cases/<사건> 폴더(실제 있는 것만)를 돌려준다."""
    out = set()
    for blob in (cmd or "", cwd or ""):
        for m in re.finditer(r"([A-Za-z]:)?[/\\][^\"'\n]*?[/\\]cases[/\\][^/\\\"'\n]+", blob.replace("\\", "/")):
            c = _norm_drive(m.group(0)).rstrip("/")
            if os.path.isdir(c):
                out.add(os.path.abspath(c).replace("\\", "/"))
    # 상대 경로(cases/사건명)는 프로젝트 루트 기준
    root = project_root()
    for m in re.finditer(r"(?<![\w/\\])cases[/\\]([^/\\\"'\s]+)", cmd or ""):
        c = os.path.join(root, "cases", m.group(1))
        if os.path.isdir(c):
            out.add(os.path.abspath(c).replace("\\", "/"))
    return out
