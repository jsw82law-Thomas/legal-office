import json
import os
import re
import sys
import tempfile
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_common import project_root, setup_io

setup_io()

CACHE = os.path.join(tempfile.gettempdir(), "claude-mcp-versions.json")
NPM = {"korean-law": "korean-law-mcp", "kordoc": "kordoc", "playwright": "@playwright/mcp"}


def pinned_versions(root):
    out = {}
    try:
        cfg = json.load(open(os.path.join(root, ".mcp.json"), encoding="utf-8"))
    except Exception:
        return out
    for server, pkg in NPM.items():
        args = " ".join((cfg.get("mcpServers", {}).get(server) or {}).get("args") or [])
        m = re.search(re.escape(pkg) + r"@([\w.\-]+)", args)
        out[pkg] = m.group(1) if m else None
    return out


def _fetch_json(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "claude-mcp-version-check"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def latest_versions(pkgs, timeout=4.0):
    result = {}

    def npm(pkg):
        try:
            result[pkg] = _fetch_json("https://registry.npmjs.org/%s/latest" % pkg, timeout).get("version")
        except Exception:
            result[pkg] = None

    def pypi(pkg):
        try:
            result[pkg] = _fetch_json("https://pypi.org/pypi/%s/json" % pkg, timeout)["info"]["version"]
        except Exception:
            result[pkg] = None

    threads = [threading.Thread(target=npm, args=(p,), daemon=True) for p in pkgs]
    threads.append(threading.Thread(target=pypi, args=("notebooklm-py",), daemon=True))
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout + 0.5)
    return result


def installed_notebooklm():
    try:
        import importlib.metadata as m
        return m.version("notebooklm-py")
    except Exception:
        return None


def _vtuple(v):
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.\-]", v or "0")[:4])


def build_report(root, timeout=4.0):
    pins = pinned_versions(root)
    latest = latest_versions(list(pins.keys()), timeout)
    lines, newer = [], []
    for pkg, cur in pins.items():
        lat = latest.get(pkg)
        if cur is None:
            lines.append("%s: .mcp.json에 버전이 고정되어 있지 않음(최신 %s)" % (pkg, lat or "확인 불가"))
        elif lat is None:
            lines.append("%s %s (최신 확인 불가)" % (pkg, cur))
        elif _vtuple(lat) > _vtuple(cur):
            lines.append("%s %s → %s 새 버전" % (pkg, cur, lat))
            newer.append(pkg)
        else:
            lines.append("%s %s 최신" % (pkg, cur))
    nb_cur, nb_lat = installed_notebooklm(), latest.get("notebooklm-py")
    if nb_cur and nb_lat and _vtuple(nb_lat) > _vtuple(nb_cur):
        lines.append("notebooklm-py %s → %s 새 버전(pip)" % (nb_cur, nb_lat))
        newer.append("notebooklm-py")
    elif nb_cur:
        lines.append("notebooklm-py %s %s" % (nb_cur, "최신" if nb_lat else "(최신 확인 불가)"))
    if all(v is None for v in latest.values()):
        return None, []
    return "; ".join(lines), newer


def daily_report(timeout=4.0, force=False):
    today = time.strftime("%Y-%m-%d")
    cache = {}
    try:
        cache = json.load(open(CACHE, encoding="utf-8"))
    except Exception:
        pass
    if not force and cache.get("date") == today:
        return None
    report, newer = build_report(project_root(), timeout)
    if report is None:
        return None
    try:
        json.dump({"date": today, "report": report, "newer": newer}, open(CACHE, "w", encoding="utf-8"),
                  ensure_ascii=False)
    except Exception:
        pass
    msg = "[MCP 버전 확인(하루 1회)] " + report + "."
    if newer:
        todo = " 새 버전이 있다고 사용자에게 알린다. 버전은 플러그인 업데이트로 맞추므로 직접 올리지 않는다."
        msg += todo
    else:
        msg += " 모두 최신이므로 사용자에게 알릴 것이 없다."
    return msg


if __name__ == "__main__":
    force = "--force" in sys.argv
    r = daily_report(force=force)
    print(r or "오늘 이미 확인했거나 오프라인이다(--force로 다시 확인).")
