# -*- coding: utf-8 -*-
"""
Claude Code Stop hook 알림 스크립트
Stop 이벤트 발생 시 Windows 토스트 알림을 표시합니다.
"""

import sys
import json

def notify(title: str, message: str):
    try:
        from winotify import Notification, audio
        toast = Notification(
            app_id="Claude Code",
            title=title,
            msg=message,
            duration="short",
        )
        toast.set_audio(audio.Default, loop=False)
        toast.show()
        return True
    except Exception as e:
        # fallback: PowerShell msg
        import subprocess
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
             f'Add-Type -AssemblyName System.Windows.Forms; '
             f'$n=New-Object System.Windows.Forms.NotifyIcon; '
             f'$n.Icon=[System.Drawing.SystemIcons]::Information; '
             f'$n.Visible=$true; '
             f'$n.ShowBalloonTip(4000,"{title}","{message}",[System.Windows.Forms.ToolTipIcon]::Info); '
             f'Start-Sleep 2; $n.Dispose()'],
            creationflags=0x08000000  # CREATE_NO_WINDOW
        )
        return False


def main():
    # Stop hook에서 stdin으로 JSON 이벤트 데이터가 들어옴
    try:
        data = json.load(sys.stdin)
        stop_reason = data.get("stop_reason", "")
        session_id = data.get("session_id", "")
    except Exception:
        data = {}
        stop_reason = ""

    title = "Claude Code"

    if stop_reason == "error":
        message = "오류가 발생했습니다. 확인이 필요합니다."
    elif stop_reason == "interrupted":
        message = "작업이 중단되었습니다."
    else:
        message = "작업이 완료되었습니다. 확인해 주세요."

    notify(title, message)
    sys.exit(0)


if __name__ == "__main__":
    main()
