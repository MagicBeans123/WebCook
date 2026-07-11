import json
import logging
from pathlib import Path
from typing import Any

from config.config import BASE_DIR, config

logger = logging.getLogger(__name__)


def resolve_index_path(path: str | None = None) -> Path:
    p = Path(path or config.api_index_path)
    if not p.is_absolute():
        p = BASE_DIR / p
    return p.resolve()


def _index_fingerprint(
    doc_path: str,
    endpoints: list[dict[str, Any]],
) -> dict[str, Any]:
    endpoint_ids = sorted(ep.get("id", "") for ep in endpoints if ep.get("id"))
    return {
        "doc_path": doc_path,
        "endpoint_count": len(endpoint_ids),
        "endpoint_ids": endpoint_ids,
    }


def load_keyword_map(
    doc_path: str,
    endpoints: list[dict[str, Any]],
    path: str | None = None,
) -> dict[str, str] | None:
    index_path = resolve_index_path(path)
    if not index_path.is_file():
        return None
    try:
        raw = json.loads(index_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("读取接口索引失败: %s", exc)
        return None

    stored_fp = raw.get("fingerprint", {})
    current_fp = _index_fingerprint(doc_path, endpoints)
    if stored_fp != current_fp:
        logger.info("接口索引指纹不匹配，需要重新构建")
        return None

    keyword_map = raw.get("api_keyword_map")
    if not isinstance(keyword_map, dict) or not keyword_map:
        return None

    logger.info("从持久化加载接口索引: %s (%s 条)", index_path, len(keyword_map))
    return {str(k): str(v) for k, v in keyword_map.items()}


def save_keyword_map(
    doc_path: str,
    endpoints: list[dict[str, Any]],
    keyword_map: dict[str, str],
    path: str | None = None,
) -> Path:
    index_path = resolve_index_path(path)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "fingerprint": _index_fingerprint(doc_path, endpoints),
        "api_keyword_map": keyword_map,
    }
    index_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info("接口索引已持久化: %s (%s 条)", index_path, len(keyword_map))
    return index_path
