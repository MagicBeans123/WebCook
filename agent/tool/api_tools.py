import json
import logging
from typing import Any

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from util.api_caller import ApiCallError, ApiCaller

logger = logging.getLogger(__name__)


class CallApiInput(BaseModel):
    summary: str = Field(
        description="接口用例名，必须从系统提示中的「可用接口 summary」列表选择，名称须完全一致",
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="请求参数键值对，按 endpoint 的 path/query/header/body 字段名传入",
    )


def _format_result(result: dict[str, Any]) -> str:
    return json.dumps(result, ensure_ascii=False, indent=2)


def create_call_api_tool(caller: ApiCaller, token: str = "") -> StructuredTool:
    """基于当前 ApiCaller 实例创建供模型调用的 call_api 工具。"""

    def _call_api(summary: str, params: dict[str, Any] | None = None) -> str:
        try:
            result = caller.call_by_summary(summary, params or {}, token=token)
            return _format_result(result)
        except ApiCallError as e:
            logger.warning("call_api 失败: %s", e.message)
            return json.dumps(
                {"ok": False, "error": e.message, "status_code": e.status_code, "body": e.body},
                ensure_ascii=False,
                indent=2,
            )
        except Exception as e:
            logger.exception("call_api 异常")
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2)

    return StructuredTool.from_function(
        func=_call_api,
        name="call_api",
        description=(
            "调用后端 HTTP 接口（ReAct 行动）。summary 必须从系统提示列出的可用 summary 中选择；"
            "params 键名与 API 文档一致。失败时根据【观察】修正后重试。"
        ),
        args_schema=CallApiInput,
    )


def create_api_tools(
    meta: dict[str, Any],
    endpoints: list[dict[str, Any]],
    schemas: dict[str, Any],
    keyword_map: dict[str, str],
    token: str = "",
) -> list[StructuredTool]:
    caller = ApiCaller.from_catalog(meta, endpoints, schemas, keyword_map)
    return [create_call_api_tool(caller, token=token)]
