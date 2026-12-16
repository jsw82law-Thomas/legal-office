# -*- coding: utf-8 -*-
"""게이트 훅 다섯 개(style·source·nlm·summary·logic)가 함께 쓰는 것 (2026-10-22).

- setup_io(): stdout·stdin을 UTF-8로 한 번만 감싼다(디스패처가 여러 모듈을 불러도 겹겹이 감싸지 않게).
- HWPX_GEN: 한글·워드 파일을 만드는 명령 이름. 네 게이트(style·nlm·summary·logic)가 같은 목록을 본다
  (전에는 게이트마다 달라 문체 재측정 게이트가 hwp_from_html 경로에 걸리지 않았다).
- load_hook_input(): 훅 stdin JSON. 디스패처가 한 번 읽어 넘겨 주면 그것을 쓴다.
- hook_session_id(): 훅 입력의 session_id, 없으면 Bash 도구 환경의 CLAUDE_CODE_SESSION_ID.
- project_root(): CLAUDE_PROJECT_DIR, 없으면 이 파일 기준(${CLAUDE_PLUGIN_ROOT}/tools/의 두 단계 위).
- main_checkout(): git worktree 폴더를 본 저장소 폴더로 맞춘다(git에 올리지 않는 기록·자료의 위치를 정할 때).
- self_path(): 안내문에 적을 스크립트 경로(플러그인이면 ${CLAUDE_PLUGIN_ROOT}/tools/, 아니면 프로젝트 ${CLAUDE_PLUGIN_ROOT}/tools/).
- case_dirs_in_command(): 명령 문자열과 cwd에서 cases/<사건> 폴더를 찾는다.
"""
import glob
import hashlib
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


def main_checkout(root):
    """root가 git worktree이면 본 저장소 폴더를, 아니면 root를 그대로 돌려준다(2026-12-11).

    Claude 앱의 worktree 세션은 훅에 CLAUDE_PROJECT_DIR로 본 저장소를 넘기지만, Bash 도구에는 이 변수가 없고
    작업 폴더가 worktree다. 그래서 Bash에서 실행한 style_gate answer는 worktree 경로로, 훅은 본 저장소 경로로
    기록 파일 이름을 만들어 답을 기록해도 쓰기가 막혔다. git에 올리지 않는 것(문체 답 기록, cases/, .meka-venv)은
    본 저장소에만 있으므로 그 위치를 정할 때 이 함수로 맞춘다.
    worktree의 .git은 'gitdir: <본 저장소>/.git/worktrees/<이름>' 한 줄짜리 파일이고 그 폴더의 commondir이
    본 저장소 .git을 가리킨다. commondir이 없는 .git 파일(서브모듈)은 worktree가 아니므로 그대로 둔다."""
    try:
        with open(os.path.join(root, ".git"), encoding="utf-8") as f:
            line = f.read().strip()
        if not line.startswith("gitdir:"):
            return root
        gitdir = line[len("gitdir:"):].strip()
        if not os.path.isabs(gitdir):
            gitdir = os.path.join(root, gitdir)
        with open(os.path.join(gitdir, "commondir"), encoding="utf-8") as f:
            common = f.read().strip()
        if not os.path.isabs(common):
            common = os.path.join(gitdir, common)
        common = os.path.normpath(common)
        main = os.path.dirname(common)
        if os.path.basename(common).lower() == ".git" and os.path.isdir(main):
            return os.path.abspath(main)
    except (OSError, UnicodeDecodeError):
        pass
    return root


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


# ---------------- 원고 해시 기록(원본 대조 04b·요지 대조 04c 공통, 2026-11-19) ----------------
# 이유: 대조 표가 사건당 파일 하나라, 원고A를 대조한 표를 고치지 않은 채 원고B의 해시를 기록해도 통과했다
# (시험 G3-6·G4-5). 기록 줄에 그때의 「표 해시」를 함께 남기고, 저장할 때 표가 그 뒤 변경되지 않았는지 보며,
# 같은 표를 다른 원고에 다시 쓰는 기록은 거부한다. 원고가 여럿인 사건은 표 파일을 원고마다
# `<기본 이름>_<원고 이름>.md`로 따로 둔다(record가 그 파일이 있으면 그것을 쓴다).
#   기록 줄: <!-- {표지} {원고 해시 64자} ({원고 파일 이름}, {시각}, 표 {표 해시 12자}) -->

def content_sha(text):
    return hashlib.sha256(text.replace("\r\n", "\n").strip().encode("utf-8")).hexdigest()


def table_files(case_dir, base):
    """workspace/<base>.md 와 workspace/<base>_*.md (원고별 표)."""
    ws = os.path.join(case_dir, "workspace")
    ws = glob.escape(ws)  # 사건 폴더 이름의 대괄호([민사] 등)를 검색 기호로 읽지 않게 한다(2026-12-16)
    return sorted(glob.glob(os.path.join(ws, base + ".md")) + glob.glob(os.path.join(ws, base + "_*.md")))


def table_file_for(case_dir, base, manuscript):
    stem = os.path.splitext(os.path.basename(manuscript))[0]
    own = os.path.join(case_dir, "workspace", "%s_%s.md" % (base, stem))
    return own if os.path.exists(own) else os.path.join(case_dir, "workspace", base + ".md")


def _record_re(mark):
    return re.compile(re.escape(mark) + r"\s*([0-9a-f]{64})\s*\((.*?)(?:,\s*([^,]*?))?(?:,\s*표\s*([0-9a-f]{12}))?\)\s*-->")


def record_lines(text, mark):
    """[(원고 해시, 원고 이름, 표 해시 또는 None)]"""
    return [(m.group(1), m.group(2).strip(), m.group(4)) for m in _record_re(mark).finditer(text or "")]


def append_record(table_path, mark, manuscript, text, block):
    """표가 통과한 뒤 부른다. (성공 여부, 안내문)"""
    import datetime
    h, name, tsha = content_sha(text), os.path.basename(manuscript), content_sha(block)[:12]
    cur = open(table_path, encoding="utf-8").read()
    for rh, rname, rt in record_lines(cur, mark):
        if rh == h and rt == tsha:
            return True, "이미 기록된 원고다: %s %s" % (name, h[:12])
        if rt == tsha and rname != name:
            return False, ("기록 거부: 이 표(%s)는 원고 %s를 대조할 때 쓴 표 그대로다. 원고 %s를 대조한 내용으로 표를 갱신하거나, "
                           "원고마다 표 파일을 따로 두어(%s) 대조한 뒤 기록한다."
                           % (os.path.basename(table_path), rname, name,
                              os.path.basename(table_path).rsplit(".", 1)[0] + "_" + os.path.splitext(name)[0] + ".md"))
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(table_path, "a", encoding="utf-8") as f:
        f.write("\n%s %s (%s, %s, 표 %s) -->\n" % (mark, h, name, stamp, tsha))
    return True, "기록함: %s %s (표 %s)" % (name, h[:12], tsha)


def find_record(case_dir, base, mark, text, table_check):
    """저장하려는 원고 내용(text)의 기록이 유효한가. table_check(path) -> (ok, why, block).
    (통과 여부, 사유)"""
    h = content_sha(text)
    files = table_files(case_dir, base)
    if not files:
        return False, "workspace/%s.md 가 없다." % base
    seen = []
    for p in files:
        try:
            cur = open(p, encoding="utf-8").read()
        except Exception as e:
            raise RuntimeError("%s 를 읽지 못했다: %r" % (os.path.basename(p), e))
        for rh, rname, rt in record_lines(cur, mark):
            if rh != h:
                continue
            ok, why, block = table_check(p)
            if not ok:
                seen.append("%s: %s" % (os.path.basename(p), why))
            elif not rt:
                seen.append("%s: 표 해시가 없는 옛 형식 기록이다(다시 record 한다)" % os.path.basename(p))
            elif rt != content_sha(block)[:12]:
                seen.append("%s: 기록한 뒤 표가 변경되었다(다시 대조하고 record 한다)" % os.path.basename(p))
            else:
                return True, ""
    if seen:
        return False, "; ".join(seen)
    return False, "이 원고 내용(해시)으로 대조를 기록한 적이 없다."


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
