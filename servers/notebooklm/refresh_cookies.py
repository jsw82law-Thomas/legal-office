"""Chrome 쿠키 → NotebookLM storage_state.json 갱신 스크립트.

NOTEBOOKLM_REFRESH_CMD로 호출되어, 인증 만료 시 Chrome 브라우저의
Google 세션 쿠키를 읽어 storage_state.json을 자동 갱신한다.
"""

import json
import os
import sys
import time

STORAGE_PATH = os.environ.get(
    "NOTEBOOKLM_REFRESH_STORAGE_PATH",
    os.environ.get(
        "NLM_STORAGE_PATH",
        os.path.join(os.path.expanduser("~"), ".notebooklm", "storage_state.json"),
    ),
)

GOOGLE_DOMAINS = {
    ".google.com",
    "google.com",
    ".notebooklm.google.com",
    "notebooklm.google.com",
    ".googleusercontent.com",
    "accounts.google.com",
    ".youtube.com",
    "youtube.com",
    "drive.google.com",
    "docs.google.com",
    "myaccount.google.com",
    "mail.google.com",
}

REQUIRED_COOKIES = {"SID", "__Secure-1PSIDTS"}


def _domain_match(cookie_domain: str) -> bool:
    d = cookie_domain.lstrip(".")
    for allowed in GOOGLE_DOMAINS:
        if d == allowed.lstrip("."):
            return True
        if d.endswith("." + allowed.lstrip(".")):
            return True
    return False


def refresh():
    try:
        import browser_cookie3
    except ImportError:
        print("browser_cookie3 not installed", file=sys.stderr)
        sys.exit(1)

    try:
        cj = browser_cookie3.chrome(domain_name=".google.com")
    except Exception as e:
        print(f"Failed to read Chrome cookies: {e}", file=sys.stderr)
        sys.exit(1)

    pw_cookies = []
    seen_names = set()
    for cookie in cj:
        if not _domain_match(cookie.domain):
            continue
        seen_names.add(cookie.name)
        pw_cookie = {
            "name": cookie.name,
            "value": cookie.value,
            "domain": cookie.domain,
            "path": cookie.path or "/",
            "expires": cookie.expires or int(time.time()) + 86400 * 365,
            "httpOnly": bool(getattr(cookie, "has_nonstandard_attr", lambda x: False)("HttpOnly")),
            "secure": cookie.secure,
            "sameSite": "Lax",
        }
        pw_cookies.append(pw_cookie)

    missing = REQUIRED_COOKIES - seen_names
    if missing:
        print(f"Missing required cookies: {missing}", file=sys.stderr)
        print("Make sure you are logged into Google in Chrome.", file=sys.stderr)
        sys.exit(1)

    # 기존 storage_state 읽기 (origins 보존)
    existing = {"cookies": [], "origins": []}
    if os.path.exists(STORAGE_PATH):
        try:
            with open(STORAGE_PATH, "r", encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            pass

    existing["cookies"] = pw_cookies

    os.makedirs(os.path.dirname(STORAGE_PATH), exist_ok=True)
    with open(STORAGE_PATH, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)

    print(f"Refreshed {len(pw_cookies)} cookies -> {STORAGE_PATH}")


if __name__ == "__main__":
    refresh()
