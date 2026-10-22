# -*- coding: utf-8 -*-
"""MCP 패키지 새 버전 확인 (2026-10-22 사용자 결정 "모든 PC에서 수시로 확인해 계속 최신으로").

.mcp.json에 적힌 korean-law-mcp·kordoc·@playwright/mcp 버전과 설치된 notebooklm-py 버전을 npm·PyPI의 최신과
비교한다. session_start.py가 하루 한 번 부르고(5초 예산, 오프라인이면 건너뜀), 새 버전이 있으면 첫 답변에
알리도록 지시문을 돌려준다. 올리는 것은 사용자 승인 뒤 .mcp.json을 고쳐 커밋한다(_config/SYNC_PLAN.md Phase 4-4).

    py check_mcp_versions.py [--force]    # --force: 오늘 이미 확인했어도 다시
"""
import json
import os
import re
import sys
import tempfile
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_common import project_root, setup_io  # noqa: E402

setup_io()

CACHE = os.path.join(tempfile.gettempdir(), "claude-mcp-versions.json")
NPM = {"korean-law": "korean-law-mcp", "kordoc": "kordoc", "playwright": "@playwright/mcp"}


def pinned_versions(root):
    """서버 이름 → (패키지, 고정 버전 또는 None)"""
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
    """npm·PyPI 최신 버전. 실패한 것은 None."""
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
        return None, []  # 오프라인
    return "; ".join(lines), newer


def daily_report(timeout=4.0, force=False):
    """오늘 처음 부르면 확인 결과 문장을, 이미 확인했으면 None을 돌려준다."""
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
        msg += (" 새 버전이 있는 패키지는 첫 답변에서 사용자에게 올릴지 묻는다. 승인하면 .mcp.json의 버전을 고쳐"
                "(notebooklm-py는 pip) 커밋·푸시한다(_config/SYNC_PLAN.md Phase 4-4). 묻지 않고 올리지 않는다.")
    else:
        msg += " 모두 최신이므로 사용자에게 알릴 것이 없다."
    return msg


if __name__ == "__main__":
    force = "--force" in sys.argv
    r = daily_report(force=force)
    print(r or "오늘 이미 확인했거나 오프라인이다(--force로 다시 확인).")
