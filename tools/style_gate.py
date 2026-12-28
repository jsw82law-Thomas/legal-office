import argparse
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_common import (setup_io, HWPX_GEN, load_hook_input, hook_session_id,
                         case_dirs_in_command, self_path, main_checkout)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "stylecheck"))
from rules import (DOC_NOUN, DOC_SUBJ, ACT_VERB, EVENT_NOUN, EV_ADV as _EV_ADV, EVENT_OBJ,
                   EVENT_SUBJ, MOVE_DOC as _MOVE_DOC, MOVE_RX, ATTACH_RX, WRITE_RX, STAMP_RX,
                   ABBR_DEF, QUOTES as _QUOTES, PREVIEW_RX, MANNER_RX, FILING_RX, FILING_NAME_RX, TITLE_RX, TITLE_OK_RX, SUBJECT_RX,
                               FILING_TO_RX, ROLE_NAME_RX)

setup_io()

def _project_root():
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env and os.path.isdir(env):
        return main_checkout(os.path.abspath(env))
    cur = os.path.abspath(os.getcwd())
    while True:
        if os.path.exists(os.path.join(cur, "CLAUDE.md")) or os.path.isdir(os.path.join(cur, ".claude")):
            return main_checkout(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            return os.path.abspath(os.getcwd())
        cur = parent


PROJECT = _project_root()
GATE_DIR = os.path.join(tempfile.gettempdir(), "claude-style-gate")
SELF = self_path("style_gate.py")

DOC_WORDS = r"(준비서면|답변서|소장|항소이유서|상고이유서|의견서|고소장|고발장|검토서|검토의견|계약서|" \
            r"약정서|진술서|신청서|변론|증인신문|요약|보고서|초안|서면|문서)"
WRITE_WORDS = r"(작성|써|쓰|만들|초안|드래프트|정리해|뽑아)"

QUESTIONS = (
    "1. 작성에 앞서 학습 시킬 문체 양식이 있으십니까\n"
    "2. 문체 유형은 일반·법률문서 중 어느 것으로 할까요\n"
    "3. (1번이 '있음'이고 2번이 '법률문서'일 때만) 양식 문체와 메카곽 문체가 겹치면 어느 쪽을 우선할까요: "
    "① 양식 우선 ② 메카곽 우선 ③ 제가 문장·내용에 따라 선택\n"
    "4. (1·2번과 같은 창에서) 이 문서를 읽을 사람과, 그 사람이 읽고 내리기를 바라는 판단을 아래와 같이 "
    "이해했습니다. 어느 것으로 할까요: 요청에서 이해한 독자·판단을 첫 선택지(추천)로, 다른 후보 1~2개를 다음 "
    "선택지로 둔다. 결론 판단이 없는 서면(기일변경신청 등)이면 묻지 않는다(${CLAUDE_PLUGIN_ROOT}/rules/style.md 2절 4번)"
)
ANSWER_CMD = ("`py " + SELF + " answer --template yes|no --type 일반|법률문서 "
              "[--priority 양식|메카곽|자율]`")


def marker_path(session_id=None):
    os.makedirs(GATE_DIR, exist_ok=True)
    key = hashlib.md5(PROJECT.lower().encode()).hexdigest()[:12]
    if session_id:
        key += "-" + hashlib.md5(session_id.encode("utf-8")).hexdigest()[:12]
    return os.path.join(GATE_DIR, key + ".json")


def read_marker(session_id=None):
    for p in ([marker_path(session_id)] if session_id else []) + [marker_path(None)]:
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            continue
    return None


def is_doc_request(prompt: str) -> bool:
    return bool(re.search(DOC_WORDS, prompt) and re.search(WRITE_WORDS, prompt))


def cmd_prompt(data=None):
    data = load_hook_input(data)
    prompt = data.get("prompt", "") or ""
    if not is_doc_request(prompt) or read_marker(hook_session_id(data)):
        return
    ctx = (
        "[문서 작성 게이트] 이 메시지에 문서 작성 낱말이 들어 있다. 사건 문서(서면·의견서·고소장·검토서·보고서 등) "
        "작성 요청이면 예외 없이, 자료를 읽거나 strategy.md를 확인하거나 스킬을 부르기 전에 "
        "첫 답변에서 아래 질문을 반드시 AskUserQuestion 도구(선택 창)로 묻고 답을 기다린다. 답을 받으면 " + ANSWER_CMD +
        " 으로 기록한 뒤에 작성에 들어간다. 양식 있음+법률문서이면 3번 답(--priority)이 없는 한 기록되지 않는다. "
        "기록 전에는 workspace/·output/에 쓸 수 없다. "
        "사건 문서 작성 요청이 아니면(규칙·스킬·시스템 손질, 조사·보고, 자동 알림 등) 이 지시를 무시한다"
        "(${CLAUDE_PLUGIN_ROOT}/rules/style.md 2절. 훅은 낱말만 보므로 오탐이 있다).\n"
        + QUESTIONS
    )
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                             "additionalContext": ctx}}, ensure_ascii=False))


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))


MEKA_PY = os.environ.get("MEKA_PYTHON") or os.path.join(PROJECT, "_system", ".meka-venv", "Scripts", "python.exe").replace("\\", "/")
MEKA_CHECK = os.path.join(os.path.expanduser("~"), ".claude", "skills", "meka-gwak", "scripts", "style_check.py")
LOG_NAME = "_style_log.jsonl"
MEASURE_CMD = ("`py " + SELF + " measure --file <원고> --domain civil|criminal|administrative "
               "--doc-type brief|opinion|… --before <퇴고 전 원고>`")


def case_dir_of(path):
    m = re.search(r"^(.*/cases/[^/]+)/", os.path.abspath(path).replace("\\", "/"), re.IGNORECASE)
    return m.group(1) if m else None


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def measured_ok(case_dir, text):
    p = os.path.join(case_dir, "workspace", LOG_NAME)
    if not os.path.exists(p):
        return False
    h = sha(text)
    for ln in open(p, encoding="utf-8"):
        try:
            r = json.loads(ln)
        except Exception:
            continue
        if r.get("sha") == h and r.get("revised"):
            return True
    return False


def is_legal_type(session_id=None):
    rec = read_marker(session_id)
    return bool(rec and rec.get("type") == "법률문서")




def prose_of(text):
    return text


def style_block_reason(what):
    return ("[문체 게이트: 법률문서 층] 이 작업은 문체 유형이 '법률문서'로 기록되어 있어 meka-gwak 적용이 필요하다. "
            + what + " 의 지금 내용에 대한 '퇴고 후 재측정' 기록이 없다. 절차: ① 작성 중 style_check.py examples 로 "
            "같은 기능의 예문을 참고 ② 퇴고 전 원고를 보관하고 측정 ③ 양식·메카곽 기준으로 퇴고 ④ " + MEASURE_CMD +
            " 로 재측정(퇴고 전 원고를 --before 로). 저장 직전에는 recheck.py 가 이 측정과 다른 세 검사를 함께 기록한다"
            "(${CLAUDE_PLUGIN_ROOT}/rules/writing.md 게이트 11 3번). 측정 뒤 원고를 고쳤으면 다시 잰다.")





def doc_subject_hits(text):
    hits = []
    for line in text.splitlines():
        for sent in re.split(r"(?<=[음함됨임다])(?:\.|\s*$)|(?<=다)\.\s", line):
            for m in DOC_SUBJ.finditer(sent):
                rest = sent[m.end():]
                b = re.search(r"(?:고|며|면|으나|지만|는데|므로|어서|라고|다고|라며|이라며)[ ,]", rest)
                rest = rest[:b.end()] if b else rest
                v = ACT_VERB.search(rest)
                if v:
                    hits.append((m.group(0), v.group(0), sent.strip()[:160]))
    return hits




def event_noun_hits(text):
    hits = []
    for line in text.splitlines():
        for rx in (EVENT_OBJ, EVENT_SUBJ):
            for m in rx.finditer(line):
                s = max(0, m.start() - 50)
                hits.append((m.group(0), line[s:m.end() + 20].strip()))
    return hits




def move_attach_hits(text):
    hits = []
    for line in text.splitlines():
        if line.lstrip().startswith(">"):
            continue
        for rx, fix in ((MOVE_RX, "제출·송부·접수 + 행위자"), (ATTACH_RX, "첨부되어 있음/첨부하였음")):
            for m in rx.finditer(line):
                s = max(0, m.start() - 30)
                hits.append((m.group(0)[-12:], fix, line[s:m.end() + 20].strip()))
    return hits




def vocab_hits(text):
    hits = []
    for line in text.splitlines():
        if line.lstrip().startswith(">"):
            continue
        quoted = [m.span() for m in _QUOTES.finditer(line)]
        for rx, fix in ((WRITE_RX, "기재하였음/기재되어 있음"), (STAMP_RX, "날인하였음/날인되어 있음")):
            for m in rx.finditer(line):
                if any(a <= m.start() < b for a, b in quoted):
                    continue
                s = max(0, m.start() - 30)
                hits.append((m.group(0), fix, line[s:m.end() + 20].strip()))
    return hits


def preview_hits(text):
    hits = []
    for line in text.splitlines():
        if line.lstrip().startswith(">"):
            continue
        quoted = [m.span() for m in _QUOTES.finditer(line)]
        for m in PREVIEW_RX.finditer(line):
            if any(a <= m.start() < b for a, b in quoted):
                continue
            s = max(0, m.start() - 30)
            hits.append((m.group(0), line[s:m.end() + 20].strip()))
    return hits


def is_filing(text, path=""):
    head = "\n".join([l for l in text.splitlines() if l.strip()][:5] + [os.path.basename(path)])
    return "검토" not in head and bool(FILING_NAME_RX.search(head) or FILING_TO_RX.search(text))


def manner_hits(text, filing=False):
    hits, cited = [], set()
    for line in text.splitlines():
        if line.lstrip().startswith(">"):
            continue
        quoted = [m.span() for m in _QUOTES.finditer(line)]
        body = not line.lstrip().startswith(("|", "#"))
        plain = re.sub(r"\([^()]*\)", "", _QUOTES.sub("◇", line))
        if body and plain.count("므로") > 1:
            hits.append(("한 문단의 「~므로」 %d회" % plain.count("므로"), line.strip()[:60]))
        if filing and line.startswith("#"):
            title = re.sub(r"^#+\s*(?:\S+\.\s*)?", "", line).strip()
            if TITLE_RX.search(title) and not TITLE_OK_RX.search(title):
                hits.append(("긴 수식어 제목", title))
        if filing and body:
            last = None
            for s in re.split(r"(?<=다\.)\s+", plain):
                m = SUBJECT_RX.match(s)
                if m and m.group(1) == last:
                    hits.append(("주어 되풀이", s[:60]))
                last = m.group(1) if m else None
            for q in re.findall(r"“([^”]{8,})”", line):
                if q in cited:
                    hits.append(("같은 인용 되풀이", q[:60]))
                cited.add(q)
        for name, rx in MANNER_RX + (FILING_RX if filing else []):
            for m in rx.finditer(line):
                if not any(a <= m.start() < b for a, b in quoted):
                    hits.append((name, line[max(0, m.start() - 30):m.end() + 20].strip()))
        if filing and not line.lstrip().startswith("|"):
            seen = set()
            for m in ROLE_NAME_RX.finditer(line):
                if any(a <= m.start() < b for a, b in quoted):
                    continue
                if m.group(1) in seen:
                    hits.append(("직위 되풀이", line[max(0, m.start() - 30):m.end() + 20].strip()))
                seen.add(m.group(1))
    return hits


def abbrev_hits(text):
    lines = [l for l in text.splitlines() if not l.lstrip().startswith(">")]
    t = "\n".join(lines)
    quoted = [m.span() for m in _QUOTES.finditer(t)]
    inq = lambda pos: any(a <= pos < b for a, b in quoted)
    defs = {}
    for m in ABBR_DEF.finditer(t):
        defs.setdefault(re.sub(r"\s+", " ", m.group(1).strip()), m.start())
    hits = []

    def check(name, pos):
        d = defs.get(name)
        if d is None or pos > d:
            return
        hits.append((name, "정의보다 앞에서 씀", t[max(0, pos - 40):pos + 40].replace("\n", " ")))

    done = set()
    for name, d in defs.items():
        if name in done:
            continue
        for m in re.finditer(re.escape(name), t[:d]):
            if not inq(m.start()):
                check(name, m.start())
    seen, out = set(), []
    for h in hits:
        if (h[0], h[2]) not in seen:
            seen.add((h[0], h[2])); out.append(h)
    return out


def cmd_measure(args):
    src = os.path.abspath(args.file)
    case_dir = case_dir_of(src)
    if not case_dir:
        sys.stderr.write("사건 폴더(cases/<사건>/) 안의 원고만 기록할 수 있다.\n"); sys.exit(2)
    text = read_text(src)
    if args.before:
        btext = read_text(os.path.abspath(args.before))
        if sha(btext) == sha(text):
            sys.stderr.write("기록 거부: --before 원고가 지금 원고와 내용이 같다. 퇴고 전 원고를 넘겨라.\n"); sys.exit(2)
    hits = doc_subject_hits(prose_of(text))
    if hits:
        print("[문서 주어 검사] 문서를 주어로 사람의 행위 동사를 쓴 문장 %d곳:" % len(hits))
        for subj, verb, sent in hits:
            print("  - '%s' … '%s': %s" % (subj, verb, sent))
    ev_hits = event_noun_hits(prose_of(text))
    if ev_hits:
        print("[사건 명사 검사] 사건을 명사로 압축해 '확인·인지·파악·알다'의 목적어(주어)로 쓴 문장 %d곳:" % len(ev_hits))
        for frag, ctx in ev_hits:
            print("  - '%s': %s" % (frag, ctx))
    ab_hits = abbrev_hits(prose_of(text))
    if ab_hits:
        print("[약칭 검사] 정식 명칭으로 정의하지 않았거나 정의보다 앞에서 쓴 약칭 %d곳:" % len(ab_hits))
        for name, why, ctx in ab_hits:
            print("  - '%s' (%s): …%s…" % (name, why, ctx))
    mv_hits = move_attach_hits(prose_of(text))
    if mv_hits:
        print("[전달·첨부 표현 검사] 문서를 '들어가다'·'붙어 있다'로 쓴 문장 %d곳:" % len(mv_hits))
        for frag, fix, ctx in mv_hits:
            print("  - '%s' → %s: …%s…" % (frag, fix, ctx))
    vb_hits = vocab_hits(prose_of(text))
    if vb_hits:
        print("[법률 어휘 검사] 문서의 기재·날인을 '적다'·'찍다'로 쓴 문장 %d곳:" % len(vb_hits))
        for frag, fix, ctx in vb_hits:
            print("  - '%s' → %s: …%s…" % (frag, fix, ctx))
    pv_hits = preview_hits(prose_of(text))
    if pv_hits:
        print("[예고 문장 경고] 다음 내용을 예고만 하는 문장 %d곳(기록은 거부하지 않음. 문서 서두의 검토 순서 예고와 "
              "표·목록 앞 문장이 아니면 삭제하고 내용을 바로 쓴다, ${CLAUDE_PLUGIN_ROOT}/rules/wording.md 나.·게이트 9 삭제 대상 ⑦):" % len(pv_hits))
        for frag, ctx in pv_hits:
            print("  - '%s': …%s…" % (frag, ctx))
    filing = is_filing(text, args.file)
    mn_hits = manner_hits(prose_of(text), filing)
    if mn_hits:
        print("[문장 방식 경고] %d곳(기록은 거부하지 않음. 자주 쓰인 표현만 찾으므로 0건이어도 문단마다 직접 읽는다. "
              "${CLAUDE_PLUGIN_ROOT}/rules/wording.md 가.·나.%s):" % (len(mn_hits), "와 제출 서면의 기준 마." if filing else ""))
        for name, ctx in mn_hits:
            print("  - %s: …%s…" % (name, ctx))
    if (hits or ev_hits or ab_hits or mv_hits or vb_hits) and args.before and not args.lint_ok:
        if vb_hits:
            sys.stderr.write("기록 거부(법률 어휘): 문서에 쓰인 내용은 '…라고 기재되어 있음'·'기재하였음'으로, 도장·직인은 "
                             "'날인되어 있음'·'날인하였음'으로 고친 뒤 다시 잰다(${CLAUDE_PLUGIN_ROOT}/rules/wording.md 가. 어휘).\n")
        if mv_hits:
            sys.stderr.write("기록 거부(전달·첨부 표현): 문서가 기관에 전달된 것은 '[사람]이 [기관]에 제출(송부)하였음'·'…에 제출된 것으로 "
                             "확인됨'으로, 딸린 문서는 '첨부되어 있음'으로 고친 뒤 다시 잰다.\n")
        if ab_hits:
            sys.stderr.write("기록 거부(약칭): 처음 나오는 곳에 '정식 명칭(이하 ‘약칭’이라 함)'(합쇼체는 '이라 합니다')으로 정의하거나, 정의하지 않을 거면 "
                             "정식 명칭을 다 쓴 뒤 다시 잰다.\n")
        if hits:
            sys.stderr.write("기록 거부(문서 주어): 위 문장을 '[작성자]는 ~에서 …라고 하였음', "
                             "'~에 따르면 [사람]은 …'으로 고친 뒤 다시 잰다.\n")
        if ev_hits:
            sys.stderr.write("기록 거부(사건 명사): '[장소]의 [명사] 발생을 확인' 대신 '[장소]에서 [명사]이 발생한 사실을 확인'처럼 "
                             "사건을 절로 풀고 '사실·내용·경위·여부'를 붙여 고친 뒤 다시 잰다.\n")
        sys.stderr.write("검사 오탐이면 --lint-ok \"사유\" 를 붙인다.\n")
        sys.exit(2)
    sdir = os.path.join(case_dir, "workspace", "_style")
    os.makedirs(sdir, exist_ok=True)
    stem = re.sub(r"[^\w가-힣.-]", "_", os.path.basename(src))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    cur_txt = os.path.join(sdir, f"{stem}.{stamp}.prose.txt")
    open(cur_txt, "w", encoding="utf-8").write(prose_of(text))
    cmd = [MEKA_PY, MEKA_CHECK, "check", cur_txt, "--domain", args.domain,
           "--document-type", args.doc_type, "--output", os.path.join(sdir, f"{stem}.{stamp}.json")]
    if args.before:
        b_txt = os.path.join(sdir, f"{stem}.{stamp}.before.prose.txt")
        open(b_txt, "w", encoding="utf-8").write(prose_of(btext))
        cmd += ["--before", b_txt]
    import subprocess
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.stderr.write("측정 도구 오류(기록하지 않음):\n" + (r.stderr or r.stdout)[-1500:] + "\n"); sys.exit(2)
    rec = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "file": src.replace("\\", "/"), "sha": sha(text),
           "revised": bool(args.before), "domain": args.domain, "doc_type": args.doc_type,
           "result": os.path.join(sdir, f"{stem}.{stamp}.json").replace("\\", "/"),
           "doc_subject_hits": len(hits), "event_noun_hits": len(ev_hits), "abbrev_hits": len(ab_hits),
           "move_attach_hits": len(mv_hits), "vocab_hits": len(vb_hits), "preview_hits": len(pv_hits),
           "manner_hits": len(mn_hits),
           "lint_ok": args.lint_ok or ""}
    with open(os.path.join(case_dir, "workspace", LOG_NAME), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    try:
        res = json.loads(open(rec["result"], encoding="utf-8").read())
        sig = ", ".join(s["label"] for s in res.get("review_signals", []))
    except Exception:
        sig = "?"
    print(("재측정 기록(퇴고 후)" if args.before else "측정 기록(퇴고 전)") + f": {rec['file']}\n결과: {rec['result']}\n검토 신호: {sig}")


def cmd_bash(data=None):
    data = load_hook_input(data)
    cmd = (data.get("tool_input") or {}).get("command", "") or ""
    if not HWPX_GEN.search(cmd) or not is_legal_type(hook_session_id(data)):
        return
    cwd = data.get("cwd") or os.getcwd()
    m = re.search(r"cd\s+\"?([^\"&;]+?)\"?\s*(&&|;)", cmd)
    if m:
        cwd = m.group(1).strip()
    mds = []
    for a, b, c in re.findall(r'"([^"]+)"|\'([^\']+)\'|(\S+)', cmd):
        t = (a or b or c).replace("\\", "/")
        if not t.lower().endswith(".md"):
            continue
        p = t if os.path.isabs(t) else os.path.join(cwd, t)
        if os.path.isfile(p):
            mds.append(os.path.abspath(p))
    if not mds:
        import glob
        for cd in case_dirs_in_command(cmd, cwd):
            found = glob.glob(os.path.join(glob.escape(cd), "workspace", "_원고", "*.md"))
            if not found:
                deny("[문체 게이트: 법률문서 층] 사건 " + os.path.basename(cd) + "에서 한글·워드 파일을 만들 원고를 "
                     "특정할 수 없어 퇴고 후 재측정 기록을 확인할 수 없다. 명령에 원고(.md) 경로를 넣거나, 원고를 "
                     "workspace/_원고/에 두고 다시 실행한다(${CLAUDE_PLUGIN_ROOT}/rules/hwpx.md 원고 위치).")
                return
            mds += found
    for path in mds:
        case_dir = case_dir_of(path)
        if case_dir and not measured_ok(case_dir, read_text(path)):
            deny(style_block_reason("한글 파일로 만들 원고(" + os.path.basename(path) + ")"))
            return


def cmd_write(data=None):
    data = load_hook_input(data)
    sid = hook_session_id(data)
    ti = data.get("tool_input") or {}
    path = ti.get("file_path", "") or ""
    norm = path.replace("\\", "/").lower()
    if not re.search(r"/cases/[^/]+/(workspace|output)/", norm):
        return
    if read_marker(sid):
        if is_legal_type(sid) and re.search(r"/cases/[^/]+/output/", norm):
            _check_output_write(path, ti, data.get("tool_name", ""))
        return
    reason = (
        "[문서 작성 게이트] 문체 질문에 대한 답이 기록되어 있지 않아 산출물 폴더에 쓸 수 없다. "
        "사용자에게 AskUserQuestion 도구(선택 창)로 먼저 묻는다.\n" + QUESTIONS + "\n답을 받으면 " + ANSWER_CMD + " 으로 기록한다."
    )
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))


def _check_output_write(path, ti, tool):
    case_dir = case_dir_of(path)
    if not case_dir:
        return
    if "content" in ti and tool == "Write":
        text = ti.get("content") or ""
    else:
        try:
            text = read_text(path)
        except Exception:
            text = ""
        edits = ti.get("edits") or [{"old_string": ti.get("old_string", ""), "new_string": ti.get("new_string", ""),
                                     "replace_all": ti.get("replace_all", False)}]
        for e in edits:
            old, new = e.get("old_string", ""), e.get("new_string", "")
            if old:
                text = text.replace(old, new) if e.get("replace_all") else text.replace(old, new, 1)
    if not measured_ok(case_dir, text):
        deny(style_block_reason("output/ 에 저장할 원고(" + os.path.basename(path) + ")") +
             " output/ 에는 재측정한 원고와 같은 내용만 쓸 수 있다.")


def cmd_answer(args):
    overlap = args.template == "yes" and args.type == "법률문서"
    if overlap and not args.priority:
        sys.stderr.write("기록 거부: 양식 있음 + 법률문서 조합은 양식 문체와 메카곽 문체가 겹친다. "
                         "사용자에게 '① 양식 우선 ② 메카곽 우선 ③ 제가 선택' 중 하나를 묻고 --priority 로 넘겨라.\n")
        sys.exit(2)
    sid = hook_session_id(None)
    rec = {"template": args.template, "type": args.type,
           "priority": args.priority if overlap else None,
           "session": sid or None,
           "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    with open(marker_path(sid), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False)
    print(f"기록: 양식={args.template}, 유형={args.type}, 우선={rec['priority'] or '해당 없음'}"
          + ("" if sid else " (세션 ID 없음: 프로젝트 단위로 기록)"))


def cmd_reset(data=None):
    data = load_hook_input(data)
    sid = hook_session_id(data)
    for p in {marker_path(sid), marker_path(None)}:
        try:
            os.remove(p)
        except FileNotFoundError:
            pass
    try:
        cutoff = time.time() - 7 * 86400
        for fn in os.listdir(GATE_DIR):
            fp = os.path.join(GATE_DIR, fn)
            if fn.endswith(".json") and os.path.getmtime(fp) < cutoff:
                os.remove(fp)
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prompt")
    sub.add_parser("write")
    sub.add_parser("bash")
    sub.add_parser("reset")
    a = sub.add_parser("answer")
    a.add_argument("--template", choices=["yes", "no"], required=True)
    a.add_argument("--type", choices=["일반", "법률문서"], required=True)
    a.add_argument("--priority", choices=["양식", "메카곽", "자율"])
    m = sub.add_parser("measure")
    m.add_argument("--file", required=True)
    m.add_argument("--domain", choices=["civil", "criminal", "administrative"], required=True)
    m.add_argument("--doc-type", dest="doc_type", required=True)
    m.add_argument("--before")
    m.add_argument("--lint-ok", dest="lint_ok", help="문서 주어·사건 명사 검사 결과가 오탐일 때 그 사유")
    args = ap.parse_args()
    if args.cmd == "answer":
        cmd_answer(args)
    elif args.cmd == "measure":
        cmd_measure(args)
    else:
        try:
            {"prompt": cmd_prompt, "write": cmd_write, "bash": cmd_bash, "reset": cmd_reset}[args.cmd]()
        except SystemExit:
            raise
        except Exception as e:
            sys.stderr.write("style_gate error: %s\n" % e)


if __name__ == "__main__":
    main()
