import hashlib
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from gate_common import (HWPX_GEN, case_dirs_in_command, hook_session_id, load_hook_input, resolve_path,
                         self_path, setup_io, shell_write_targets, strip_heredoc)
from style_gate import marker_path as style_marker

setup_io()

STAGES = [
    ("준비", ["### 게이트 0 —", "### 양식 로드", "### 게이트 1 —"]),
    ("설계", ["### 게이트 2 —", "### 게이트 3 —", "### 설계 —"]),
    ("작성", ["### 작성 — 섹션 루프"]),
    ("점검", ["### 전체 점검 —"]),
    ("저장", ["### 게이트 10 —", "### 게이트 11 —", "## 7.", "## 8.", "### 완성 판정서", "### 완료 보고",
            "### 서면 완성 뒤"]),
    ("분할", ["## 6."]),
]
COMMON = ["# 서면 작성 절차", "## 1.", "### 변호사 모드", "### 메인 단일 컨텍스트", "### 서면 길이와 관계없이",
          "### 필수 선행 독서", "### 자료 확인 원칙", "### 원본 대조 원칙", "### 사실의 세 갈래", "### 판례 검색 승인",
          "### 작성 도중 자료가", "### 이미 넘긴 문서를", "## 2.", "## 3.", "## 4.", "## 5."]
ORDER = ["준비", "설계", "작성", "점검", "저장"]
NAMES = ["공통"] + [n for n, _ in STAGES]

CARRY = [
    (("공통",), "게이트 9 「삭제 금지」", ["3. **삭제 금지**:"]),
    (("준비",), "6절 서면 분할 모드", ["- **진입 판단**:", "- **분할 단위**:"]),
    (("설계",), "게이트 5 판시 사실관계 병기", ["- **판시 유형**:", "- **판례 Level**:"]),
    (("설계", "작성"), "게이트 10 원본 대조 완결", ["3. 표 형식은 ", "4. 원고를 수정하면 달라진 항목을"]),
    (("설계", "작성"), "전체 점검 「논리 점검」, 논리 점검 대상 사건", ["**점검 항목**: A "]),
    (("작성",), "게이트 3 상대방 주장 맵핑", ["**본문 인용 규칙(규칙 #28)**:"]),
    (("작성",), "전체 점검 「요지 대조」", ["3. 범죄명마다 ", "4. 본문에만 있는 범죄명은"]),
    (("작성", "점검", "저장"), "설계", ["**아웃라인 = 최소 기재량**:", "**아웃라인 우선 참조**:"]),
]

STAGE_FILES = [
    ("준비", re.compile(r"^workspace/00_(?:strategy|charges|venue)(?:_[^/]*)?\.md$", re.I)),
    ("설계", re.compile(r"^workspace/(?:01_evidence_audit|02_opposing|02_prior_disposition|03_outline)(?:_[^/]*)?\.md$"
                      r"|^workspace/_작업자료/(?:사실표|논증표|자료목록|교차검토)(?:_[^/]*)?\.(?:md|txt)$", re.I)),
    ("작성", re.compile(r"^workspace/_원고/[^/]*\.md$|^workspace/03_review(?:_[^/]*)?\.md$", re.I)),
    ("점검", re.compile(r"^workspace/(?:04c_summary_match|04d_logic_check)(?:_[^/]*)?\.md$"
                      r"|^workspace/_작업자료/(?:결론검증|최종점검)(?:_[^/]*)?\.(?:md|txt)$", re.I)),
    ("저장", re.compile(r"^workspace/05_signoff(?:_[^/]*)?\.md$|^output/.+$", re.I)),
]
SHARED = re.compile(r"^workspace/04b_source_check(?:_[^/]*)?\.md$", re.I)
SKIP = re.compile(r"^output/(?:사건요약|서면검토)_[^/]*\.md$")
SHOW = re.compile(r"\bpy(?:thon3?)?(?:\.exe)?[\"']?\s[^|;&\n]*?rule_stage\.py[\"']?\s+[\"']?(?:%s)\b" % "|".join(NAMES))
CASE_FILE = re.compile(r"/cases/[^/]+/((?:workspace|output)/.+)$", re.I)


def rules_file():
    for up in ("..", os.path.join("..", "..")):
        p = os.path.abspath(os.path.join(HERE, up, "rules", "writing.md"))
        if os.path.isfile(p):
            return p
    raise RuntimeError("${CLAUDE_PLUGIN_ROOT}/rules/writing.md 를 찾지 못했다(기준 폴더: %s)" % HERE)


def sections(text):
    out, cur, fence = [], [], False
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("```"):
            fence = not fence
        if not fence and re.match(r"#{1,3} ", line) and cur:
            out.append("".join(cur))
            cur = []
        cur.append(line)
    out.append("".join(cur))
    return out


def owner(sec):
    head = sec.split("\n", 1)[0]
    for name, heads in STAGES:
        if any(head.startswith(h) for h in heads):
            return name
    return "공통"


def unassigned(text):
    return [s.split("\n", 1)[0] for s in sections(text)
            if owner(s) == "공통" and not any(s.startswith(h) for h in COMMON)]


def stage_text(text, name):
    body = "".join(s for s in sections(text) if owner(s) == name)
    if not body.strip():
        raise RuntimeError("${CLAUDE_PLUGIN_ROOT}/rules/writing.md 에서 「%s」 단계의 절을 찾지 못했다(절 제목이 변경되었는지 확인한다)" % name)
    extra = ""
    for stages, src, heads in CARRY:
        if name not in stages:
            continue
        extra += "\n(%s)\n" % src
        for h in heads:
            found = [ln for ln in text.splitlines() if ln.startswith(h)]
            if len(found) != 1:
                raise RuntimeError("${CLAUDE_PLUGIN_ROOT}/rules/writing.md 에서 %s 항목(「%s」)이 %d곳이다(한 곳이어야 한다)" % (src, h.strip(), len(found)))
            extra += found[0] + "\n"
    if extra:
        body = body.rstrip("\n") + "\n\n**다른 단계의 절에 있지만 이 단계에서도 지킬 항목**\n" + extra
    return body


def load():
    with open(rules_file(), encoding="utf-8") as f:
        return f.read()


def sha(t):
    return hashlib.sha256(t.encode("utf-8")).hexdigest()[:16]


def log_path(sid, name):
    return style_marker(sid)[:-len(".json")] + ".stage-%d.json" % NAMES.index(name)


def read_log(sid):
    out = {}
    for n in NAMES:
        try:
            with open(log_path(sid, n), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            out[n] = d
    return out


def write_log(sid, name, rec):
    with open(log_path(sid, name), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False)


def fresh(log, text, name):
    r = log.get(name) or {}
    return bool(r) and not r.get("stale") and r.get("sha") == sha(stage_text(text, name))


def stage_of(path):
    m = CASE_FILE.search(path.replace("\\", "/"))
    if not m or SKIP.search(m.group(1)):
        return None, False
    if SHARED.search(m.group(1)):
        return "설계", True
    for stage, rx in STAGE_FILES:
        if rx.search(m.group(1)):
            return stage, False
    return None, False


def missing(sid, stage, exists):
    log, text = read_log(sid), load()
    need = [] if fresh(log, text, "공통") else ["공통"]
    ok = ORDER[ORDER.index(stage):] if exists else [stage]
    if not any(fresh(log, text, s) for s in ok):
        need.append(stage)
    return need


def command(name):
    p = self_path("rule_stage.py")
    return "py %s %s" % ('"%s"' % p if " " in p else p, name)


def bad_show(cmd):
    c = re.sub(r"2>&1|2>>?\s*[^\s;|&]+", " ", strip_heredoc(cmd)).replace("||", ";")
    runs = list(SHOW.finditer(c))
    if len(runs) > 1:
        return "한 명령에서 여러 단계를 출력하면 출력이 길어져 일부가 표시되지 않을 수 있다. 한 번에 한 단계만 실행한다."
    for m in runs:
        rest = re.split(r"&&|[;\n]", c[m.end():], maxsplit=1)[0]
        if re.search(r"[|>]", rest) or re.search(r"(?:\$\(|`|<\(|=\s*&?)\s*$", c[:m.start()]):
            return ("출력을 파일·변수로 넘기거나 일부만 잘라 보면, 규칙을 읽지 않았는데 읽은 기록만 남는다. "
                    "명령을 그대로 실행해 「[끝: …]」 표시까지 읽는다.")
    return ""


def cmd_show(name):
    text = load()
    body = stage_text(text, name)
    print("[서면 작성 규칙: %s] ${CLAUDE_PLUGIN_ROOT}/rules/writing.md의 해당 절\n" % name)
    print(body.rstrip("\n"))
    if name == "공통":
        nxt = "이어서 %s (스킬 없이 쓰는 문서는 범위를 정한 뒤 %s)" % (command("준비"), command("설계"))
    elif name in ORDER[:-1]:
        nxt = "이 단계를 마치고 다음 단계를 시작할 때: " + command(ORDER[ORDER.index(name) + 1])
    else:
        nxt = ""
    write_log(hook_session_id(None), name, {"sha": sha(body), "at": time.time()})
    print("\n[끝: %s] %s" % (name, nxt))


def cmd_status():
    sid = hook_session_id(None)
    log, text = read_log(sid), load()
    done = [n for n in NAMES if n in log]
    print("단계별 규칙 읽기: " + ("·".join(done) + " 확인" if done else "기록 없음"))
    todo = [n for n in ["공통"] + ORDER if n not in log]
    if todo:
        print("이번 세션에서 읽지 않은 단계: " + "·".join(todo))
    old = [n for n in done if not fresh(log, text, n)]
    if old:
        print("이어서 하려면 다시 읽을 단계(대화 요약이나 규칙 변경 전에 읽음): " + "·".join(old))


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))


def reason_for(what, stage, need):
    return ("[단계 규칙 게이트] %s 「%s」 단계의 산출물인데, 이번 세션에서 지금의 규칙을 읽은 기록이 없다: %s. "
            "아래 명령을 하나씩 실행해 출력된 규칙을 「[끝: …]」 표시까지 읽고, 저장할 내용이 그 규칙에 맞는지 확인한 뒤 다시 "
            "저장한다(사용자에게 묻지 않고 진행한다).\n%s" % (what, stage, "·".join(need), "\n".join(command(n) for n in need)))


def check_file(path, sid):
    stage, shared = stage_of(path)
    if not stage:
        return False
    need = missing(sid, stage, shared or os.path.exists(path))
    if need:
        deny(reason_for("%s 파일은" % os.path.basename(path), stage, need))
    return bool(need)


def cmd_write(data=None):
    data = load_hook_input(data)
    path = (data.get("tool_input") or {}).get("file_path") or ""
    if path:
        check_file(resolve_path(path, data.get("cwd") or ""), hook_session_id(data))


def cmd_bash(data=None):
    data = load_hook_input(data)
    cmd = (data.get("tool_input") or {}).get("command", "") or ""
    why = bad_show(cmd)
    if why:
        deny("[단계 규칙 게이트] " + why)
        return
    for p in shell_write_targets(cmd, data.get("cwd") or ""):
        if check_file(p, hook_session_id(data)):
            return
    if not HWPX_GEN.search(cmd) or not case_dirs_in_command(cmd, data.get("cwd") or ""):
        return
    need = missing(hook_session_id(data), "저장", False)
    if need:
        deny(reason_for("사건의 한글·워드 파일은", "저장", need))


def cmd_compact(data=None):
    data = load_hook_input(data)
    sid = hook_session_id(data)
    log = read_log(sid)
    live = sorted((n for n in log if not log[n].get("stale")), key=lambda n: log[n].get("at") or 0)
    for n in NAMES:
        if n in log:
            write_log(sid, n, dict(log[n], stale=True))
        elif os.path.exists(log_path(sid, n)):
            os.remove(log_path(sid, n))
    if not live:
        return
    again = ["공통"] + [n for n in live[-1:] if n != "공통"] + (["분할"] if "분할" in live[:-1] else [])
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": (
        "대화가 요약되어 앞에서 읽은 서면 작성 규칙의 세부가 누락되었을 수 있다. 서면 작업을 이어서 하면 먼저 아래 명령으로 "
        "규칙을 다시 읽는다(마지막으로 읽은 단계: %s). 세부 규칙 ${CLAUDE_PLUGIN_ROOT}/rules/writing_rules.md도 다시 읽는다.\n%s"
        % (live[-1], "\n".join(command(n) for n in again)))}},
        ensure_ascii=False))


def cmd_reset(data=None):
    data = load_hook_input(data)
    for p in {log_path(sid, n) for sid in (hook_session_id(data), None) for n in NAMES}:
        try:
            os.remove(p)
        except FileNotFoundError:
            pass


def main():
    arg = sys.argv[1] if len(sys.argv) == 2 else ""
    if arg in NAMES:
        cmd_show(arg)
    elif arg == "status":
        cmd_status()
    else:
        sys.stderr.write("사용법: py rule_stage.py %s|status (한 번에 한 단계)\n" % "|".join(NAMES))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
