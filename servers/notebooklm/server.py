"""NotebookLM MCP Server — wraps notebooklm-py async API for Claude Code."""

from __future__ import annotations

import asyncio
import functools
import json
import os
import re
import sys
from dataclasses import asdict
from pathlib import Path

import httpx
from mcp.server.fastmcp import FastMCP

from notebooklm import (
    AskResult,
    AuthError,
    ChatReference,
    NotebookLMClient,
    NotebookLMError,
    RateLimitError,
    RPCError,
    Source,
)

if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8")

mcp = FastMCP("notebooklm")

STORAGE_PATH = os.environ.get(
    "NLM_STORAGE_PATH",
    str(Path.home() / ".notebooklm" / "storage_state.json"),
)

_client: NotebookLMClient | None = None
_client_lock = asyncio.Lock()


async def _init_client() -> NotebookLMClient:
    raw = await NotebookLMClient.from_storage(
        path=STORAGE_PATH, timeout=60, keepalive=300
    )
    return await raw.__aenter__()


async def _get_client() -> NotebookLMClient:
    global _client
    async with _client_lock:
        if _client is None:
            _client = await _init_client()
        return _client


async def _reset_client():
    global _client
    async with _client_lock:
        if _client is not None:
            try:
                await _client.__aexit__(None, None, None)
            except Exception:
                pass
            _client = None
        _client = await _init_client()


def _retry_on_auth_error(fn):
    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        try:
            return await fn(*args, **kwargs)
        except NotebookLMError as e:
            err_msg = str(e).lower()
            if any(k in err_msg for k in ("unauth", "expired", "redirect", "login")):
                await _reset_client()
                return await fn(*args, **kwargs)
            raise
    return wrapper


def _format_references(refs: list[ChatReference]) -> list[dict]:
    out = []
    for r in refs:
        entry: dict = {"source_id": r.source_id}
        if r.citation_number is not None:
            entry["citation_number"] = r.citation_number
        if r.cited_text:
            entry["cited_text"] = r.cited_text
        if r.start_char is not None:
            entry["start_char"] = r.start_char
        if r.end_char is not None:
            entry["end_char"] = r.end_char
        out.append(entry)
    return out


def _format_source(s: Source) -> dict:
    return {
        "id": s.id,
        "title": s.title,
        "kind": str(s.kind) if s.kind else None,
        "url": s.url,
        "is_ready": s.is_ready,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


@mcp.tool()
@_retry_on_auth_error
async def nlm_ask(notebook_id: str, question: str, source_ids: str = "") -> str:
    """NotebookLM 노트북에 질문하고 답변 + 원문 인용을 받는다.

    Args:
        notebook_id: 노트북 ID
        question: 질문 내용
        source_ids: 쉼표 구분 소스 ID 목록 (빈 문자열이면 전체 소스 대상)
    """
    client = await _get_client()
    ids = [s.strip() for s in source_ids.split(",") if s.strip()] or None
    result: AskResult = await client.chat.ask(
        notebook_id, question, source_ids=ids
    )
    return json.dumps(
        {
            "answer": result.answer,
            "conversation_id": result.conversation_id,
            "references": _format_references(result.references),
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
@_retry_on_auth_error
async def nlm_ask_detailed(
    notebook_id: str, question: str, source_ids: str = ""
) -> str:
    """NotebookLM에 상세 모드로 질문한다. 긴 답변이 필요할 때 사용.

    Args:
        notebook_id: 노트북 ID
        question: 질문 내용
        source_ids: 쉼표 구분 소스 ID 목록 (빈 문자열이면 전체 소스 대상)
    """
    client = await _get_client()
    ids = [s.strip() for s in source_ids.split(",") if s.strip()] or None
    detailed_q = f"[상세하게 답변해주세요] {question}"
    result: AskResult = await client.chat.ask(
        notebook_id, detailed_q, source_ids=ids
    )
    return json.dumps(
        {
            "answer": result.answer,
            "conversation_id": result.conversation_id,
            "references": _format_references(result.references),
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
@_retry_on_auth_error
async def nlm_followup(
    notebook_id: str, question: str, conversation_id: str
) -> str:
    """기존 대화에 이어서 후속 질문한다.

    Args:
        notebook_id: 노트북 ID
        question: 후속 질문 내용
        conversation_id: 이전 nlm_ask 결과의 conversation_id
    """
    client = await _get_client()
    result: AskResult = await client.chat.ask(
        notebook_id, question, conversation_id=conversation_id
    )
    return json.dumps(
        {
            "answer": result.answer,
            "conversation_id": result.conversation_id,
            "references": _format_references(result.references),
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
@_retry_on_auth_error
async def nlm_list_sources(notebook_id: str) -> str:
    """노트북 내 모든 소스(증거·서면·자료) 목록을 조회한다.

    Args:
        notebook_id: 노트북 ID
    """
    client = await _get_client()
    sources = await client.sources.list(notebook_id)
    return json.dumps(
        [_format_source(s) for s in sources],
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
@_retry_on_auth_error
async def nlm_get_source_text(notebook_id: str, source_id: str) -> str:
    """특정 소스의 전문 텍스트를 가져온다. 원문 확인이 필요할 때 사용.

    Args:
        notebook_id: 노트북 ID
        source_id: 소스 ID
    """
    client = await _get_client()
    fulltext = await client.sources.get_fulltext(notebook_id, source_id)
    return json.dumps(
        {
            "source_id": fulltext.source_id,
            "title": fulltext.title,
            "char_count": fulltext.char_count,
            "content": fulltext.content,
        },
        ensure_ascii=False,
    )


def _normalize_for_search(text: str) -> str:
    """공백·줄바꿈을 없앤 비교용 문자열. NLM 텍스트화가 낱말 사이에 공백·줄바꿈을 끼워 넣는
    경우가 있어, 그대로 찾으면 놓치는 것을 잡기 위한 2차 검색용이다."""
    return "".join(text.split())


@mcp.tool()
@_retry_on_auth_error
async def nlm_find_in_source(
    notebook_id: str,
    source_id: str,
    keyword: str = "",
    start_char: int = -1,
    end_char: int = -1,
    context_chars: int = 400,
    max_hits: int = 5,
) -> str:
    """소스 전문에서 키워드 주변 또는 인용 구간만 발췌한다 (원본 대조 1층).

    nlm_get_source_text 는 전문을 통째로 돌려주므로 긴 소스는 토큰을 많이 쓴다. 서면에 옮길
    금액·날짜·조항 문언·상대방 서면 인용을 NLM 텍스트와 대조할 때는 이 도구로 해당 대목만 본다.

    두 가지 방식 중 하나를 쓴다.
      - keyword: 전문에서 키워드를 찾아 앞뒤 context_chars 만큼 발췌. 그대로 못 찾으면 공백을
        무시하고 다시 찾는다(NLM 텍스트화가 낱말 사이에 공백을 끼우는 경우 대비).
      - start_char/end_char: nlm_ask 답변의 references 에 담긴 인용 구간을 그대로 넘기면 그
        구간을 앞뒤 문맥과 함께 돌려준다. 오프셋은 NLM 백엔드 좌표라 정확히 잘린다.

    돌려주는 JSON 의 hits 가 비어 있으면 NLM 텍스트에 그 대목이 없거나 깨진 것이다. 이때가
    외부 원본을 사용자에게 요청할 조건(원본 대조 2층)이다.

    Args:
        notebook_id: 노트북 ID
        source_id: 소스 ID
        keyword: 찾을 문자열 (start_char/end_char 를 주면 무시)
        start_char: 인용 구간 시작 오프셋 (references 의 start_char)
        end_char: 인용 구간 끝 오프셋 (references 의 end_char)
        context_chars: 발췌 앞뒤로 붙일 문자 수
        max_hits: keyword 방식에서 돌려줄 최대 건수
    """
    client = await _get_client()
    fulltext = await client.sources.get_fulltext(notebook_id, source_id)
    doc = fulltext.document
    readable = fulltext.rendered_content or fulltext.content
    out: dict = {
        "source_id": fulltext.source_id,
        "title": fulltext.title,
        "char_count": fulltext.char_count,
        "has_structured_document": bool(doc.blocks),
        "hits": [],
    }

    # 방식 1: 인용 구간 오프셋
    if start_char >= 0 and end_char > start_char:
        if doc.blocks:
            s = max(0, start_char - context_chars)
            e = min(doc.extent, end_char + context_chars)
            out["mode"] = "offset"
            # U+FFFC 는 이미지 등 글자가 아닌 자리의 채움 문자라 뺀다
            out["hits"].append({
                "start_char": start_char,
                "end_char": end_char,
                "cited": doc.slice(start_char, end_char).replace("￼", ""),
                "excerpt": doc.render(s, e).replace("￼", ""),
            })
        else:
            out["mode"] = "offset"
            out["note"] = "이 소스는 구조화 문서가 없어 오프셋으로 자를 수 없다. keyword 방식으로 다시 찾는다."
        return json.dumps(out, ensure_ascii=False, indent=2)

    # 방식 2: 키워드
    out["mode"] = "keyword"
    if not keyword:
        out["note"] = "keyword 또는 start_char/end_char 중 하나는 있어야 한다."
        return json.dumps(out, ensure_ascii=False, indent=2)

    hits: list[dict] = []
    pos = 0
    while len(hits) < max_hits:
        i = readable.find(keyword, pos)
        if i < 0:
            break
        s = max(0, i - context_chars)
        e = min(len(readable), i + len(keyword) + context_chars)
        hits.append({"pos": i, "excerpt": readable[s:e]})
        # 앞 발췌 안에 다음 출현이 겹쳐 들어오면 같은 대목이 두 번 나오므로 발췌 끝 뒤부터 찾는다
        pos = e

    if not hits:
        # 2차: 공백 무시 검색. 위치는 원문 좌표로 되돌려서 발췌한다.
        key = _normalize_for_search(keyword)
        if key:
            index_map = [i for i, ch in enumerate(readable) if not ch.isspace()]
            squashed = "".join(readable[i] for i in index_map)
            pos = 0
            while len(hits) < max_hits:
                j = squashed.find(key, pos)
                if j < 0:
                    break
                i0 = index_map[j]
                i1 = index_map[min(j + len(key) - 1, len(index_map) - 1)] + 1
                s = max(0, i0 - context_chars)
                e = min(len(readable), i1 + context_chars)
                hits.append({"pos": i0, "excerpt": readable[s:e], "matched_ignoring_whitespace": True})
                # 발췌 끝(원문 좌표)을 압축 좌표로 되돌려 그 뒤부터 찾는다
                pos = next((k for k, v in enumerate(index_map) if v >= e), len(index_map))
    out["hits"] = hits
    if not hits:
        out["note"] = ("NLM 텍스트에서 찾지 못했다. 표기 차이(숫자 단위·한자·괄호)를 바꿔 한 번 더 찾고, "
                       "그래도 없으면 외부 원본 대조(2층)로 넘긴다.")
    return json.dumps(out, ensure_ascii=False, indent=2)


PAGE_IMAGE_DIR = Path(os.environ.get(
    "NLM_PAGE_IMAGE_DIR", str(Path.home() / ".notebooklm" / "page_images")))
_PAGE_URL = re.compile(r"https://lh3\.googleusercontent\.com/\S+?(?=[\s)\]\"'>]|$)")


def _page_urls(fulltext) -> list[str]:
    """소스 전문에 박힌 쪽 이미지 주소를 쪽 순서대로 뽑는다(중복 제거)."""
    seen: list[str] = []
    for text in (fulltext.content or "", fulltext.rendered_content or ""):
        for u in _PAGE_URL.findall(text):
            if u not in seen:
                seen.append(u)
        if seen:
            break
    return seen


def _parse_pages(pages: str, total: int) -> list[int]:
    out: list[int] = []
    for part in pages.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return [p for p in dict.fromkeys(out) if 1 <= p <= total]


def _storage_cookies() -> "httpx.Cookies":
    st = json.load(open(STORAGE_PATH, encoding="utf-8"))
    jar = httpx.Cookies()
    for c in st.get("cookies", []):
        jar.set(c["name"], c["value"], domain=c["domain"], path=c.get("path", "/"))
    return jar


@mcp.tool()
@_retry_on_auth_error
async def nlm_get_source_page_image(
    notebook_id: str, source_id: str, pages: str = "", width: int = 1800
) -> str:
    """소스의 쪽 이미지(스캔 PDF·캡처·사진)를 내려받아 로컬 경로를 돌려준다 (원본 대조 1.5층).

    NLM 텍스트화는 스캔·사진·손글씨 정정에서 틀리거나 빠진다(실례: 투표록 수령매수 1,800을
    지운 흔적을 1,600으로 읽음). nlm_find_in_source 로 텍스트를 대조해도 판단이 안 서는 숫자·
    정정 흔적·표를 NLM이 보관한 쪽 이미지로 직접 확인할 때 쓴다. 돌려받은 path 를 Read 도구로 연다.

    순서 조건(훅 nlm_gate.py 강제): 같은 소스를 먼저 nlm_ask 계열로 질의한 기록이 있어야 한다.
    이 도구는 질의 결과를 검증하는 용도이지 질의를 대신하는 용도가 아니다.

    Args:
        notebook_id: 노트북 ID
        source_id: 소스 ID
        pages: 받을 쪽 번호. "3", "11", "1-3", "2,5" 형식. 비우면 쪽 수만 알려 주고 받지 않는다
        width: 받을 이미지 가로 픽셀(기본 1800, 작은 글씨·정정인은 2400 권장)
    """
    client = await _get_client()
    fulltext = await client.sources.get_fulltext(notebook_id, source_id)
    urls = _page_urls(fulltext)
    out: dict = {"source_id": source_id, "title": fulltext.title, "total_pages": len(urls), "images": []}
    if not urls:
        out["note"] = ("이 소스에는 NLM이 보관한 쪽 이미지가 없다(텍스트형 소스이거나 이미지가 색인되지 않음). "
                       "nlm_find_in_source 로 대조하고, 부족하면 외부 원본 요청(2층)으로 넘긴다.")
        return json.dumps(out, ensure_ascii=False, indent=2)
    if not pages:
        out["note"] = "pages 에 쪽 번호를 주면 해당 쪽을 받는다."
        return json.dumps(out, ensure_ascii=False, indent=2)
    want = _parse_pages(pages, len(urls))
    folder = PAGE_IMAGE_DIR / notebook_id
    folder.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(cookies=_storage_cookies(), follow_redirects=True, timeout=90) as http:
        for p in want:
            u = urls[p - 1]
            big = re.sub(r"=w\d+-h\d+(-v\d+)?$", "", u) + f"=w{width}"
            r = await http.get(big)
            if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
                r = await http.get(u)
            if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
                out["images"].append({"page": p, "error": f"HTTP {r.status_code} {r.headers.get('content-type', '')}"})
                continue
            ext = ".jpg" if "jpeg" in r.headers.get("content-type", "") else ".png"
            path = folder / f"{source_id}__p{p:02d}{ext}"
            path.write_bytes(r.content)
            out["images"].append({"page": p, "path": str(path).replace("\\", "/"), "bytes": len(r.content)})
    if any("error" in i for i in out["images"]):
        out["note"] = "일부 쪽을 받지 못했다. 인증이 풀렸으면 `py -m notebooklm login` 후 다시 시도한다."
    return json.dumps(out, ensure_ascii=False, indent=2)


@mcp.tool()
@_retry_on_auth_error
async def nlm_list_notebooks() -> str:
    """사용자의 NotebookLM 노트북 전체 목록을 조회한다."""
    client = await _get_client()
    notebooks = await client.notebooks.list()
    return json.dumps(
        [
            {
                "id": nb.id,
                "title": nb.title,
                "sources_count": nb.sources_count,
                "created_at": nb.created_at.isoformat() if nb.created_at else None,
            }
            for nb in notebooks
        ],
        ensure_ascii=False,
        indent=2,
    )



if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    os.environ["PYTHONUTF8"] = "1"
    mcp.run(transport="stdio")
