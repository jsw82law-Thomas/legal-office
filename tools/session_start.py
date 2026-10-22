# -*- coding: utf-8 -*-
"""
Claude Code SessionStart 훅.

세션이 열릴 때 output style 상태를 읽어, 첫 답변에서 사용자에게
fluent-korean output style을 적용할지 먼저 묻도록 Claude에게 지시한다.
(2026-09-18 사용자 지시: 모든 세션 맨 처음에 이 스타일 적용 여부를 자동으로 묻는다)
"""

import io
import json
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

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

    if style == STYLE and exists:
        state = f"현재 output style 설정은 '{STYLE}'이고 파일도 있다. 이 세션의 시스템 프롬프트에 그 규칙이 붙어 있다."
    elif style == STYLE:
        state = f"output style 설정은 '{STYLE}'인데 파일 {STYLE_FILE} 이 없다. 규칙이 붙지 않았다."
    else:
        state = f"현재 output style 설정은 '{style}'이다. '{STYLE}'이 붙어 있지 않다."

    context = (
        "[세션 시작 훅] 사용자 지시(2026-09-18): 모든 세션 맨 처음에 fluent-korean output style을 "
        "적용할지 먼저 묻는다. 첫 답변을 내기 전에, 다른 어떤 작업보다 먼저 이렇게 묻는다.\n"
        "반드시 AskUserQuestion 도구(선택 창)로 묻는다. 글로 묻지 않는다. "
        "선택지는 '적용한다'와 '적용하지 않는다' 두 개로 한다.\n"
        f"상태: {state}\n"
        "질문 문구: \"이 세션에 fluent-korean output style을 적용할까요?\"\n"
        "적용하겠다고 하면: 설정이 이미 fluent-korean이면 그대로 진행하고, 아니면 "
        f"~/.claude/settings.json 의 outputStyle 을 '{STYLE}'로 바꾸고, 이 세션에서는 {STYLE_FILE} 을 "
        "Read하여 그 지침을 그대로 따른다. 적용하지 않겠다고 하면 그대로 진행한다."
    )
    # MCP 패키지 새 버전 확인(하루 1회, 5초 예산, 오프라인이면 건너뜀. 2026-10-22)
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from check_mcp_versions import daily_report
        ver = daily_report(timeout=4.0)
        if ver:
            context += "\n" + ver
    except Exception as e:
        sys.stderr.write("mcp version check skipped: %r\n" % e)

    print(json.dumps({
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
