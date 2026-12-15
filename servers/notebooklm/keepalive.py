"""NotebookLM 쿠키 keepalive — Windows 작업 스케줄러용.

5분마다 실행하여 __Secure-1PSIDTS 쿠키를 RotateCookies로 갱신.
MCP 서버 프로세스가 죽어도 쿠키가 만료되지 않도록 한다.
"""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

import httpx

STORAGE_PATH = Path(
    os.environ.get(
        "NLM_STORAGE_PATH",
        Path.home() / ".notebooklm" / "profiles" / "default" / "storage_state.json",
    )
)

ROTATE_URL = "https://accounts.google.com/RotateCookies"
NLM_URL = "https://notebooklm.google.com/"


def load_cookies() -> list[dict]:
    with open(STORAGE_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("cookies", [])


def save_cookies(cookies: list[dict]):
    existing = {"cookies": [], "origins": []}
    if STORAGE_PATH.exists():
        try:
            with open(STORAGE_PATH, "r", encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            pass
    existing["cookies"] = cookies
    with open(STORAGE_PATH, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)


def cookies_to_httpx(cookie_list: list[dict]) -> httpx.Cookies:
    jar = httpx.Cookies()
    for c in cookie_list:
        jar.set(c["name"], c["value"], domain=c.get("domain", ""), path=c.get("path", "/"))
    return jar


async def rotate():
    cookie_list = load_cookies()
    if not cookie_list:
        print("No cookies in storage_state.json", file=sys.stderr)
        return False

    jar = cookies_to_httpx(cookie_list)

    sidts = None
    for c in cookie_list:
        if c["name"] == "__Secure-1PSIDTS":
            sidts = c["value"]
            break

    if not sidts:
        print("__Secure-1PSIDTS not found", file=sys.stderr)
        return False

    async with httpx.AsyncClient(cookies=jar, follow_redirects=False, timeout=30) as client:
        # RotateCookies POST
        try:
            resp = await client.post(
                ROTATE_URL,
                content=sidts,
                headers={
                    "Content-Type": "application/x-protobuf",
                },
            )
        except Exception as e:
            print(f"RotateCookies failed: {e}", file=sys.stderr)
            return False

        # 응답에서 Set-Cookie 추출
        new_sidts = None
        for header_val in resp.headers.get_list("set-cookie"):
            if "__Secure-1PSIDTS=" in header_val:
                val = header_val.split("__Secure-1PSIDTS=")[1].split(";")[0]
                if val and val != sidts:
                    new_sidts = val
                    break

        if new_sidts:
            for c in cookie_list:
                if c["name"] == "__Secure-1PSIDTS":
                    c["value"] = new_sidts
                    c["expires"] = int(time.time()) + 86400
                    break
            save_cookies(cookie_list)
            print(f"Rotated __Secure-1PSIDTS successfully")
            return True
        else:
            # 갱신 불필요하거나 실패 — 헬스체크로 유효성 확인
            try:
                check = await client.get(NLM_URL, follow_redirects=False)
                if check.status_code in (200, 302):
                    redirected = check.headers.get("location", "")
                    if "accounts.google.com" in redirected:
                        print("Cookies expired — need re-login", file=sys.stderr)
                        return False
                print(f"Cookies still valid (status {check.status_code})")
                return True
            except Exception as e:
                print(f"Health check failed: {e}", file=sys.stderr)
                return False


def main():
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    result = asyncio.run(rotate())
    sys.exit(0 if result else 1)


if __name__ == "__main__":
    main()
