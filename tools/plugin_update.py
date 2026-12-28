import json
import os
import shutil
import subprocess
import sys

NAME = "legal-office"
KEY = NAME + "@" + NAME


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def find_claude():
    p = os.environ.get("CLAUDE_CODE_EXECPATH")
    if p and os.path.isfile(p) and os.path.basename(p).lower().startswith("claude"):
        return p
    p = shutil.which("claude")
    if p:
        return p
    home = os.path.expanduser("~")
    for p in (os.path.join(home, ".local", "bin", "claude.exe"), os.path.join(home, ".local", "bin", "claude")):
        if os.path.isfile(p):
            return p
    return None


def installed():
    try:
        with open(os.path.join(config_dir(), "plugins", "installed_plugins.json"), encoding="utf-8") as f:
            return json.load(f).get("plugins", {}).get(KEY, [])
    except Exception:
        return []


def run(exe, args, cwd=None):
    try:
        r = subprocess.run([exe] + args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=240, cwd=cwd, stdin=subprocess.DEVNULL)
        return r.returncode, (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return 1, "시간 제한(4분)을 넘겼다. 네트워크나 GitHub 로그인 창을 확인한다."
    except Exception as e:
        return 1, repr(e)


def finish(result, code):
    print("결과: " + result)
    return code


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    exe = find_claude()
    if not exe:
        print("Claude 실행 파일을 찾지 못했다.")
        return finish("실패", 1)
    before = installed()
    if not before:
        print("이 PC의 사용자 설정에 %s 플러그인이 설치되어 있지 않다." % NAME)
        return finish("실패", 1)
    code, out = run(exe, ["plugin", "marketplace", "update", NAME])
    if code != 0:
        print("목록을 갱신하지 못했다.\n" + out)
        return finish("실패", 1)
    for e in before:
        scope = e.get("scope", "user")
        folder = e.get("projectPath")
        code, out = run(exe, ["plugin", "update", KEY, "--scope", scope], cwd=folder if folder and os.path.isdir(folder) else None)
        if code != 0:
            print("플러그인을 업데이트하지 못했다(%s).\n%s" % (scope, out))
            return finish("실패", 1)
    after = installed()
    old = ", ".join(sorted({e.get("version", "?") for e in before}))
    new = ", ".join(sorted({e.get("version", "?") for e in after}))
    print("버전: %s → %s" % (old, new))
    for path in sorted({e.get("installPath", "") for e in after}):
        tool = os.path.join(path, "tools", "plugin_cleanup.py")
        if os.path.isfile(tool):
            env = dict(os.environ, CLAUDE_PLUGIN_ROOT=path, PYTHONIOENCODING="utf-8")
            r = subprocess.run([sys.executable, tool], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=env, stdin=subprocess.DEVNULL)
            print(r.stdout.strip())
    return finish("이미 최신" if old == new else "업데이트함", 0)


if __name__ == "__main__":
    sys.exit(main())
