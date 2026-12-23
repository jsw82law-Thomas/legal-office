import os
import re
import shutil
import stat
import time

NAME = "legal-office"
_SEP = r"[\\/]+"
_BASE = _SEP.join(["plugins", "cache", NAME, NAME]) + _SEP
ROOT_RX = re.compile(_BASE + r"([0-9A-Za-z][0-9A-Za-z.+_-]*)" + r"[\\/]*$")
PATH_RX = re.compile(r"(" + _BASE + r")([0-9A-Za-z][0-9A-Za-z.+_-]*)")


SPANS = [
    re.compile(r"(- \*\*대상\*\*: 자료가 직접 말하지 않는 사실)([^\r\n]*)()"),
    re.compile(r"(- \*\*핵심 한 문장\*\*:)([^\r\n]*)()"),
    re.compile(r"(- \*\*장의 역할과 연결\*\*:)([^\r\n]*)()"),
    re.compile(r"(- \*\*당연한 말\*\*:)([^\r\n]*)()"),
    re.compile(r"(- \*\*구분\*\*:)([^\r\n]*)()"),
    re.compile(r"(- \*\*문단\*\*:)([^\r\n]*)()"),
    re.compile(r"(- \*\*문장\*\*:)([^\r\n]*)()"),
    re.compile(r"(- \*\*표지 금지\*\*:)([^\r\n]*)()"),
    re.compile(r'(\*\*쓰는 방식\*\*: 근거를 먼저 대고 결론에 추론 표시를 붙인다\. 예: )("[^"\r\n]*\(추론\)")()'),
    re.compile(r"(사용자가 방향을 밝히지 않고 지적하면)(\([^)\r\n]*\))()"),
    re.compile(r"(스캔 쪽 텍스트는 )([^`\r\n]{0,40})(`evidence-ocr`)"),
    re.compile(r"(\| 서면 작성 작업 시 \([^)\r\n]*\) \| `rules/writing\.md`)([^|\r\n]*?)(, `rules/writing_rules\.md`)"),
    re.compile(r"(\| `rules/angles\.md` \|)((?:\r?\n\|[^\r\n]*`rules/(?:cross_check|notebooklm)\.md` \|)*)(\r?\n\|)"),
    re.compile(r'("~하지 않았음"으로 쓰지 않는다\.)((?:\r?\n- \*\*제출 서면의 표시 방식[^\r\n]*)?)(\r?\n- \*\*구분\*\*)'),
    re.compile(r'(~로 보입니다\(추론\)"처럼 근거를 문장 안에 넣는다)((?:\(제출 서면은[^)\r\n]*\)[^)\r\n]*\))?)(\.)'),
]


def refresh_spans(text, template):
    nl = "\r\n" if "\r\n" in text else "\n"
    for rx in SPANS:
        now = rx.search(template)
        if now:
            part = re.sub(r"\r?\n", lambda _m: nl, now.group(2))
            text = rx.sub(lambda m: m.group(1) + part + m.group(3), text)
    return text


def pid_alive(pid):
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except Exception:
            return True
    try:
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x1000, False, int(pid))
        if not h:
            return ctypes.get_last_error() != 87
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
        k.CloseHandle(ctypes.c_void_p(h))
        return (not ok) or code.value == 259
    except Exception:
        return True


def claude_sessions():
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes as w

        class Entry(ctypes.Structure):
            _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                        ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", w.LONG), ("dwFlags", w.DWORD),
                        ("szExeFile", w.WCHAR * 260)]

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateToolhelp32Snapshot.restype = k.OpenProcess.restype = w.HANDLE
        for fn in (k.Process32FirstW, k.Process32NextW):
            fn.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
        k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        k.CloseHandle.argtypes = [w.HANDLE]
        k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
        k.GetProcessTimes.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
        snap = k.CreateToolhelp32Snapshot(2, 0)
        if snap in (None, w.HANDLE(-1).value):
            return None
        found, e = [], Entry()
        e.dwSize = ctypes.sizeof(Entry)
        more = k.Process32FirstW(snap, ctypes.byref(e))
        while more:
            if e.szExeFile.lower() == "claude.exe":
                started, path = 0, ""
                h = k.OpenProcess(0x1000, False, e.th32ProcessID)
                if h:
                    buf, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
                    if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                        path = buf.value.lower()
                    t = [w.FILETIME() for _ in range(4)]
                    if k.GetProcessTimes(h, *[ctypes.byref(x) for x in t]):
                        started = ((t[0].dwHighDateTime << 32) + t[0].dwLowDateTime) // 10000 - 11644473600000
                    k.CloseHandle(h)
                if "\\windowsapps\\" not in path and "\\anthropicclaude\\" not in path:
                    found.append((int(e.th32ProcessID), started))
            more = k.Process32NextW(snap, ctypes.byref(e))
        k.CloseHandle(snap)
        return found
    except Exception:
        return None


def in_use(folder):
    d = os.path.join(folder, ".in_use")
    if os.path.isdir(d):
        for name in os.listdir(d):
            if not name.isdigit() or pid_alive(int(name)):
                return True
    try:
        with open(os.path.join(folder, ".orphaned_at"), encoding="utf-8") as f:
            marked = int(f.read().strip())
    except Exception:
        return True
    sessions = claude_sessions()
    return sessions is None or any(started <= marked for _pid, started in sessions)


def fix_project_files(version, start, template=""):
    fixed, cur = [], os.path.abspath(start)
    while True:
        p = os.path.join(cur, "CLAUDE.md")
        if os.path.isfile(p):
            try:
                with open(p, "rb") as f:
                    raw = f.read().decode("utf-8")
                new = raw
                if PATH_RX.search(raw):
                    new = refresh_spans(PATH_RX.sub(lambda m: m.group(1) + version, raw), template)
                if new != raw:
                    tmp = p + ".plugin_tmp"
                    with open(tmp, "wb") as f:
                        f.write(new.encode("utf-8"))
                    os.replace(tmp, p)
                    fixed.append(p)
            except Exception:
                pass
        up = os.path.dirname(cur)
        if up == cur:
            return fixed
        cur = up


SHIPPED = {".claude-plugin", ".gitignore", ".mcp.json", "ONBOARDING.md", "README.md", "hooks", "output-styles", "rules",
           "servers", "skills", "styles", "templates", "tools", "서면작성_길잡이.html"}
APP_MARKS = {".in_use", ".orphaned_at", ".links_materialized", ".gcs-sha", "__pycache__"}
GRACE = 300


def has_file(path):
    return os.path.isfile(path) or any(files for _d, _s, files in os.walk(path))


def user_items(folder):
    base = os.stat(os.path.join(folder, ".claude-plugin", "plugin.json")).st_ctime
    out = []
    for name in sorted(os.listdir(folder)):
        p = os.path.join(folder, name)
        if name in APP_MARKS:
            continue
        if name not in SHIPPED:
            if has_file(p):
                out.append(name)
            continue
        paths = [p] if os.path.isfile(p) else [os.path.join(d, f) for d, _s, files in os.walk(p) for f in files
                                              if "__pycache__" not in d]
        for f in paths:
            s = os.stat(f)
            if max(s.st_ctime, s.st_mtime) > base + GRACE:
                out.append(os.path.relpath(f, folder))
    return out


def preserve(folder, version):
    items, done, failed = user_items(folder), [], []
    if not items:
        return None, [], []
    home = os.environ.get("LEGAL_OFFICE_KEEP") or os.path.join(os.path.expanduser("~"), NAME + "_보존파일")
    dest = os.path.join(home, "%s_%s" % (version, time.strftime("%Y%m%d_%H%M%S")))
    for rel in items:
        target = os.path.join(dest, rel)
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            os.rename(os.path.join(folder, rel), target)
            done.append(rel)
        except OSError:
            failed.append(rel)
    return dest, done, failed


def _force(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def remove_old_versions(root, version, start=""):
    base, gone, kept, moved = os.path.dirname(os.path.abspath(root)), [], [], []
    here = os.path.normcase(os.path.realpath(start)) + os.sep if start else ""
    for name in sorted(os.listdir(base)):
        p = os.path.join(base, name)
        if name == version or not os.path.isdir(p) or os.path.islink(p) or os.path.realpath(p) != os.path.join(os.path.realpath(base), name):
            continue
        inside = here.startswith(os.path.normcase(os.path.realpath(p)) + os.sep)
        if inside or not os.path.isfile(os.path.join(p, ".orphaned_at")) or in_use(p):
            kept.append(name)
            continue
        try:
            dest, done, failed = preserve(p, name)
            if done:
                moved.append((dest, done))
            if failed:
                kept.append(name)
                continue
            shutil.rmtree(p, onerror=_force)
            gone.append(name)
        except Exception:
            kept.append(name)
    return gone, kept, moved


def run():
    root = (os.environ.get("CLAUDE_PLUGIN_ROOT") or "").rstrip("\\/")
    m = ROOT_RX.search(root)
    if not m or not os.path.isdir(root):
        return ""
    version = m.group(1)
    try:
        with open(os.path.join(root, "templates", "CLAUDE.project.md"), encoding="utf-8") as f:
            template = f.read()
    except Exception:
        template = ""
    fixed = fix_project_files(version, os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd(), template)
    gone, kept, moved = remove_old_versions(root, version, os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    out = []
    if fixed:
        out.append("작업 폴더 지침을 새 버전에 맞게 갱신했다: %s. 이 세션에서는 플러그인 루트로 %s 를 쓴다(이미 읽은 지침에 옛 경로가 있어도 옛 경로를 읽지 않는다)."
                   % (", ".join(fixed), root))
    if gone:
        out.append("플러그인의 옛 버전 폴더를 삭제했다: %s." % ", ".join(gone))
    for dest, items in moved:
        out.append("옛 플러그인 폴더에 사용자가 만들거나 수정한 파일이 있어 삭제하지 않고 옮겼다: %s (%s). 첫 답변에서 사용자에게 옮긴 위치와 목록을 알린다.%s"
                   % (dest, ", ".join(items[:15]) + (" 외 %d개" % (len(items) - 15) if len(items) > 15 else ""),
                      " 사건 폴더(cases)가 있으므로, 작업 폴더의 cases로 옮길지 사용자에게 묻는다." if "cases" in items else ""))
    if kept:
        out.append("삭제하지 않은 옛 버전 폴더가 있다: %s. 다른 Claude 창이 쓰고 있을 수 있으니, 사용자에게 Claude를 완전히 종료했다가 다시 열면 정리된다고 알린다." % ", ".join(kept))
    return ("[플러그인 업데이트 정리] " + " ".join(out)) if out else ""


if __name__ == "__main__":
    print(run() or "정리할 것이 없다.")
