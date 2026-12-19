# -*- coding: utf-8 -*-
"""
자료 확인 게이트 + NLM 질의 강제 게이트.

2026-10-22 개편: 사건 자료는 이 PC의 파일을 직접 읽는 것이 기본형이 되었다(sources.json, preprocess.py).
sources.json이 있는 사건은 write 게이트가 ① 모든 자료의 텍스트가 만들어졌는지 ② 증거 전수 점검표
(workspace/01_evidence_audit.md) 행 수가 자료 수 이상인지를 본다. 아래의 NotebookLM 관련 동작은
NotebookLM을 보조로 쓸 때(사용자 지시)와 sources.json이 없는 옛 NLM 연결 사건에만 적용된다.
파일 이름은 훅 설정(.claude/settings.json·배포본 hooks.json)이 가리키므로 바꾸지 않는다.

NLM 질의 강제 게이트 (2026-09-24, 재발 방지).

목적: 질의 없이 소스 전문만 내려받아 읽으면 전문에 포함되지 않은 캡처 내용을 놓칠 수 있다. 규칙(${CLAUDE_PLUGIN_ROOT}/rules/writing.md 전제
원칙)만으로는 막지 못했으므로 훅으로 강제한다.

동작
  bash   (PreToolUse: Bash|PowerShell)
         notebooklm 라이브러리 직접 호출(NotebookLMClient·get_fulltext·storage_state
         읽기·NLM 이미지 주소 내려받기)을 막는다. 인증 유지 명령
         (`-m notebooklm login|auth`)은 허용한다.
         NLM 연결 사건에서 서면·개요 HWPX 생성 스크립트(gen_hwpx.py)를 돌릴 때도
         아래 write 와 같은 조건을 본다.
  write  (PreToolUse: Write|Edit|MultiEdit)
         ① 라이브러리 직접 호출 코드를 파일로 쓰는 것을 막는다(_system/notebooklm-mcp 제외).
         ② sources.json 사건의 workspace/03_outline*, workspace/04*, output/ 에 쓰기 전에
            모든 자료의 텍스트가 '완료'이고 증거 전수 점검표 행 수가 자료 수 이상인지 확인한다.
            notebook.json만 있는 옛 NLM 연결 사건은 sources.json으로 옮기기 전에는 막는다(2026-11-19).
  source (PreToolUse: mcp__notebooklm__nlm_get_source_page_image|nlm_get_source_text|nlm_find_in_source)
         원문 열람 도구(쪽 이미지·전문·발췌)는 같은 소스를 먼저 nlm_ask 계열로 질의한
         기록이 있을 때만 허용한다. 원문은 질의 답을 검증하는 데 쓰고, 질의를 대신하지 않는다
         (2026-09-24: 우회 전면 차단 대신 '질의 → 원문 검증' 순서 강제).
  log    (PostToolUse: mcp__notebooklm__.*)
         NLM MCP 도구 호출을 해당 사건 workspace/_nlm_query_log.jsonl 에 남긴다.
  check  py nlm_gate.py check --case <사건 폴더>
"""

import argparse
import datetime
import glob
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_common import setup_io, HWPX_GEN, load_hook_input, self_path, project_root, case_dirs_in_command  # noqa: E402

setup_io()

SELF = self_path("nlm_gate.py")
ROOT = project_root()

AUDIT = "01_evidence_audit.md"
LOG = "_nlm_query_log.jsonl"
ASK_TOOLS = ("nlm_ask", "nlm_ask_detailed")

BYPASS = re.compile(
    r"NotebookLMClient|get_fulltext|from\s+notebooklm\s+import|import\s+notebooklm"
    r"|storage_state\.json|googleusercontent\.com/notebooklm|\.sources\.(list|get)\(",
    re.IGNORECASE)
AUTH_OK = re.compile(r"-m\s+notebooklm\s+(login|auth)\b", re.IGNORECASE)


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}},
                     ensure_ascii=False))


BYPASS_MSG = (
    "[NLM 질의 게이트] notebooklm 라이브러리를 직접 호출해 소스 전문·이미지를 내려받는 것은 금지되어 있다"
    "(2026-09-24). 전문 덤프에는 NLM이 실제로 색인한 내용이 다 들어 있지 않아, 이것으로 질의를 "
    "대신하면 자료를 빠뜨리고 'NLM이 모른다'는 틀린 단정을 하게 된다. 사실관계는 MCP 도구 nlm_ask·"
    "nlm_ask_detailed·nlm_followup 으로 조회하고, 원본 대조는 nlm_find_in_source(텍스트)와 "
    "nlm_get_source_page_image(스캔·캡처 쪽 이미지)로 한다. 두 도구는 같은 소스를 먼저 질의한 뒤에 열린다. "
    "인증 유지(`py -m notebooklm login`)만 예외다. 정말 필요하면 사용자에게 이유를 말하고 승인을 받는다.")


# ---------------- 사건·로그 ----------------
def case_dir_of(path):
    norm = os.path.abspath(path).replace("\\", "/")
    m = re.search(r"^(.*/cases/[^/]+)/", norm, re.IGNORECASE)
    return m.group(1) if m else None


def notebook(case_dir):
    p = os.path.join(case_dir, "notebook.json")
    if not os.path.exists(p):
        return None
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None


def case_of_notebook(nb_id):
    for p in glob.glob(os.path.join(ROOT, "cases", "*", "notebook.json")):
        try:
            if json.load(open(p, encoding="utf-8")).get("notebook_id") == nb_id:
                return os.path.dirname(p)
        except Exception:
            pass
    return None


def queried_sources(case_dir):
    p = os.path.join(case_dir, "workspace", LOG)
    ids = set()
    if not os.path.exists(p):
        return ids
    for ln in open(p, encoding="utf-8"):
        try:
            r = json.loads(ln)
        except Exception:
            continue
        if r.get("tool") in ASK_TOOLS and r.get("ok"):
            for s in (r.get("source_ids") or "").split(","):
                if s.strip():
                    ids.add(s.strip())
    return ids


def audit_rows(case_dir):
    """증거 전수 점검표의 데이터 행 수. 머리글 칸에 '파일명'이 있는 표(${CLAUDE_PLUGIN_ROOT}/rules/writing.md 게이트 2 형식)만 센다.
    2026-11-19 수정: 전에는 파일 안의 모든 표 줄을 세어, 점검표가 1행뿐이어도 같은 파일의 다른 표 행으로
    자료 수를 채워 통과했다(시험 G2-3). 점검표를 여러 개로 나눈 경우(권별 등)는 모두 더한다."""
    p = os.path.join(case_dir, "workspace", AUDIT)
    if not os.path.exists(p):
        return None
    sep = re.compile(r"^\s*\|[\s\-:|]+\|\s*$")
    count, in_audit = 0, False
    for ln in open(p, encoding="utf-8").read().splitlines():
        s = ln.strip()
        if not s.startswith("|"):
            in_audit = False  # 표가 끝남
            continue
        if sep.match(ln):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if "파일명" in cells:
            in_audit = True  # 점검표 머리글
            continue
        if in_audit and any(cells):
            count += 1
    return count


def sources(case_dir):
    p = os.path.join(case_dir, "sources.json")
    if not os.path.exists(p):
        return None
    try:
        return json.load(open(p, encoding="utf-8")).get("sources") or []
    except Exception:
        return []


# 2026-12-19: 의뢰인 메모·진술서를 문장마다 자료와 대조한 표(${CLAUDE_PLUGIN_ROOT}/rules/writing.md 게이트 2 제6항). 가상 서면 시험에서
# 금액만 대조하고 날짜가 틀린 의뢰인 진술(「5월 30일에 5억 다 보냈다」, 실제로는 이틀에 나누어 송금)을 보고하지 않았다.
# 자료 이름이나 경로에 「의뢰인」이 있으면 그 자료를 의뢰인 진술로 본다.
CLIENT = re.compile(r"의뢰인")
CLIENT_HEAD = "| 의뢰인 진술 |"


def client_table_ok(case_dir):
    """01_evidence_audit.md에 「| 의뢰인 진술 |」로 시작하는 표가 있고 데이터 행이 한 줄 이상인가."""
    p = os.path.join(case_dir, "workspace", AUDIT)
    if not os.path.exists(p):
        return False
    on, sep = False, re.compile(r"^\s*\|[\s\-:|]+\|\s*$")
    for ln in open(p, encoding="utf-8").read().splitlines():
        s = ln.strip()
        if s.startswith(CLIENT_HEAD):
            on = True
            continue
        if not s.startswith("|"):
            on = False
            continue
        if on and not sep.match(s) and any(c.strip() for c in s.strip("|").split("|")):
            return True
    return False


def local_verdict(case_dir, srcs):
    """자료 직접 확인형 사건(sources.json): 모든 자료의 텍스트가 있고 증거 전수 점검표가 자료 수만큼 찼는가.
    의뢰인 진술 자료가 있으면 그 진술을 자료와 대조한 표도 있는가."""
    why = []
    if not srcs:
        why.append("sources.json에 등록된 자료가 없다")
    pending = [s.get("id", "?") for s in srcs if s.get("status") != "완료"]
    if pending:
        why.append("텍스트를 아직 만들지 않은 자료 %d개(예: %s)" % (len(pending), ", ".join(pending[:3])))
    rows = audit_rows(case_dir)
    if rows is None:
        why.append("workspace/%s(증거 전수 점검, 게이트 2)가 없다" % AUDIT)
    elif rows < len(srcs):
        why.append("증거 전수 점검표 행 수 %d < 자료 수 %d" % (rows, len(srcs)))
    client = [s.get("id", "?") for s in srcs if CLIENT.search("%s %s" % (s.get("title") or "", s.get("path") or ""))]
    if client and rows is not None and not client_table_ok(case_dir):
        why.append("의뢰인 진술 자료(%s)가 있는데 workspace/%s에 의뢰인 진술 대조표가 없다. 진술을 한 문장씩 나누어 "
                   "날짜·금액·횟수·사람·행위를 자료와 대조한 표(%s 대조 자료 | 결과 |)를 둔다(게이트 2 제6항)"
                   % (", ".join(client[:3]), AUDIT, CLIENT_HEAD))
    return (not why), "; ".join(why)


def verdict(case_dir):
    srcs = sources(case_dir)
    if srcs is not None:  # 2026-10-22부터 기본형. NotebookLM은 보조
        return local_verdict(case_dir, srcs)
    nb = notebook(case_dir)
    if not nb:
        return True, ""
    # 2026-11-19: 옛 NLM 연결 사건(notebook.json만)은 서면을 쓰기 전에 sources.json으로 옮긴다
    # (${CLAUDE_PLUGIN_ROOT}/rules/structure.md '옛 NLM 연결 사건'). 아래 옛 질의 조건은 쓰지 않는다. NotebookLM은 사용자가
    # 지시할 때만 쓰는데, 옛 조건은 NLM 질의를 요구해 규칙끼리 어긋났다(규칙 시험 2026-11-18).
    return False, "옛 NLM 연결 사건이다(sources.json 없음, notebook.json만 있음)"
    need = int(nb.get("source_count") or 0)
    why = []
    rows = audit_rows(case_dir)
    if rows is None:
        why.append("workspace/%s(증거 전수 점검, 게이트 2)가 없다" % AUDIT)
    elif rows < need:
        why.append("증거 전수 점검표 행 수 %d < 소스 수 %d" % (rows, need))
    qs = queried_sources(case_dir)
    valid = set(nb.get("source_ids") or [])
    if valid:  # 실제 소스 ID와 겹치는 것만 센다(오타 ID로 통과하는 것 방지)
        qs &= valid
        missing = sorted(valid - qs)
        if missing:
            why.append("아직 질의하지 않은 소스 ID %d개(예: %s)" % (len(missing), ", ".join(missing[:3])))
    else:
        why.append("notebook.json에 source_ids 목록이 없다(nlm_list_sources로 채울 것)")
    q = len(qs)
    if q < need:
        why.append("source_ids를 지정한 nlm_ask 질의로 확인한 소스 %d개 < 소스 수 %d개" % (q, need))
    return (not why), "; ".join(why)


# 2026-11-19: workspace 하위 폴더(분할 모드 서면1_{쟁점}/ 등)의 개요·점검 기록도 막는다. 전에는 workspace 바로 아래만
# 보아 하위 폴더에서는 점검표 없이 개요를 쓸 수 있었다(시험 G2-5).
GATED = re.compile(r"/workspace/(?:[^/]+/)*(03_outline[^/]*|04[^/]*)$|/output/", re.IGNORECASE)


def gate_msg(why, case_dir=None):
    if case_dir and sources(case_dir) is not None:
        return ("[자료 확인 게이트] 개요·서면을 쓰기 전에 사건 자료를 모두 확인해야 한다. " + why +
                ". ① `py " + self_path("preprocess.py") + " <사건 폴더>`로 자료마다 텍스트를 만들고"
                "(--status 로 상태 확인), ② 자료마다 텍스트를 읽어 workspace/" + AUDIT + " 표(| 파일명 | 자료 유형 | "
                "이 서면 용도 | 미사용이면 사유 | 수치 요약 |, ${CLAUDE_PLUGIN_ROOT}/rules/writing.md 게이트 2)를 자료 수만큼 채운 뒤 진행한다. "
                "상태 확인: `py " + SELF + " check --case <사건 폴더>`.")
    if case_dir and notebook(case_dir):
        return ("[자료 확인 게이트] " + why + ". 개요·서면을 쓰기 전에 원본을 sources.json에 등록해 기본형으로 옮긴다"
                "(${CLAUDE_PLUGIN_ROOT}/rules/structure.md '옛 NLM 연결 사건'). `py " + self_path("preprocess.py") + " <사건 폴더> --add <파일|폴더>`로 "
                "이번 문서에 필요한 자료부터 등록할 수 있고, 등록하지 않은 자료의 범위는 workspace/" + AUDIT + " 머리에 기재한다.")
    return ("[NLM 질의 게이트] NLM 연결 사건의 개요·서면을 쓰기 전에 노트북 질의를 먼저 해야 한다. " + why +
            ". ${CLAUDE_PLUGIN_ROOT}/rules/writing.md 자료 확인 원칙에 따라 ① 소스마다 source_ids를 지정해 nlm_ask 로 내용을 확인하고"
            "(반복 상세화), ② 그 결과로 workspace/" + AUDIT + " 표(| 파일명 | 자료 유형 | 이 서면 용도 | 미사용이면 사유 | 수치 요약 |)를 "
            "소스 수만큼 채운 뒤 진행한다. 상태 확인: `py " + SELF + " check --case <사건 폴더>`.")


# ---------------- 명령 ----------------
def cmd_bash(data=None):
    data = load_hook_input(data)
    cmd = (data.get("tool_input") or {}).get("command", "") or ""
    if BYPASS.search(cmd) and not AUTH_OK.search(cmd):
        # MCP 서버 자체를 고치는 작업(파일 편집)은 Write/Edit로 하므로 여기서는 실행만 본다
        deny(BYPASS_MSG)
        return
    if HWPX_GEN.search(cmd):  # 한글·워드 파일 생성 명령(네 게이트 공통 목록, 2026-10-22)
        # 2026-11-19: 다른 게이트와 같이 명령과 작업 폴더(cwd)에서 사건 폴더를 찾는다. 전에는 명령에 드라이브 문자로
        # 시작하는 절대 경로가 있을 때만 보아, 사건 폴더에서 상대 경로로 실행하면 검사하지 않았다(시험 G2-7).
        for cd in sorted(case_dirs_in_command(cmd, data.get("cwd") or "")):
            ok, why = verdict(cd)
            if not ok:
                deny(gate_msg(why, cd))
                return


def cmd_write(data=None):
    data = load_hook_input(data)
    ti = data.get("tool_input") or {}
    path = (ti.get("file_path") or "").replace("\\", "/")
    content = (ti.get("content") or "") + (ti.get("new_string") or "")
    for e in ti.get("edits") or []:
        content += e.get("new_string") or ""
    is_code = re.search(r"\.(py|pyw|js|mjs|ts|ps1|sh|bat|cmd|ipynb)$", path, re.I)
    if is_code and BYPASS.search(content) and "/${CLAUDE_PLUGIN_ROOT}/servers/notebooklm/" not in path \
            and not path.endswith("/${CLAUDE_PLUGIN_ROOT}/tools/nlm_gate.py"):
        deny(BYPASS_MSG)
        return
    if not GATED.search(path):
        return
    case_dir = case_dir_of(path)
    if not case_dir:
        return
    ok, why = verdict(case_dir)
    if not ok:
        deny(gate_msg(why, case_dir))


SOURCE_MSG = (
    "[NLM 질의 게이트] 원문 열람 도구(%s)는 같은 소스를 먼저 nlm_ask·nlm_ask_detailed 로 질의한 뒤에만 "
    "쓴다. 이 소스(%s)는 아직 source_ids 를 지정한 질의 기록이 없다. 먼저 이 소스를 지정해 질의하고, "
    "그 답의 숫자·문언을 검증할 때 원문을 연다(${CLAUDE_PLUGIN_ROOT}/rules/writing.md 원본 대조 원칙).")


def cmd_source(data=None):
    data = load_hook_input(data)
    tool = (data.get("tool_name") or "").split("__")[-1]
    ti = data.get("tool_input") or {}
    nb_id, src = ti.get("notebook_id"), (ti.get("source_id") or "").strip()
    if not nb_id or not src:
        return
    case_dir = case_of_notebook(nb_id)
    if not case_dir:
        return
    if src not in queried_sources(case_dir):
        deny(SOURCE_MSG % (tool, src))


def cmd_log(data=None):
    data = load_hook_input(data)
    tool = (data.get("tool_name") or "").split("__")[-1]
    ti = data.get("tool_input") or {}
    nb_id = ti.get("notebook_id")
    if not nb_id:
        return
    case_dir = case_of_notebook(nb_id)
    if not case_dir:
        return
    resp = data.get("tool_response")
    text = json.dumps(resp, ensure_ascii=False) if not isinstance(resp, str) else resp
    ok = bool(text) and not re.search(r'"error"|Authentication expired|rate limit|Traceback', text[:400], re.I)
    # 빈 답변("answer": "")은 확인으로 세지 않는다(JSON이 한 번 더 문자열로 감싸져 올 수 있어 역슬래시를 허용)
    if re.search(r'answer\\*"\s*:\s*\\*"\\*"', text):
        ok = False
    rec = {"ts": datetime.datetime.now().isoformat(timespec="seconds"), "tool": tool,
           "source_ids": ti.get("source_ids") or ti.get("source_id") or "",
           "question": (ti.get("question") or ti.get("keyword") or "")[:300], "ok": ok}
    os.makedirs(os.path.join(case_dir, "workspace"), exist_ok=True)
    with open(os.path.join(case_dir, "workspace", LOG), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def cmd_check(args):
    case_dir = os.path.abspath(args.case)
    ok, why = verdict(case_dir)
    srcs = sources(case_dir)
    if srcs is not None:
        print("자료 직접 확인형: 자료 %d개 / 텍스트 완료 %d개 / 점검표 행: %s" % (
            len(srcs), sum(s.get("status") == "완료" for s in srcs), audit_rows(case_dir)))
        print("통과" if ok else "불통과: " + why)
        sys.exit(0 if ok else 1)
    nb = notebook(case_dir) or {}
    qs = queried_sources(case_dir)
    if nb.get("source_ids"):
        qs &= set(nb["source_ids"])
    print("소스 수:", nb.get("source_count"), "/ 질의로 확인한 소스:", len(qs),
          "/ 점검표 행:", audit_rows(case_dir))
    print("통과" if ok else "불통과: " + why)
    sys.exit(0 if ok else 1)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("bash", "write", "source", "log"):
        sub.add_parser(c)
    c = sub.add_parser("check")
    c.add_argument("--case", required=True)
    args = ap.parse_args()
    try:
        {"bash": cmd_bash, "write": cmd_write, "source": cmd_source,
         "log": cmd_log}.get(args.cmd, lambda: cmd_check(args))()
    except SystemExit:
        raise
    except Exception as e:  # 훅 오류로 작업 전체가 멈추지 않게 하되 흔적은 남긴다
        sys.stderr.write("nlm_gate error: %s\n" % e)


if __name__ == "__main__":
    main()
