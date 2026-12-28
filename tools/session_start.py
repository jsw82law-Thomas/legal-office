import io
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

STYLE = "fluent-korean"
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
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import plugin_cleanup
            context = plugin_cleanup.run()
        except Exception as e:
            sys.stderr.write("plugin cleanup skipped: %r\n" % e)
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from check_mcp_versions import daily_report
        ver = daily_report(timeout=4.0)
        if ver:
            context += ("\n" if context else "") + ver
    except Exception as e:
        sys.stderr.write("mcp version check skipped: %r\n" % e)

    if context:
        print(json.dumps({
            "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}
        }, ensure_ascii=False))


if __name__ == "__main__":
    main()
