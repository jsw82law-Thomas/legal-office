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

    NLM 텍스트화는 스캔·사진·손글씨 정정에서 틀리거나 빠진다(예: 숫자를
    정정한 흔적을 잘못 읽음). nlm_find_in_source 로 텍스트를 대조해도 판단이 안 서는 숫자·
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



_DRIVE_ID = re.compile(r"(?:/d/|[?&]id=)([A-Za-z0-9_-]{10,})")
_DRIVE_MIME_BY_URL = (
    ("docs.google.com/document", "application/vnd.google-apps.document"),
    ("docs.google.com/spreadsheets", "application/vnd.google-apps.spreadsheet"),
    ("docs.google.com/presentation", "application/vnd.google-apps.presentation"),
)


def _drive_id(value: str) -> str:
    """드라이브 공유 주소(…/d/<ID>/…, ?id=<ID>) 또는 ID 자체에서 파일 ID를 뽑는다."""
    v = value.strip()
    m = _DRIVE_ID.search(v)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{10,}", v):
        return v
    raise ValueError("드라이브 파일 ID를 찾지 못했다: " + value)


def _drive_mime(value: str, mime_type: str) -> tuple[str, str]:
    if mime_type:
        return mime_type, "지정한 값"
    for key, mt in _DRIVE_MIME_BY_URL:
        if key in value:
            return mt, "주소로 추정"
    return "application/pdf", "기본값(PDF). 다른 유형이면 mime_type을 지정"


# 한글 파일의 업로드 형식(2026-12-14 시험). 라이브러리는 mime_type이 비면 mimetypes로 추정하는데, 그 값은
# PC 레지스트리에 따라 다르다. 한글이 설치된 PC는 .hwpx를 application/haansofthwpx로 추정해 NotebookLM이
# 처리에 실패했고, application/hwp+zip을 지정하자 처리되었다. .hwp는 application/haansofthwp로 처리되었다.
# 두 값 모두 Gemini Notebook API 문서의 업로드 허용 형식에 기재되어 있다.
_FILE_MIME_BY_SUFFIX = {
    ".hwp": "application/haansofthwp",
    ".hwpx": "application/hwp+zip",
}


def _file_mime(path: Path, mime_type: str) -> str | None:
    """kind=file 업로드 형식. 지정한 값이 우선이고, 없으면 한글 파일만 고정값, 나머지는 라이브러리 추정(None)."""
    if mime_type:
        return mime_type
    return _FILE_MIME_BY_SUFFIX.get(path.suffix.lower())


def _local_pdf_pages(path: Path) -> int | None:
    """로컬 PDF의 쪽수. PDF가 아니거나 읽지 못하면 None."""
    if path.suffix.lower() != ".pdf":
        return None
    try:
        try:
            import pymupdf
        except ImportError:
            import fitz as pymupdf
        with pymupdf.open(str(path)) as d:
            return d.page_count
    except Exception:
        return None


async def _page_check(client, notebook_id: str, source_id: str, expected: int | None, timeout: int) -> dict:
    """올린 PDF 소스의 쪽 이미지 수를 로컬 쪽수와 비교한다(2026-10-22).

    NLM은 스캔 PDF를 약 200쪽에서 끊어 보관했고, 쪽이 아니라 조각 이미지로 보관하는 경우도 있다. 쪽 이미지는
    처리 완료(READY) 뒤에도 늦게 채워질 수 있어, 수가 기대값에 닿거나 더 늘지 않을 때까지 15초 간격으로 다시 센다.
    본문은 돌려주지 않고 개수만 센다(질의 대체 아님).
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    last, same, count, chars = -1, 0, 0, None
    while True:
        ft = await client.sources.get_fulltext(notebook_id, source_id)
        count, chars = len(_page_urls(ft)), ft.char_count
        if expected and count >= expected:
            break
        same = same + 1 if count == last else 0
        last = count
        if same >= (2 if count else 3) or loop.time() >= deadline:
            break
        await asyncio.sleep(15)
    out: dict = {"expected_pages": expected, "page_images": count, "char_count": chars}
    if expected is None:
        out["status"] = "쪽수 모름"
    elif count == expected:
        out["status"] = "일치"
    elif count == 0:
        out["status"] = "쪽 이미지 없음"
        out["note"] = ("텍스트형 PDF라 쪽 이미지를 만들지 않았거나 아직 처리 중일 수 있다. 소스를 지정한 nlm_ask로 "
                       "마지막 쪽 내용을 물어 끝까지 들어갔는지 확인한다.")
    elif count < expected:
        out["status"] = "부족"
        out["note"] = ("쪽 이미지가 %d개 모자란다. NLM은 백지에 가까운 쪽을 이미지로 만들지 않으므로 "
                       "몇 개 차이는 끝이 잘린 것이 아닐 수 있다. 마지막 쪽 이미지"
                       "(nlm_get_source_page_image pages=%d)를 원본 마지막 쪽과 대조하거나, 소스를 지정한 nlm_ask로 마지막 쪽 "
                       "내용을 물어 끝까지 들어갔는지 가린다. 잘렸으면 더 작게 나눠 다시 올리자고 보고한다."
                       % (expected - count, count))
    else:
        out["status"] = "조각 의심"
        out["note"] = ("쪽 이미지가 쪽수보다 많다. 쪽 단위가 아니라 조각 이미지로 보관된 것으로 보이며, "
                       "쪽 이미지 번호로 기록 쪽을 찾을 수 없다. 사용자에게 보고한다.")
    return out


@mcp.tool()
@_retry_on_auth_error
async def nlm_add_source(
    notebook_id: str,
    kind: str,
    value: str,
    title: str = "",
    mime_type: str = "",
    wait: bool = True,
    wait_timeout: int = 180,
    page_check_timeout: int = 180,
) -> str:
    """노트북에 소스를 올린다(2026-10-18 도입). 노트북 내용을 바꾸는 도구다. 사용자가 자료를 주며 올려 달라고
    했으면 어느 노트북에 몇 개를 올리는지 한 줄로 알리고 바로 올린다. 그 밖의 경우는 먼저 승인을 받는다
    (2026-10-22, CLAUDE.md 'NLM 소스 갱신').

    150쪽이 넘는 PDF는 통째로 올리지 않는다. NLM이 약 200쪽에서 끊어 보관하므로 ${CLAUDE_PLUGIN_ROOT}/tools/nlm_split.py 로
    나눈 뒤 nlm_add_manifest 로 올린다. kind=file 로 PDF를 올리면 처리가 끝난 뒤 쪽 이미지 수를 로컬 쪽수와
    비교해 page_check 로 돌려준다(일치·부족·조각 의심·쪽 이미지 없음).

    kind 별 value:
      - file: 로컬 파일 경로(PDF·DOCX·TXT·HWP·HWPX·이미지 등). mime_type을 비우면 확장자로 추정하고,
        HWP·HWPX는 NotebookLM이 처리하는 형식을 자동 지정한다(2026-12-14 시험, 응답의 mime_type에 표시)
      - url: 웹 주소
      - text: 본문 텍스트. title 필수
      - drive: 구글 드라이브 공유 주소 또는 파일 ID(링크로 가져오기). Docs·Sheets·Slides는 주소로 유형을 알아내고,
        drive.google.com/file/d/… 는 mime_type을 주지 않으면 PDF로 본다. 응답의 mime_note로 추정 근거를 알린다
      - drive_file: 드라이브 주소 또는 ID. 파일을 내려받아 다시 올린다(유형을 모르는 이진 파일용). Google Docs에
        쓰면 드라이브가 HTTP 500을 돌려줬다(2026-10-18) — Docs·Sheets·Slides·PDF는 drive로 올린다

    올린 뒤에는 nlm_list_sources로 들어갔는지 확인하고, 사건 폴더가 있으면 notebook.json의
    source_count·source_ids를 갱신한다(CLAUDE.md "NLM 소스 갱신").

    Args:
        notebook_id: 노트북 ID
        kind: file | url | text | drive | drive_file
        value: kind에 따른 값(경로·주소·본문·드라이브 주소/ID)
        title: 소스 제목(text는 필수, 나머지는 비우면 파일명·원제목)
        mime_type: file·drive에서 유형을 직접 지정할 때
        wait: 처리가 끝나(READY) 돌아올 때까지 기다릴지
        wait_timeout: 기다리는 최대 초
        page_check_timeout: PDF 쪽수 확인에서 쪽 이미지가 채워지기를 기다리는 최대 초(0이면 확인하지 않음)
    """
    client = await _get_client()
    kind = kind.strip().lower()
    t = title.strip() or None
    out: dict = {"kind": kind}
    if kind == "file":
        p = Path(value).expanduser()
        if not p.is_file():
            return json.dumps({"error": "파일이 없다: " + str(p)}, ensure_ascii=False)
        pages = _local_pdf_pages(p)
        if pages and pages > 150:
            out["warning"] = ("%d쪽 PDF다. NLM은 약 200쪽에서 끊어 보관하므로 nlm_split.py로 나눠 "
                              "nlm_add_manifest로 올리는 것이 원칙이다." % pages)
        mt = _file_mime(p, mime_type)
        if mt and not mime_type:
            out["mime_type"] = mt + " (확장자로 자동 지정)"
        src = await client.sources.add_file(
            notebook_id, p, mt, wait=wait, wait_timeout=wait_timeout, title=t)
        if pages and wait and page_check_timeout > 0:
            out["page_check"] = await _page_check(client, notebook_id, src.id, pages, page_check_timeout)
    elif kind == "url":
        src = await client.sources.add_url(
            notebook_id, value.strip(), wait=wait, wait_timeout=wait_timeout, title=t)
    elif kind == "text":
        if not t:
            return json.dumps({"error": "text 소스는 title이 필요하다"}, ensure_ascii=False)
        src = await client.sources.add_text(
            notebook_id, t, value, wait=wait, wait_timeout=wait_timeout)
    elif kind == "drive":
        fid = _drive_id(value)
        mt, why = _drive_mime(value, mime_type)
        out.update({"drive_file_id": fid, "mime_type": mt, "mime_note": why})
        src = await client.sources.add_drive(
            notebook_id, fid, t or fid, mime_type=mt, wait=wait, wait_timeout=wait_timeout)
    elif kind == "drive_file":
        fid = _drive_id(value)
        out["drive_file_id"] = fid
        src = await client.sources.add_drive_file(
            notebook_id, fid, title=t, wait=wait, wait_timeout=wait_timeout)
    else:
        return json.dumps({"error": "kind는 file | url | text | drive | drive_file 중 하나"}, ensure_ascii=False)
    out["source"] = _format_source(src)
    out["note"] = ("nlm_list_sources로 소스가 들어갔는지 확인하고, 사건 폴더의 notebook.json "
                   "source_count·source_ids를 갱신한다. is_ready가 false면 처리 중이다.")
    return json.dumps(out, ensure_ascii=False, indent=2)


SOURCE_LIMIT = int(os.environ.get("NLM_SOURCE_LIMIT", "300"))  # 노트북당 소스 수 한도


def _save_manifest(path: Path, manifest: dict) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


@mcp.tool()
@_retry_on_auth_error
async def nlm_add_manifest(
    notebook_id: str,
    manifest_path: str,
    max_files: int = 5,
    page_check_timeout: int = 180,
) -> str:
    """nlm_split.py 가 만든 manifest.json 의 조각 PDF를 차례로 올리고 조각마다 쪽수를 확인한다(2026-10-22).

    올리기 전 알림·승인은 nlm_add_source 와 같다. 한 번에 max_files 개까지 올리고(도구 호출 시간 제한 대비),
    올린 조각에는 manifest.json 에 source_id·page_check 를 적어 둔다. 같은 manifest 로 다시 부르면 남은 조각부터
    잇는다. 노트북에 같은 제목의 소스가 이미 있으면 올리지 않고 그 ID를 적는다(중단 뒤 재개 대비).
    노트북 소스 수가 NLM_SOURCE_LIMIT(기본 300)를 넘게 되면 멈추고 알린다. 한도(rate limit)에 걸려도 멈춘다.

    끝나면 page_check 가 '일치'가 아닌 조각을 사용자에게 보고한다. 다시 나눠 올리는 일은 보고 뒤에 한다.

    Args:
        notebook_id: 노트북 ID
        manifest_path: manifest.json 의 절대 경로
        max_files: 이번 호출에서 올릴 최대 조각 수
        page_check_timeout: 조각마다 쪽 이미지가 채워지기를 기다리는 최대 초(0이면 확인하지 않음)
    """
    mpath = Path(manifest_path).expanduser()
    if not mpath.is_file():
        return json.dumps({"error": "manifest.json이 없다: " + str(mpath)}, ensure_ascii=False)
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    chunks = manifest.get("chunks") or []
    client = await _get_client()
    listed = await client.sources.list(notebook_id)
    # 처리가 끝난 소스만 '이미 있음'으로 본다. 업로드 중 실패해 남은 소스(is_ready false)는 건너뛰지 않고 알린다
    existing = {s.title: s.id for s in listed if s.is_ready}
    broken = {s.title: s.id for s in listed if not s.is_ready}
    n_sources = len(listed)
    results, stop = [], None
    for c in chunks:
        if len([r for r in results if r.get("uploaded")]) >= max_files:
            break
        if c.get("source_id"):
            continue
        if c["file"] in existing:
            c.update({"source_id": existing[c["file"]], "note": "이미 노트북에 있어 올리지 않음"})
            _save_manifest(mpath, manifest)
            results.append({"file": c["file"], "source_id": c["source_id"], "note": c["note"]})
            continue
        if n_sources >= SOURCE_LIMIT:
            stop = "노트북 소스 수가 %d개 한도에 닿았다. 노트북을 나눠야 한다." % SOURCE_LIMIT
            break
        p = Path(c["path"])
        if not p.is_file():
            stop = "조각 파일이 없다: " + str(p)
            break
        src, err = None, None
        # 네트워크 오류만 한 번 다시 올린다(2026-10-22 실제 시험에서 upload_finalize 실패 뒤 재시도로 성공).
        # 처리 실패(SourceProcessingError 등)는 다시 올려도 깨진 소스만 늘었으므로 바로 멈춘다.
        for attempt in range(2):
            try:
                src = await client.sources.add_file(
                    notebook_id, p, None, wait=True, wait_timeout=300, title=c["file"])
                break
            except RateLimitError:
                err = "rate_limited"
                break
            except Exception as e:
                err = f"{type(e).__name__}: {e}"[:300]
                n_sources += 1  # 실패해도 깨진 소스가 남을 수 있다
                if "Network" not in type(e).__name__:
                    break
        if src is None:
            if err == "rate_limited":
                stop = "rate_limited: NotebookLM 한도에 걸렸다. 한도가 풀린 뒤 같은 manifest로 다시 부른다."
            else:
                c["error"] = err
                _save_manifest(mpath, manifest)
                stop = "올리기 실패: " + c["file"] + " — " + err
            break
        n_sources += 1
        c["source_id"] = src.id
        _save_manifest(mpath, manifest)
        if page_check_timeout > 0:
            c["page_check"] = await _page_check(client, notebook_id, src.id, c.get("pages"), page_check_timeout)
            _save_manifest(mpath, manifest)
        results.append({"file": c["file"], "source_id": src.id, "uploaded": True,
                        "page_check": c.get("page_check")})
    remaining = [c["file"] for c in chunks if not c.get("source_id")]
    not_ok = [{"file": c["file"], "page_check": c["page_check"]} for c in chunks
              if c.get("page_check") and c["page_check"].get("status") != "일치"]
    out: dict = {"this_call": results, "remaining": len(remaining), "total": len(chunks),
                 "page_check_not_ok": not_ok, "notebook_sources": n_sources}
    if stop:
        out["stopped"] = stop
    if broken:
        out["broken_sources"] = [{"title": t, "source_id": i} for t, i in broken.items()]
        out["broken_note"] = ("처리되지 않은 소스가 노트북에 남아 있다(업로드 실패 흔적일 수 있음). 지우는 도구가 없으니 "
                              "사용자에게 NotebookLM 화면에서 지워 달라고 알린다.")
    out["note"] = ("남은 조각이 있으면 같은 manifest로 다시 부른다. 다 올리면 nlm_list_sources로 확인하고 "
                   "notebook.json의 source_count·source_ids를 갱신한다. page_check_not_ok는 사용자에게 보고한다.")
    return json.dumps(out, ensure_ascii=False, indent=2)


@mcp.tool()
@_retry_on_auth_error
async def nlm_create_notebook(title: str) -> str:
    """새 NotebookLM 노트북을 만든다(2026-10-18 도입). 사용자 승인 뒤에만 쓴다.
    만든 뒤 사건 폴더의 notebook.json에 ID를 기재한다(${CLAUDE_PLUGIN_ROOT}/rules/notebooklm.md).

    Args:
        title: 노트북 이름
    """
    client = await _get_client()
    nb = await client.notebooks.create(title)
    return json.dumps(
        {"id": nb.id, "title": nb.title,
         "created_at": nb.created_at.isoformat() if nb.created_at else None},
        ensure_ascii=False, indent=2)


CASES_DIR = Path(os.environ.get("NLM_CASES_DIR", r"cases"))


def _registered_case_of(notebook_id: str) -> str | None:
    """사건 폴더의 notebook.json에 등록된 노트북이면 그 폴더 이름을 돌려준다."""
    if not CASES_DIR.is_dir():
        return None
    for nb_json in CASES_DIR.glob("*/notebook.json"):
        try:
            if json.load(open(nb_json, encoding="utf-8")).get("notebook_id") == notebook_id:
                return nb_json.parent.name
        except Exception:
            continue
    return None


@mcp.tool()
@_retry_on_auth_error
async def nlm_delete_notebook(notebook_id: str, confirm_title: str) -> str:
    """노트북을 통째로 지운다(2026-10-18 도입, 되돌릴 수 없음). 사용자 승인 뒤에만 쓴다.

    보호 장치: ① 사건 폴더(cases/*/notebook.json)에 등록된 노트북은 거부한다
    ② confirm_title이 노트북의 현재 제목과 한 글자도 다르지 않아야 지운다.

    Args:
        notebook_id: 지울 노트북 ID
        confirm_title: 그 노트북의 제목을 그대로 다시 입력
    """
    client = await _get_client()
    case = _registered_case_of(notebook_id)
    if case:
        return json.dumps({"error": f"사건 폴더 '{case}'에 등록된 노트북이라 지우지 않는다"}, ensure_ascii=False)
    nb = next((n for n in await client.notebooks.list() if n.id == notebook_id), None)
    if nb is None:
        return json.dumps({"error": "그 ID의 노트북이 없다"}, ensure_ascii=False)
    if nb.title != confirm_title:
        return json.dumps({"error": "confirm_title이 노트북 제목과 다르다", "actual_title": nb.title}, ensure_ascii=False)
    await client.notebooks.delete(notebook_id)
    return json.dumps({"deleted": notebook_id, "title": nb.title}, ensure_ascii=False)


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    os.environ["PYTHONUTF8"] = "1"
    mcp.run(transport="stdio")
