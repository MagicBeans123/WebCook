import json
import logging
from collections.abc import Callable
from typing import Any

from langchain_core.tools import StructuredTool

from agent.tool.api_tools import create_api_tools

logger = logging.getLogger(__name__)


def _clean_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """去掉 OpenAI tools 不需要的 JSON Schema 字段。"""
    cleaned = {k: v for k, v in schema.items() if k not in ("title", "$defs", "definitions")}
    props = cleaned.get("properties")
    if isinstance(props, dict):
        cleaned["properties"] = {
            k: {pk: pv for pk, pv in v.items() if pk not in ("title",)} if isinstance(v, dict) else v
            for k, v in props.items()
        }
    return cleaned


def langchain_tool_to_openai(
    tool: StructuredTool,
    *,
    summary_keys: list[str] | None = None,
) -> dict[str, Any]:
    schema = _clean_json_schema(tool.args_schema.model_json_schema())
    if summary_keys and tool.name == "call_api":
        props = schema.get("properties")
        if isinstance(props, dict) and "summary" in props:
            props["summary"] = {
                **props["summary"],
                "enum": sorted(summary_keys),
                "description": (
                    "接口用例名，必须从可用 summary 列表中选择，大小写与空格须完全一致"
                ),
            }
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description or "",
            "parameters": schema,
        },
    }


def dispatch_tool(name: str, arguments: str, handlers: dict[str, Callable[..., str]]) -> str:
    handler = handlers.get(name)
    if not handler:
        return json.dumps({"ok": False, "error": f"未知工具: {name}"}, ensure_ascii=False)
    try:
        args = json.loads(arguments) if arguments else {}
    except json.JSONDecodeError as exc:
        return json.dumps({"ok": False, "error": f"参数 JSON 无效: {exc}"}, ensure_ascii=False)
    try:
        return handler(args)
    except Exception as exc:
        logger.exception("工具执行异常: %s", name)
        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)


def register_process_tools(
    meta: dict[str, Any],
    endpoints: list[dict[str, Any]],
    schemas: dict[str, Any],
    keyword_map: dict[str, str],
    token: str = "",
) -> tuple[list[dict[str, Any]], dict[str, Callable[..., str]]]:
    lc_tools = create_api_tools(meta, endpoints, schemas, keyword_map, token=token)
    summary_keys = list(keyword_map.keys())
    openai_tools = [
        langchain_tool_to_openai(t, summary_keys=summary_keys) for t in lc_tools
    ]
    handlers: dict[str, Callable[..., str]] = {}
    for tool in lc_tools:
        handlers[tool.name] = lambda args, t=tool: t.invoke(args)
    return openai_tools, handlers
