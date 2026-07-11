import logging
import re
from typing import Any, Callable

from agent.llm_match import analyze_endpoint_batch
from config.config import config
from util.api_index_store import load_keyword_map, save_keyword_map

logger = logging.getLogger(__name__)

_AUTH_ID = {
    "login": "登录",
    "register": "注册",
}
_LOGIN_PATH = re.compile(r"/login/?$", re.IGNORECASE)
_REGISTER_PATH = re.compile(r"/register/?$", re.IGNORECASE)


class EndpointMatcher:

    @staticmethod
    def _api_background(api_meta: dict[str, Any]) -> str:
        title = api_meta.get("title", "")
        description = api_meta.get("description", "")
        if title and description:
            return f"{title}：{description}"
        return title or description or "（无背景信息）"

    @staticmethod
    def _canonical_auth_action(endpoint: dict[str, Any]) -> str | None:
        endpoint_id = (endpoint.get("id") or "").strip()
        path = (endpoint.get("path") or "").strip()
        if endpoint_id in _AUTH_ID:
            return _AUTH_ID[endpoint_id]
        if _LOGIN_PATH.search(path):
            return "登录"
        if _REGISTER_PATH.search(path):
            return "注册"
        return None

    @staticmethod
    def _normalize_summary(summary: str, endpoint: dict[str, Any]) -> str:
        auth = EndpointMatcher._canonical_auth_action(endpoint)
        if auth:
            return auth
        return (summary or "").strip()

    @staticmethod
    def _put_map(keyword_map: dict[str, str], keyword: str, endpoint_id: str) -> None:
        key = keyword.strip()
        if not key:
            return
        if key in keyword_map and keyword_map[key] != endpoint_id:
            logger.warning(
                "summary 冲突: %s 已指向 %s，覆盖为 %s",
                key, keyword_map[key], endpoint_id,
            )
        keyword_map[key] = endpoint_id

    @staticmethod
    def _batch_item(endpoint: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": endpoint.get("id", ""),
            "method": endpoint.get("method", ""),
            "path": endpoint.get("path", ""),
            "tags": endpoint.get("tags", []),
            "summary": (endpoint.get("summary") or "").strip(),
        }

    @staticmethod
    def _resolve_without_llm(endpoint: dict[str, Any]) -> str | None:
        auth = EndpointMatcher._canonical_auth_action(endpoint)
        if auth:
            return auth
        doc_summary = (endpoint.get("summary") or "").strip()
        if doc_summary:
            return EndpointMatcher._normalize_summary(doc_summary, endpoint)
        return None

    @staticmethod
    def _fallback_summary(endpoint: dict[str, Any]) -> str:
        method = endpoint.get("method", "")
        path = endpoint.get("path", "")
        return f"{method} {path}".strip()

    @staticmethod
    def _chunked(items: list[dict[str, Any]], size: int) -> list[list[dict[str, Any]]]:
        return [items[i:i + size] for i in range(0, len(items), size)]

    @staticmethod
    def _build_batches(
        endpoints: list[dict[str, Any]],
        keyword_map: dict[str, str],
        batch_size: int,
    ) -> list[list[dict[str, Any]]]:
        pending: list[dict[str, Any]] = []
        for endpoint in endpoints:
            endpoint_id = endpoint.get("id", "")
            if not endpoint_id:
                continue
            preset = EndpointMatcher._resolve_without_llm(endpoint)
            if preset:
                EndpointMatcher._put_map(keyword_map, preset, endpoint_id)
                continue
            pending.append(endpoint)
        return EndpointMatcher._chunked(pending, batch_size)

    @staticmethod
    def _apply_batch_result(
        batch: list[dict[str, Any]],
        result_endpoints: list[Any],
        keyword_map: dict[str, str],
        endpoint_by_id: dict[str, dict[str, Any]],
    ) -> None:
        returned = {item.id: item.summary for item in result_endpoints}
        for endpoint in batch:
            endpoint_id = endpoint.get("id", "")
            summary = returned.get(endpoint_id, "").strip()
            if not summary:
                summary = EndpointMatcher._fallback_summary(endpoint)
            summary = EndpointMatcher._normalize_summary(
                summary,
                endpoint_by_id.get(endpoint_id, endpoint),
            )
            EndpointMatcher._put_map(keyword_map, summary, endpoint_id)

    @staticmethod
    def build_index(
        endpoints: list[dict[str, Any]],
        api_schemas: dict[str, Any],
        api_meta: dict[str, Any],
        user_focus: str = "",
        doc_path: str = "",
        batch_size: int | None = None,
        analyze_batch_fn: Callable[[str, list[dict]], Any] | None = None,
    ) -> dict[str, str]:
        _ = api_schemas, user_focus  # 批量模式不再使用相关性与单接口 enrich
        batch_size = batch_size or config.match_batch_size
        analyze_batch_fn = analyze_batch_fn or analyze_endpoint_batch
        api_background = EndpointMatcher._api_background(api_meta)
        endpoint_by_id = {ep["id"]: ep for ep in endpoints if ep.get("id")}

        cached = load_keyword_map(doc_path, endpoints) if doc_path else None
        if cached:
            return cached

        keyword_map: dict[str, str] = {}
        batches = EndpointMatcher._build_batches(endpoints, keyword_map, batch_size)

        for idx, batch in enumerate(batches, start=1):
            batch_items = [EndpointMatcher._batch_item(ep) for ep in batch]
            logger.info("批量解析接口 %s/%s，本批 %s 个", idx, len(batches), len(batch_items))
            try:
                result = analyze_batch_fn(api_background, batch_items)
                EndpointMatcher._apply_batch_result(
                    batch, result.endpoints, keyword_map, endpoint_by_id,
                )
            except Exception:
                logger.exception("批量 LLM 分析失败，使用 fallback: batch=%s", idx)
                for endpoint in batch:
                    endpoint_id = endpoint.get("id", "")
                    summary = EndpointMatcher._fallback_summary(endpoint)
                    EndpointMatcher._put_map(keyword_map, summary, endpoint_id)

        if doc_path:
            save_keyword_map(doc_path, endpoints, keyword_map)
        return keyword_map
