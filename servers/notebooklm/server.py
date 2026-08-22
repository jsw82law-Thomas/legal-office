"""NotebookLM MCP Server — wraps notebooklm-py async API for Claude Code."""

from __future__ import annotations

import asyncio
import functools
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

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
