# -*- coding: utf-8 -*-
"""
Claude Code SessionStart 훅.

세션이 열릴 때 다음을 확인해, 알릴 것이 있으면 Claude에게 지시문으로 넘긴다.
- 출력 문체(fluent-korean) 설정과 파일이 갖추어져 있는지. 빠져 있으면 사용자에게 알리게 한다.
- MCP 패키지 새 버전(하루 1회).
- 문체 훅 플러그인(legal-style) 설치 여부. 없으면 설치를 제안하게 한다.

2026-09-18부터 세션마다 fluent-korean 적용 여부를 묻게 하였으나, 2026-11-19에
질문을 삭제하였다. 출력 문체에 법률 문체 규칙 절을 넣어 모든 드라이브에 적용하기로 하였고, 출력 문체는
사용자 설정으로 이미 모든 세션에 적용되어 「적용하지 않는다」를 골라도 달라지는 것이 없었다.
"""

import io
import json
import os
import sys

# 출력 객체를 새로 만들지 않고 인코딩만 바꾼다(2026-11-19 수정). 새 TextIOWrapper를 만들면, 뒤에서 불러오는
# check_mcp_versions가 gate_common.setup_io()로 출력 객체를 다시 만들 때 이 객체가 버려지면서 표준 출력이 닫혀
# 「I/O operation on closed file」로 끝났다. 그래서 2026-10-22 버전 확인을 추가한 뒤로 이 훅의 안내가 전달되지 않았다.
sys.stdout.reconfigure(encoding="utf-8")

STYLE = "fluent-korean"
# 플러그인으로 설치되면 CLAUDE_PLUGIN_ROOT 아래 output-styles/ 에, 저장소에서는 _config/output-styles/ 에 있다
_PLUGIN = os.environ.get("CLAUDE_PLUGIN_ROOT")
_ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
STYLE_FILE = (os.path.join(_PLUGIN, "output-styles", "fluent-korean.md") if _PLUGIN
              else os.path.join(_ROOT, "_config", "output-styles", "fluent-korean.md"))


def current_output_style():
    p = os.path.join(os.path.expanduser("~"), ".claude", "settings.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f).get("outputStyle") or "default"
    except Exception:
        return "(읽기 실패)"


def main():
    try:
        json.load(sys.stdin)
    except Exception:
        pass

    style = current_output_style()
    exists = os.path.exists(STYLE_FILE)

    context = ""
    if _PLUGIN:
        # 사무실 배포본(legal-office)은 설치 절차가 달라 출력 문체 안내를 하지 않는다.
        # 업데이트한 PC에 남은 옛 버전 폴더와 옛 경로를 정리한다(2026-12-15, plugin_cleanup.py).
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import plugin_cleanup
            context = plugin_cleanup.run()
        except Exception as e:
            sys.stderr.write("plugin cleanup skipped: %r\n" % e)
    elif style != STYLE:
        context = (f"[세션 시작 훅] 이 PC의 출력 문체 설정(~/.claude/settings.json outputStyle)이 '{style}'이다. "
                   f"모든 세션에 '{STYLE}'을 적용하기로 하였으므로(2026-11-19), 첫 답변에서 사용자에게 이 사실을 알리고 "
                   "설정 방법은 ONBOARDING.md를 안내한다.")
    elif not exists:
        context = (f"[세션 시작 훅] 출력 문체 설정은 '{STYLE}'인데 파일 {STYLE_FILE} 이 없어 규칙이 적용되지 않았다. "
                   "첫 답변에서 사용자에게 알리고 ONBOARDING.md의 설치 절차를 안내한다.")
    # MCP 패키지 새 버전 확인(하루 1회, 5초 예산, 오프라인이면 건너뜀. 2026-10-22)
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from check_mcp_versions import daily_report
        ver = daily_report(timeout=4.0)
        if ver:
            context += ("\n" if context else "") + ver
    except Exception as e:
        sys.stderr.write("mcp version check skipped: %r\n" % e)
    # 저장소 안 플러그인(legal-style) 설치 확인(2026-11-19). 문체 훅은 이 플러그인이 실행하므로, 설치되지 않은 PC에서는
    # 설치를 제안하게 한다. 배포본(legal-office)에는 plugin_setup.py가 없어 이 확인을 건너뛴다.
    try:
        import plugin_setup
        if not plugin_setup.plugin_enabled():
            setup = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plugin_setup.py")
            context += ("\n" if context else "") + (
                "[문체 훅 플러그인 미설치] 이 PC에는 저장소 안 플러그인 legal-style이 설치되어 있지 않거나 꺼져 있어, "
                "문체 훅(세션 시작 규칙 동기화, 답변 문체 기록, 파일 전달 전 문체 검사)이 동작하지 않는다. "
                "사용자의 첫 요청을 처리하기 전에 AskUserQuestion으로 \"이 PC에 문체 훅 플러그인을 설치할까요?\"라고 묻는다. "
                f"승낙하면 `py -I \"{setup}\" install`을 실행하고, 다음 세션부터 적용된다고 알린다."
            )
    except Exception as e:
        sys.stderr.write("plugin check skipped: %r\n" % e)

    if context:
        print(json.dumps({
            "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}
        }, ensure_ascii=False))


if __name__ == "__main__":
    main()
