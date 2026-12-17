# -*- coding: utf-8 -*-
"""배포 플러그인(legal-office)을 업데이트한 PC에서 옛 버전을 정리한다(2026-12-15). session_start.py가 부른다.

플러그인을 업데이트하거나 삭제하고 다시 설치해도 옛 버전 폴더(plugins/cache/legal-office/legal-office/<옛 버전>)는
폐기 표시(.orphaned_at)만 붙은 채 남고, 설치 점검이 만든 작업 폴더의 CLAUDE.md는 옛 버전 폴더의 경로를 계속 가리킨다.
그래서 새 버전의 첫 세션에서 다음을 한다.
  ① 작업 폴더(와 그 상위 폴더)의 CLAUDE.md에서 이 플러그인 경로의 버전 부분만 지금 버전으로 정정한다.
  ② 같은 CLAUDE.md에 남은 옛 양식의 문구(SPANS)만 지금 양식의 문구로 교체한다. 사용자가 추가한 내용은 그대로 둔다.
  ③ 이 플러그인의 다른 버전 폴더 가운데 앱이 폐기 표시를 했고, 그 표시보다 먼저 시작된 Claude 세션이 하나도 실행 중이지 않은 것만 삭제한다.
     (앱은 실행 중에도 .in_use 표시를 남기지 않는 일이 있어 프로세스 시작 시각으로 판별한다.)
옛 버전 폴더에 사용자가 만들거나 수정한 파일(사건 폴더 등)이 있으면 삭제하기 전에 사용자 폴더의
legal-office_보존파일/<버전>_<시각>/ 으로 옮기고 알린다. 그대로 두면 앱이 폐기 표시가 된 폴더를 정리할 때 함께 사라질 수 있어
플러그인 폴더 밖으로 옮긴다. 하나라도 옮기지 못하면 옛 폴더를 삭제하지 않는다.
플러그인으로 설치된 경우가 아니면(저장소에서 직접 쓰는 PC 포함) 아무것도 하지 않는다.
"""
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


# 옛 양식에서 교체할 곳: (앞 문구, 교체할 내용, 뒤 문구). 교체할 옛 문구 자체는 여기에 기재하지 않고, 변하지 않은 앞뒤 문구로
# 위치를 찾아 지금 양식(templates/CLAUDE.project.md)의 같은 자리에 있는 문구를 넣는다.
SPANS = [
    re.compile(r'(\*\*쓰는 방식\*\*: 근거를 먼저 대고 결론에 추론 표시를 붙인다\. 예: )("[^"\r\n]*\(추론\)")()'),
    re.compile(r"(사용자가 방향을 밝히지 않고 지적하면)(\([^)\r\n]*\))()"),
    re.compile(r"(스캔 쪽 텍스트는 )([^`\r\n]{0,40})(`evidence-ocr`)"),
    # writing.md를 한꺼번에 읽지 않고 단계마다 꺼내 읽게 하는 안내(2026-12-17). 옛 양식에는 이 자리에 문구가 없다.
    re.compile(r"(\| 서면 작성 작업 시 \([^)\r\n]*\) \| `rules/writing\.md`)([^|\r\n]*?)(, `rules/writing_rules\.md`)"),
    # 새 규칙 파일 두 줄과 제출 서면의 추론 표시(2026-12-17). 옛 양식에는 이 자리에 문구가 없다.
    re.compile(r"(\| `rules/angles\.md` \|)((?:\r?\n\|[^\r\n]*`rules/(?:cross_check|notebooklm)\.md` \|)*)(\r?\n\|)"),
    re.compile(r'("~하지 않았음"으로 쓰지 않는다\.)((?:\r?\n- \*\*제출 서면의 표시 방식[^\r\n]*)?)(\r?\n- \*\*구분\*\*)'),
    re.compile(r'(~로 보입니다\(추론\)"처럼 근거를 문장 안에 넣는다)((?:\(제출 서면은[^)\r\n]*\)[^)\r\n]*\))?)(\.)'),
]


def refresh_spans(text, template):
    """SPANS에 해당하는 곳만 지금 양식의 문구로 교체한다. 지금 양식에 같은 자리가 없으면 손대지 않는다."""
    nl = "\r\n" if "\r\n" in text else "\n"  # 여러 줄을 넣을 때 작업 폴더 파일의 줄바꿈을 따른다
    for rx in SPANS:
        now = rx.search(template)
        if now:
            part = re.sub(r"\r?\n", lambda _m: nl, now.group(2))
            text = rx.sub(lambda m: m.group(1) + part + m.group(3), text)
    return text


def pid_alive(pid):
    """실행 중인 프로세스인지 본다. 판단할 수 없으면 실행 중으로 본다(삭제하지 않는 쪽)."""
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
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.get_last_error() != 87  # 87: 그런 프로세스가 없음
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
        k.CloseHandle(ctypes.c_void_p(h))
        return (not ok) or code.value == 259  # STILL_ACTIVE
    except Exception:
        return True


def claude_sessions():
    """실행 중인 Claude 세션 프로세스의 (번호, 시작 시각(유닉스 밀리초)) 목록. 시작 시각을 모르면 0. 조회하지 못하면 None.
    데스크톱 앱의 화면 프로세스(WindowsApps·AnthropicClaude)는 플러그인을 읽지 않으므로 제외한다."""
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
    """이 옛 버전을 쓰는 세션이 있을 수 있으면 True. 판단할 수 없으면 True(삭제하지 않는 쪽)."""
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
    """작업 폴더와 상위 폴더의 CLAUDE.md에서 이 플러그인 경로의 버전과 옛 예문을 정정한다. 정정한 파일 목록을 돌려준다.
    이 플러그인 경로가 기재된 파일(설치 점검이 만든 파일)만 대상으로 한다."""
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


# 지금까지 배포한 플러그인의 최상위 이름. 여기에 없는 것은 사용자가 만든 것으로 본다.
SHIPPED = {".claude-plugin", ".gitignore", ".mcp.json", "ONBOARDING.md", "README.md", "hooks", "output-styles", "rules",
           "servers", "skills", "styles", "templates", "tools", "서면작성_길잡이.html"}
APP_MARKS = {".in_use", ".orphaned_at", ".links_materialized", ".gcs-sha", "__pycache__"}  # 앱과 파이썬이 만드는 것
GRACE = 300  # 초. 설치할 때 만들어진 파일은 같은 시각에 모여 있으므로, 이보다 늦게 생기거나 수정된 파일은 사용자 파일이다


def has_file(path):
    return os.path.isfile(path) or any(files for _d, _s, files in os.walk(path))


def user_items(folder):
    """옛 버전 폴더에서 사용자가 만들거나 수정한 것의 상대 경로 목록. 최상위에 새로 만든 폴더는 통째로 하나로 센다."""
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
    """사용자 파일을 플러그인 폴더 밖으로 옮긴다. (옮긴 곳, 옮긴 항목, 옮기지 못한 항목)을 돌려준다."""
    items, done, failed = user_items(folder), [], []
    if not items:
        return None, [], []
    home = os.environ.get("LEGAL_OFFICE_KEEP") or os.path.join(os.path.expanduser("~"), NAME + "_보존파일")
    dest = os.path.join(home, "%s_%s" % (version, time.strftime("%Y%m%d_%H%M%S")))
    for rel in items:
        target = os.path.join(dest, rel)
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            os.rename(os.path.join(folder, rel), target)  # 같은 드라이브 안의 이동. 다른 드라이브이거나 열려 있으면 원래 자리에 남는다
            done.append(rel)
        except OSError:
            failed.append(rel)
    return dest, done, failed


def _force(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def remove_old_versions(root, version, start=""):
    """(삭제한 버전, 남긴 버전, [(옮긴 곳, 항목 목록)])."""
    base, gone, kept, moved = os.path.dirname(os.path.abspath(root)), [], [], []
    here = os.path.normcase(os.path.realpath(start)) + os.sep if start else ""
    for name in sorted(os.listdir(base)):
        p = os.path.join(base, name)
        if name == version or not os.path.isdir(p) or os.path.islink(p) or os.path.realpath(p) != os.path.join(os.path.realpath(base), name):
            continue
        # 옛 버전 폴더 안을 작업 폴더로 열어 쓰는 중이면 손대지 않는다.
        inside = here.startswith(os.path.normcase(os.path.realpath(p)) + os.sep)
        if inside or not os.path.isfile(os.path.join(p, ".orphaned_at")) or in_use(p):
            kept.append(name)
            continue
        try:
            dest, done, failed = preserve(p, name)
            if done:
                moved.append((dest, done))
            if failed:  # 하나라도 옮기지 못했으면 폴더를 삭제하지 않는다
                kept.append(name)
                continue
            shutil.rmtree(p, onerror=_force)
            gone.append(name)
        except Exception:
            kept.append(name)
    return gone, kept, moved


def run():
    """SessionStart 맥락에 넣을 안내를 돌려준다. 할 일이 없으면 빈 문자열."""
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
        out.append("작업 폴더 지침의 플러그인 경로와 옛 예문을 새 버전으로 정정했다: %s. 이 세션에서는 플러그인 루트로 %s 를 쓴다(이미 읽은 지침에 옛 경로가 있어도 옛 경로를 읽지 않는다)."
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
