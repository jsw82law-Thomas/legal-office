# -*- coding: utf-8 -*-
"""단정 문장 확인(${CLAUDE_PLUGIN_ROOT}/rules/writing.md 게이트 10).

원고에서 아래 문장을 뽑아, 문장마다 확인한 근거가 기재되어 있지 않으면 원본 대조 기록(source_gate record)을 거부한다.
기록이 없으면 output 저장과 한글 생성이 막힌다.
  없음        사실이 없거나 하지 않았다는 단정        → 「범위: 찾아본 자료와 기간」, 「찾은 것: 무엇을 몇 건 찾았는지(숫자)와 반례」
  전부·유일    모두·전액·뿐처럼 예외가 없다는 단정      → 「범위: …」, 「찾은 것: …」
  기간·계산    겹침·선후·합계·일수를 판단한 문장       → 「계산: 날짜나 금액을 놓고 셈한 식과 결과」
  새 문장     결론 검증을 받은 원고에 없던 문장        → 「근거: 자료 ID와 쪽」
  요약        요지 절의 문장과 각 절 첫 문장 중 사실 문장 → 「대조: 본문의 해당 문장과, 본문의 한정이 누락되지 않았는지」
  진술 요약    인용 부호 없이 진술·증언을 요약한 문장  → 「원문: 자료 ID와 쪽, 원문 문구」
strategy.md는 표의 칸도 문장으로 뽑는다(--file strategy.md, 최종점검_strategy.md).

    py claim_check.py list  --file <원고>   최종점검 파일의 「단정 문장 확인」 표에 확인할 문장을 채운다(기재한 행은 그대로 둔다)
    py claim_check.py check --file <원고>   빈 행이 있는지 본다. 종료 코드 0 통과, 1 통과하지 못함

표: workspace/_작업자료/최종점검_<원고 이름>.md 의 | 번호 | 문장 | 구분 | 확인한 근거 | 결과 |
  결과는 「맞음」 또는 「대상 아님: 사유」(법률 판단, 단순한 표현, 잘못 뽑힌 문장). 틀린 문장은 원고를 정정하고 list를 다시 실행한다.
  번호는 문장 내용에서 만들므로 문장을 수정하면 새 행이 생긴다.
결론 검증을 받은 원고: workspace/_작업자료/결론검증_<원고 이름>_원고.md (질의문을 보낼 때의 원고를 복사해 둔다)
이 도구는 확인한 근거가 맞는지 판단하지 못한다.
"""
import argparse
import difflib
import hashlib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_common import self_path, setup_io  # noqa: E402

setup_io()

HEAD = "## 단정 문장 확인"
COLS = "| 번호 | 문장 | 구분 | 확인한 근거 | 결과 |"
NEW = "새 문장"
LEAD = "요약"
SPOKEN = "진술 요약"
FOUND = "찾은 것"
LABEL = {"없음": ("범위", FOUND), "전부·유일": ("범위", FOUND), "기간·계산": ("계산",), NEW: ("근거",), LEAD: ("대조",),
         SPOKEN: ("원문",)}


def labelled(lab, why):
    """확인한 근거에 그 이름의 기재가 있는가. 「찾은 것」은 건수(숫자)까지 있어야 한다."""
    m = re.search(lab + r"\s*[:：]\s*([^/]*)", why)
    return bool(m and len(m.group(1).strip()) >= 6 and (lab != FOUND or re.search(r"\d", m.group(1))))
QUOTE = re.compile(r'[“"][^”"\n]*[”"]|「[^」\n]*」|‘[^’\n]*’')
PATTERNS = [
    ("없음", re.compile(r"[가-힣]지(?:는|도|조차)? ?않(?:았습니다|았고|았으며|았으므로|았음|습니다|음(?!을|이|은|에)|으며|고 있)"
                       r"|없(?:습니다|다\.|음(?!을|이|은|에)|고|으며|으므로|었습니다|었고|었으므로|었음)|아무런|전혀|일체")),
    ("전부·유일", re.compile(r"뿐(?:이|입|임|만)|모두|전부|전액|유일|오직|매일|매번|어느 [가-힣]+도|(?:한 번|하나|한 건)도"
                           r"|(?:라고|이라고|으로|로)만 ")),
    ("기간·계산", re.compile(r"겹치|중첩|이중으로|합계|합산|더하면|더한|빼면|차액|\d+일(?:간|째|이 지난| 동안| 만에)"
                           r"|\d+(?:개월|년)(?:이 지난| 동안| 만에)|초과하|보다 (?:이르|빠르|늦|앞|많|적)")),
]
# 법률 판단의 표현(이유 없다, 인정할 수 없다 등)은 사실을 단정한 것이 아니므로 제외한다.
JUDGMENT = re.compile(r"이유(?:가|도)? 없|수(?:는|도|가)? 없|근거(?:가|도)? 없|필요(?:가|도|는)? 없|다름없|틀림없"
                      r"|(?:완성|성립|산입|인정|해당|타당|부합|일치|맞)(?:되|하)?지(?:는|도)? ?않|넘지 않")
TAIL = re.compile(r"\s*[(\[][^()\[\]]*[)\]]\s*\.?$")
SAID = re.compile(r"(?:주장|항변|반박)(?:합니다|하였습니다|하고 있습니다|함|하였음|할 수도 있습니다)$")
# 「가사 ~라고 원고가 주장하더라도」는 상대방의 주장이므로 떼어 내고, 뒤에 이어지는 우리 쪽 재반박만 단정 문장으로 검사한다.
SUPPOSE = re.compile(r"^가사 .{0,300}?(?:주장|항변|반박)하더라도,?\s*")
CASELAW = re.compile(r"대법원|판시|원심|그 사안|이 판결")
FACT = re.compile(r"\d|호증|첨부")
SPOKE = re.compile(r"(?:진술|증언|자백|시인)(?:하였|했|하고 있|합니다|함)|(?:답|말)하였습니다")
HEADING = re.compile(r"^(#{1,6})\s")
# 「…」라고 (법정에서) 진술. 문장을 나눌 때 인용 안의 마침표에서 잘리면 닫는 부호만 남으므로 그것도 인용으로 본다.
QUOTED_SAY = re.compile(r"(?:“”|[”\"」’])\s*(?:이라|라|하|이)?고\s*(?:[가-힣0-9.]+\s+){0,3}$")


def spoken(q):
    """인용 부호로 옮기지 않고 진술·증언을 요약한 부분이 있는가. 한 문장에 인용이 있어도 진술 동사 앞이 인용이 아니면 요약이다."""
    return any(not QUOTED_SAY.search(q[:m.start()]) for m in SPOKE.finditer(q))
SAME_LIMIT = 5  # 똑같은 근거를 이보다 많은 문장에 기재하면 형식적으로 채운 것으로 본다


def sentences(text, cells=False):
    """문장 목록. cells이면 표의 칸도 문장으로 본다(strategy.md는 판단을 표에 기재한다)."""
    out = []
    for ln in text.replace("\r\n", "\n").split("\n"):
        s = ln.strip()
        if cells and s.startswith("|") and not re.match(r"^\|[\s\-:|]+\|$", s):
            out += [c.strip() for c in re.split(r"(?<!\\)\||<br>", s.strip("|")) if len(c.strip()) > 8]
            continue
        if not s or s[0] in "#|>" or s.startswith("<!--"):
            continue
        s = re.sub(r"^(?:[-*○·]|\d+[.)]|[가-힣][.)])\s+", "", s).replace("**", "")
        out += [x.strip() for x in re.split(r"(?<=[다음함됨임짐]\.)\s+|(?<=\)\.)\s+", s)]
    return [x for x in out if len(x) > 8 and not x.endswith("?")]


def norm(s):
    return re.sub(r"\W", "", s)


def ident(s):
    return hashlib.sha1(norm(s).encode("utf-8")).hexdigest()[:6]


def kinds(s, lead=False):
    q = QUOTE.sub("“”", s).rstrip(". ")
    q = SUPPOSE.sub("", TAIL.sub("", q).rstrip(". "))
    if SAID.search(q) or CASELAW.search(q):
        return []
    k = [k for k, rx in PATTERNS if rx.search(JUDGMENT.sub("", q + "."))]
    if lead and FACT.search(s):
        k.append(LEAD)
    if spoken(q):
        k.append(SPOKEN)
    return k


def leads(text):
    """요지 절(summary_gate와 같은 제목 기준)의 문장과, 제목마다 그 아래 첫 문장. norm 값의 집합."""
    from summary_gate import SUMMARY_HEAD
    out, first, in_sum = set(), False, False
    for ln in text.replace("\r\n", "\n").split("\n"):
        s = ln.strip()
        m = HEADING.match(s)
        if m:
            if len(m.group(1)) <= 2:
                in_sum = bool(SUMMARY_HEAD.match(s))
            first = len(m.group(1)) >= 2
            continue
        if not s or s[0] in "|>" or s.startswith("<!--"):
            continue
        ss = sentences(s)
        if in_sum:
            out.update(norm(x) for x in ss)
        elif first and ss:
            out.add(norm(ss[0]))
        if ss:
            first = False
    return out


def is_strategy(path):
    return os.path.basename(path).lower() == "strategy.md"


def is_new(s, old):
    """결론 검증을 받은 원고에 없던 문장인가. 표현만 다듬은 문장(비슷한 정도 0.7 이상)은 제외한다."""
    a = norm(s)
    if not FACT.search(s) or a in old:
        return False
    m = difflib.SequenceMatcher(None, autojunk=False)
    m.set_seq2(a)
    for b in old:
        m.set_seq1(b)
        if m.real_quick_ratio() >= .7 and m.quick_ratio() >= .7 and m.ratio() >= .7:
            return False
    return True


def files(path):
    """(최종점검 파일, 결론 검증을 받은 원고, 결론 검증 판정 파일)"""
    stem = os.path.splitext(os.path.basename(path))[0]
    m = re.search(r"^(.*/cases/[^/]+)/", os.path.abspath(path).replace("\\", "/"), re.IGNORECASE)
    d = os.path.join(m.group(1), "workspace", "_작업자료") if m else os.path.dirname(os.path.abspath(path))
    return tuple(os.path.join(d, n % stem) for n in ("최종점검_%s.md", "결론검증_%s_원고.md", "결론검증_%s_판정.md"))


def read(p):
    try:
        return open(p, encoding="utf-8").read()
    except FileNotFoundError:
        return ""


def targets(path, text):
    """확인할 문장 [(번호, 문장, [구분])]. 같은 문장은 한 번만 넣는다."""
    strat = is_strategy(path)
    base = "" if strat else read(files(path)[1])
    old = {norm(s) for s in sentences(base)}
    lead = set() if strat else leads(text)
    out, seen = [], set()
    for s in sentences(text, cells=strat):
        k = kinds(s, norm(s) in lead)
        if base and is_new(s, old):
            k = k + [NEW]
        i = ident(s)
        if k and i not in seen:
            seen.add(i)
            out.append((i, s, k))
    return out


def rows(text):
    """표의 {번호: [문장, 구분, 근거, 결과]}"""
    out, on = {}, False
    for ln in text.replace("\r\n", "\n").split("\n"):
        if ln.strip().startswith("## "):
            on = ln.strip().startswith(HEAD)
        if on and re.match(r"^\|\s*[0-9a-f]{6}\s*\|", ln):
            c = [x.strip() for x in re.split(r"(?<!\\)\|", ln.strip().strip("|"))]
            out[c[0]] = (c[1:] + [""] * 4)[:4]
    return out


def verdict(path, text):
    """(통과 여부, 사유, 확인할 문장 수)"""
    final, base, judged = files(path)
    if re.search(r"결론 검증:\s*반영 완료", read(judged)) and not os.path.exists(base):
        return False, ("결론 검증을 받은 원고가 없다: %s. 질의문을 보낼 때의 원고를 이 이름으로 복사한다"
                       "(남아 있지 않으면 결론 검증을 반영하기 전의 사본)." % os.path.basename(base)), 0
    want = targets(path, text)
    have, bad, used = rows(read(final)), [], {}
    for i, s, k in want:
        r = have.get(i)
        if not r:
            bad.append("%s 행이 없음: %s" % (i, s[:40]))
            continue
        why, res = r[2], r[3]
        if res.startswith("대상 아님"):
            if len(res.replace("대상 아님", "").strip(" :：")) < 4:
                bad.append("%s 「대상 아님」의 사유가 없음: %s" % (i, s[:40]))
            continue
        if not res.startswith("맞음"):
            bad.append("%s 결과가 비어 있거나 「맞음」이 아님: %s" % (i, s[:40]))
            continue
        miss = [x for x in dict.fromkeys(lab for x in k for lab in LABEL[x]) if not labelled(x, why)]
        if miss:
            bad.append("%s 확인한 근거에 「%s:」가 없음%s: %s" % (i, ":」·「".join(miss),
                       "(「찾은 것」은 건수를 숫자로)" if FOUND in miss else "", s[:40]))
            continue
        used.setdefault(norm(why), []).append(i)
    for ids in used.values():
        if len(ids) > SAME_LIMIT:
            bad.append("똑같은 근거를 %d개 문장에 기재함(%s 등). 문장마다 따로 확인한다" % (len(ids), ids[0]))
    if bad:
        return False, "확인하지 않은 단정 문장 %d건. %s%s `py %s list --file %s`로 표를 채운 뒤 문장마다 자료를 다시 보고 기재한다." % (
            len(bad), " / ".join(bad[:5]), " …" if len(bad) > 5 else ".", self_path("claim_check.py"),
            "strategy.md" if is_strategy(path) else "<원고>"), len(want)
    return True, "", len(want)


def cmd_list(path, text):
    final = files(path)[0]
    want, cur = targets(path, text), read(final)
    have = rows(cur)
    esc = lambda x: x.replace("|", "\\|")  # noqa: E731
    body = [HEAD, "", "결과는 「맞음」 또는 「대상 아님: 사유」. 확인한 근거에는 구분에 따라 「범위: 찾아본 자료와 기간」, "
            "「찾은 것: 무엇을(거래 방향·문서 종류·검색어) 몇 건 찾았는지와 찾은 행·반례」, 「계산: 식과 결과」, 「근거: 자료 ID와 쪽」, "
            "「대조: 본문의 해당 문장과 한정 누락 여부」, 「원문: 자료 ID와 쪽, 원문 문구」를 기재하고, 항목은 「 / 」로 나눈다. "
            "근거도 실제로 찾은 대상보다 넓게 쓰지 않는다(「상대방 행 없음」이 아니라 「상대방에게 출금한 행 0건, 상대방이 입금한 행 1건」). "
            "문장이 찾은 범위보다 넓거나 틀리면 원고를 정정하고 다시 뽑는다.",
            "", COLS, "|---|---|---|---|---|"]
    todo = 0
    for i, s, k in want:
        r = have.get(i)
        todo += not (r and r[3])
        body.append("| %s | %s | %s | %s | %s |" % (i, esc(s), ", ".join(k), r[2] if r else "", r[3] if r else ""))
    block = "\n".join(body) + "\n"
    cur = cur.replace("\r\n", "\n")
    m = re.search(r"(?ms)^%s.*?(?=^## |\Z)" % re.escape(HEAD), cur)
    new = cur[:m.start()] + block + ("\n" if cur[m.end():] else "") + cur[m.end():] if m else \
        ((cur.rstrip("\n") + "\n\n") if cur.strip() else "# 최종점검\n\n") + block
    os.makedirs(os.path.dirname(final), exist_ok=True)
    with open(final, "w", encoding="utf-8", newline="\n") as f:
        f.write(new)
    print("단정 문장 %d개(확인할 것 %d개)를 %s 의 「단정 문장 확인」 표에 채웠다." % (len(want), todo, final))
    for i, s, k in want:
        if not (have.get(i) and have[i][3]):
            print("  %s [%s] %s" % (i, ", ".join(k), s))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list", "check"])
    ap.add_argument("--file", required=True)
    a = ap.parse_args()
    text = open(a.file, encoding="utf-8").read()
    if a.cmd == "list":
        cmd_list(a.file, text)
        return 0
    ok, why, n = verdict(a.file, text)
    print("통과: 단정 문장 %d개 확인" % n if ok else "통과하지 못함: " + why)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
