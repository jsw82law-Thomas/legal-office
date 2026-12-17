# -*- coding: utf-8 -*-
"""서면 작성 규칙을 단계마다 꺼내 읽게 하는 도구와 훅(2026-12-16).

이유: 서면을 시작할 때 ${CLAUDE_PLUGIN_ROOT}/rules/writing.md 전체(약 4만 자)를 한꺼번에 읽어, 점검·저장 규칙은 정작 그 단계에서 한참 전에
읽은 내용이 되었다. 대화가 요약된 뒤 다시 읽게 하는 장치도 없었다. 파일은 하나로 두고(절 제목·게이트 번호를 다른
규칙·스킬·훅이 가리킨다) 그 단계의 절만 출력하며, 읽은 기록이 없으면 그 단계의 산출 파일 저장을 막는다.

    py rule_stage.py 공통|준비|설계|작성|점검|저장|분할   그 단계의 규칙을 출력하고 읽은 기록을 남긴다(한 번에 한 단계)
    py rule_stage.py status                               이번 세션에서 읽은 단계(완료 보고의 「단계별 규칙 읽기」 줄)

훅(gates.py가 부른다)
  write    사건 workspace·output의 산출 파일을 저장할 때 그 단계의 규칙을 읽었는지 본다(STAGE_FILES).
           이미 있는 파일을 수정할 때는 그 단계나 그 뒤 단계를 읽었으면 된다(점검 단계에서 원고를 수정하는 경우 등).
  bash     사건 폴더의 한글·워드 생성 명령 전에 「저장」 단계를 읽었는지 보고, 셸 명령(리디렉션·복사 등)으로 산출 파일을
           만들 때도 write와 같이 확인한다. 이 도구의 출력을 넘기거나 자르거나 여러 단계를 한 번에 출력하는 명령은 막는다.
  compact  대화가 요약되면 읽은 기록을 무효로 하고, 다시 읽을 단계를 알린다.
  reset    새 세션에서 기록을 지운다.

도구는 규칙을 출력했는지만 확인한다. 읽은 규칙을 지켰는지는 확인하지 못한다.
절을 어느 단계에도 배정하지 않으면 「공통」에 포함되어 시작할 때 읽는 분량이 늘어난다. 새 절을 만들면 STAGES에
배정하거나 COMMON에 추가한다(시험 G7-12가 배정되지 않은 절을 찾는다).
"""
import hashlib
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from gate_common import (HWPX_GEN, case_dirs_in_command, hook_session_id, load_hook_input, resolve_path,  # noqa: E402
                         self_path, setup_io, shell_write_targets, strip_heredoc)
from style_gate import marker_path as style_marker  # noqa: E402  (같은 폴더·같은 이름 규칙을 쓴다)

setup_io()

# 단계와 그 단계에 포함되는 절(제목의 앞부분). 순서가 작성 순서이다.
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

# 다른 단계의 절에 있지만 이 단계에서도 지켜야 하는 항목: (함께 출력할 단계, 출처, 항목의 첫머리들).
# 첫머리는 writing.md에서 한 줄씩 정확히 한 번 있어야 하고, 그 줄 전체를 출력한다(없거나 여럿이면 오류, 시험 G7-12·21).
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

# 저장할 때 확인하는 산출 파일(사건 폴더 기준 경로)
STAGE_FILES = [
    ("준비", re.compile(r"^workspace/00_(?:strategy|charges|venue)(?:_[^/]*)?\.md$", re.I)),
    ("설계", re.compile(r"^workspace/(?:01_evidence_audit|02_opposing|02_prior_disposition|03_outline)(?:_[^/]*)?\.md$"
                      r"|^workspace/_작업자료/(?:사실표|논증표|자료목록|교차검토)(?:_[^/]*)?\.(?:md|txt)$", re.I)),
    ("작성", re.compile(r"^workspace/_원고/[^/]*\.md$|^workspace/03_review(?:_[^/]*)?\.md$", re.I)),
    ("점검", re.compile(r"^workspace/(?:04c_summary_match|04d_logic_check)(?:_[^/]*)?\.md$"
                      r"|^workspace/_작업자료/(?:결론검증|최종점검)(?:_[^/]*)?\.(?:md|txt)$", re.I)),
    ("저장", re.compile(r"^workspace/05_signoff(?:_[^/]*)?\.md$|^output/.+$", re.I)),
]
# 원본 대조표는 설계에서 시작해 작성·저장까지 이어 쓰므로, 처음 만들 때도 설계나 그 뒤 단계를 읽었으면 된다.
SHARED = re.compile(r"^workspace/04b_source_check(?:_[^/]*)?\.md$", re.I)
# 서면 작성 절차로 만드는 파일이 아닌 것(사건요약·서면검토 스킬의 보고 파일)
SKIP = re.compile(r"^output/(?:사건요약|서면검토)_[^/]*\.md$")
SHOW = re.compile(r"\bpy(?:thon3?)?(?:\.exe)?[\"']?\s[^|;&\n]*?rule_stage\.py[\"']?\s+[\"']?(?:%s)\b" % "|".join(NAMES))
CASE_FILE = re.compile(r"/cases/[^/]+/((?:workspace|output)/.+)$", re.I)


# ---------------- 규칙 파일 ----------------
def rules_file():
    for up in ("..", os.path.join("..", "..")):  # 배포본은 tools/의 옆, 저장소는 ${CLAUDE_PLUGIN_ROOT}/tools/의 두 단계 위
        p = os.path.abspath(os.path.join(HERE, up, "rules", "writing.md"))
        if os.path.isfile(p):
            return p
    raise RuntimeError("${CLAUDE_PLUGIN_ROOT}/rules/writing.md 를 찾지 못했다(기준 폴더: %s)" % HERE)


def sections(text):
    """제목(#~###) 단위로 나눈다. 코드 블록 안의 #은 제목으로 보지 않는다."""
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
    """STAGES에도 COMMON에도 없는 절 제목(시험에서 쓴다)."""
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


# ---------------- 읽은 기록(세션별) ----------------
# 단계마다 파일을 따로 둔다. 한 파일에 모으면 여러 단계를 동시에 읽을 때 서로의 기록을 덮어쓴다(시험 G7-20).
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
    """이번 세션에서, 대화가 요약된 뒤에, 지금의 규칙 내용으로 읽었는가."""
    r = log.get(name) or {}
    return bool(r) and not r.get("stale") and r.get("sha") == sha(stage_text(text, name))


def stage_of(path):
    """(단계, 여러 단계에서 쓰는 파일인가). 확인하지 않는 파일이면 (None, False)."""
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
    """저장 전에 읽어야 하는 단계 목록. 이미 있는 파일이면 그 단계나 그 뒤 단계를 읽었으면 된다."""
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
    """규칙을 끝까지 읽지 못하는 실행이면 그 이유를, 아니면 빈 문자열을 돌려준다."""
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


# ---------------- 명령 ----------------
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
    """첫 줄은 완료 보고에 그대로 옮긴다. 이미 마친 단계는 대화 요약 전에 읽었어도 읽은 단계로 센다."""
    sid = hook_session_id(None)
    log, text = read_log(sid), load()
    done = [n for n in NAMES if n in log]
    print("단계별 규칙 읽기: " + ("·".join(done) + " 확인" if done else "기록 없음"))
    todo = [n for n in ["공통"] + ORDER if n not in log]  # 「분할」은 서면을 분할할 때만 읽는다
    if todo:
        print("이번 세션에서 읽지 않은 단계: " + "·".join(todo))
    old = [n for n in done if not fresh(log, text, n)]
    if old:
        print("이어서 하려면 다시 읽을 단계(대화 요약이나 규칙 변경 전에 읽음): " + "·".join(old))


# ---------------- 훅 ----------------
def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))


def reason_for(what, stage, need):
    return ("[단계 규칙 게이트] %s 「%s」 단계의 산출물인데, 이번 세션에서 지금의 규칙을 읽은 기록이 없다: %s. "
            "아래 명령을 하나씩 실행해 출력된 규칙을 「[끝: …]」 표시까지 읽고, 저장할 내용이 그 규칙에 맞는지 확인한 뒤 다시 "
            "저장한다(사용자에게 묻지 않고 진행한다).\n%s" % (what, stage, "·".join(need), "\n".join(command(n) for n in need)))


def check_file(path, sid):
    """산출 파일을 저장해도 되는가. 막았으면 True."""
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
    for p in shell_write_targets(cmd, data.get("cwd") or ""):  # 셸로 workspace 산출 파일을 만드는 경우(output은 gates.py가 막는다)
        if check_file(p, hook_session_id(data)):
            return
    if not HWPX_GEN.search(cmd) or not case_dirs_in_command(cmd, data.get("cwd") or ""):
        return
    need = missing(hook_session_id(data), "저장", False)
    if need:
        deny(reason_for("사건의 한글·워드 파일은", "저장", need))


def cmd_compact(data=None):
    """대화가 요약되면 읽은 기록을 무효로 한다. 읽던 단계가 있었으면 다시 읽을 명령을 알린다."""
    data = load_hook_input(data)
    sid = hook_session_id(data)
    log = read_log(sid)
    live = sorted((n for n in log if not log[n].get("stale")), key=lambda n: log[n].get("at") or 0)
    for n in NAMES:  # 읽지 못한(깨진) 기록은 삭제한다. 남겨 두면 나중에 유효한 기록으로 읽힐 수 있다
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
