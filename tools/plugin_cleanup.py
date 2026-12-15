# -*- coding: utf-8 -*-
"""배포 플러그인(legal-office)을 업데이트한 PC에서 옛 버전을 정리한다(2026-12-15). session_start.py가 부른다.

플러그인을 업데이트하거나 삭제하고 다시 설치해도 옛 버전 폴더(plugins/cache/legal-office/legal-office/<옛 버전>)는
폐기 표시(.orphaned_at)만 붙은 채 남고, 설치 점검이 만든 작업 폴더의 CLAUDE.md는 옛 버전 폴더의 경로를 계속 가리킨다.
그래서 새 버전의 첫 세션에서 다음을 한다.
  ① 작업 폴더(와 그 상위 폴더)의 CLAUDE.md에서 이 플러그인 경로의 버전 부분만 지금 버전으로 정정한다.
  ② 이 플러그인의 다른 버전 폴더 가운데 앱이 폐기 표시를 했고 실행 중인 세션이 쓰지 않는 것만 삭제한다.
플러그인으로 설치된 경우가 아니면(저장소에서 직접 쓰는 PC 포함) 아무것도 하지 않는다.
"""
import os
import re
import shutil
import stat

NAME = "legal-office"
_SEP = r"[\\/]+"
_BASE = _SEP.join(["plugins", "cache", NAME, NAME]) + _SEP
ROOT_RX = re.compile(_BASE + r"([0-9A-Za-z][0-9A-Za-z.+_-]*)" + r"[\\/]*$")
PATH_RX = re.compile(r"(" + _BASE + r")([0-9A-Za-z][0-9A-Za-z.+_-]*)")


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


def in_use(folder):
    d = os.path.join(folder, ".in_use")
    if not os.path.isdir(d):
        return False
    for name in os.listdir(d):
        if not name.isdigit() or pid_alive(int(name)):
            return True
    return False


def fix_project_paths(version, start):
    """작업 폴더와 상위 폴더의 CLAUDE.md에서 이 플러그인 경로의 버전만 정정한다. 정정한 파일 목록을 돌려준다."""
    fixed, cur = [], os.path.abspath(start)
    while True:
        p = os.path.join(cur, "CLAUDE.md")
        if os.path.isfile(p):
            try:
                with open(p, "rb") as f:
                    raw = f.read().decode("utf-8")
                new = PATH_RX.sub(lambda m: m.group(1) + version, raw)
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


def _force(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def remove_old_versions(root, version):
    """(삭제한 버전, 남긴 버전) 목록."""
    base, gone, kept = os.path.dirname(os.path.abspath(root)), [], []
    for name in sorted(os.listdir(base)):
        p = os.path.join(base, name)
        if name == version or not os.path.isdir(p) or os.path.islink(p) or os.path.realpath(p) != os.path.join(os.path.realpath(base), name):
            continue
        if not os.path.isfile(os.path.join(p, ".orphaned_at")) or in_use(p):
            kept.append(name)
            continue
        try:
            shutil.rmtree(p, onerror=_force)
            gone.append(name)
        except Exception:
            kept.append(name)
    return gone, kept


def run():
    """SessionStart 맥락에 넣을 안내를 돌려준다. 할 일이 없으면 빈 문자열."""
    root = (os.environ.get("CLAUDE_PLUGIN_ROOT") or "").rstrip("\\/")
    m = ROOT_RX.search(root)
    if not m or not os.path.isdir(root):
        return ""
    version = m.group(1)
    fixed = fix_project_paths(version, os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    gone, kept = remove_old_versions(root, version)
    out = []
    if fixed:
        out.append("작업 폴더 지침의 플러그인 경로를 새 버전으로 정정했다: %s. 이 세션에서는 플러그인 루트로 %s 를 쓴다(이미 읽은 지침에 옛 경로가 있어도 옛 경로를 읽지 않는다)."
                   % (", ".join(fixed), root))
    if gone:
        out.append("플러그인의 옛 버전 폴더를 삭제했다: %s." % ", ".join(gone))
    if kept:
        out.append("삭제하지 않은 옛 버전 폴더가 있다: %s. 다른 Claude 창이 쓰고 있을 수 있으니, 사용자에게 Claude 창을 모두 닫고 다시 열면 정리된다고 알린다." % ", ".join(kept))
    return ("[플러그인 업데이트 정리] " + " ".join(out)) if out else ""


if __name__ == "__main__":
    print(run() or "정리할 것이 없다.")
