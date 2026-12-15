# -*- coding: utf-8 -*-
"""배포 플러그인(legal-office)을 최신으로 업데이트한다(2026-12-15). 배포본의 「플러그인업데이트」 스킬이 실행한다.

순서: ① 마켓플레이스 목록 갱신 → ② 설치된 범위마다 플러그인 업데이트 → ③ 작업 폴더 CLAUDE.md의 경로와 옛 예문 정정.
①만 하면 설치된 플러그인은 옛 버전 그대로이므로 반드시 ②까지 한다. 옛 버전 폴더는 지금 세션이 쓰고 있어 삭제하지 않고,
Claude를 다시 연 뒤 첫 세션에서 plugin_cleanup.py가 삭제한다.

사용: py plugin_update.py     마지막 줄에 「결과: 업데이트함 | 이미 최신 | 실패」를 출력한다.
"""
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
    """실행 파일. 데스크톱 앱만 설치한 PC에는 claude 명령이 등록되어 있지 않으므로 세션이 알려 주는 경로를 먼저 쓴다."""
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
