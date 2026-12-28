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
    m = re.match(r"^/([a-zA-Z])/(.*)$", p)
    if m:
        return m.group(1).upper() + ":/" + m.group(2)
    return p



def content_sha(text):
    return hashlib.sha256(text.replace("\r\n", "\n").strip().encode("utf-8")).hexdigest()


def table_files(case_dir, base):
    ws = os.path.join(case_dir, "workspace")
    ws = glob.escape(ws)
    return sorted(glob.glob(os.path.join(ws, base + ".md")) + glob.glob(os.path.join(ws, base + "_*.md")))


def table_file_for(case_dir, base, manuscript):
    stem = os.path.splitext(os.path.basename(manuscript))[0]
    own = os.path.join(case_dir, "workspace", "%s_%s.md" % (base, stem))
    return own if os.path.exists(own) else os.path.join(case_dir, "workspace", base + ".md")


def _record_re(mark):
    return re.compile(re.escape(mark) + r"\s*([0-9a-f]{64})\s*\((.*?)(?:,\s*([^,]*?))?(?:,\s*표\s*([0-9a-f]{12}))?\)\s*-->")


def record_lines(text, mark):
    return [(m.group(1), m.group(2).strip(), m.group(4)) for m in _record_re(mark).finditer(text or "")]


def append_record(table_path, mark, manuscript, text, block):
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


def resolve_path(p, cwd=""):
    p = _norm_drive(os.path.expanduser((p or "").strip()))
    return os.path.abspath(os.path.join(_norm_drive(cwd), p) if cwd else p)


def case_dirs_in_command(cmd, cwd=""):
    out = set()

    def add(base, name):
        for n in (name.rstrip(), name.split()[0] if name.split() else ""):
            c = os.path.join(base, "cases", n)
            if n and os.path.isdir(c):
                out.add(os.path.abspath(c).replace("\\", "/"))
                return

    for blob in (cmd or "", cwd or ""):
        for m in re.finditer(r"((?:[A-Za-z]:)?/(?:[^\"'\n]*?/)?)cases/([^/\"'\n]+)", blob.replace("\\", "/")):
            add(_norm_drive(m.group(1)), m.group(2))
    for m in re.finditer(r"(?<![\w/\\])((?:\.{1,2}[/\\])*)cases[/\\]([^/\\\"'\n]+)", cmd or ""):
        for base in {project_root(), _norm_drive(cwd or "") or project_root()}:
            add(os.path.join(base, m.group(1)), m.group(2))
    return out


COPY_VERBS = {"cp", "mv", "copy", "move", "xcopy", "robocopy", "copy-item", "move-item", "cpi", "mi", "install", "rsync"}
WRITE_VERBS = {"set-content", "add-content", "out-file", "tee", "tee-object", "new-item", "sc", "ac"}
CD_VERBS = {"cd", "pushd", "chdir", "set-location", "sl"}
TOKEN = re.compile(r'"([^"]*)"|\'([^\']*)\'|(\S+)')
SEG = re.compile(r"&&|\|\||[;|\n]")
REDIRECT = re.compile(r"(?:(?<![0-9&<>=-])|(?<![\w&<>=.-])1|&)>{1,2}\s*(\"[^\"]+\"|'[^']+'|[^\s;&|]+)")
PY_OPEN = re.compile(r"open\(\s*[rf]*([\"'])([^\"'\n]+)\1\s*,\s*(?:mode\s*=\s*)?[\"'][wa]|"
                     r"Path\(\s*[rf]*([\"'])([^\"'\n]+)\3\s*\)\.write_")
HEREDOC = re.compile(r"^(?P<head>[^\n]*<<-?\s*[\"']?(?P<tag>\w+)[\"']?[^\n]*)\n.*?^\s*(?P=tag)\s*$", re.M | re.S)


def strip_heredoc(cmd):
    return HEREDOC.sub(lambda m: m.group(0) if re.match(r"\s*(?:\S*/)?(?:bash|sh|zsh|pwsh|powershell)\b", m.group("head"))
                       else m.group("head"), cmd or "")


def shell_write_targets(cmd, cwd=""):
    out, here = [], cwd or ""

    def add(tok):
        t = (tok or "").strip().strip("\"'")
        if t and not t.startswith(("-", "$")):
            out.append(resolve_path(t, here))

    for seg in SEG.split(strip_heredoc(cmd)):
        for m in REDIRECT.finditer(seg):
            add(m.group(1))
        toks = [a or b or c for a, b, c in TOKEN.findall(REDIRECT.sub(" ", seg))]
        if toks and toks[0].lower() == "sudo":
            toks = toks[1:]
        if not toks:
            continue
        verb, args = toks[0].lower(), toks[1:]
        named = {a.lower(): args[i + 1] for i, a in enumerate(args[:-1]) if a.startswith("-")}
        pos = [a for i, a in enumerate(args) if not a.startswith("-") and not (i and args[i - 1].lower() in named)]
        plain = [a for a in args if not a.startswith("-")]
        if verb in CD_VERBS:
            if plain and not plain[0].startswith("$"):
                here = resolve_path(plain[0], here)
        elif verb in COPY_VERBS:
            dest = named.get("-destination") or named.get("-dest") or (plain[-1] if plain else None)
            if dest:
                add(dest)
                if not dest.startswith("$") and (dest.endswith(("/", "\\")) or os.path.isdir(resolve_path(dest, here))):
                    for s in plain:
                        if s != dest:
                            add(dest.rstrip("/\\") + "/" + os.path.basename(s.rstrip("/\\")))
        elif verb in WRITE_VERBS:
            add(named.get("-path") or named.get("-filepath") or named.get("-literalpath") or (pos[0] if pos else None))
        elif verb == "sed" and any(a.startswith("-i") or a == "--in-place" for a in args):
            for a in plain:
                add(a)
    for m in PY_OPEN.finditer(cmd or ""):
        add(m.group(2) or m.group(4))
    return out
