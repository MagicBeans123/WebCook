import json
import logging

from agent.llm_output import emit_stage
from agent.prompt.renderer import render_match_api_batch_user, render_match_api_batch_system
from agent.schema.endpoint_batch import EndpointBatchResult
from config.config import client, config

logger = logging.getLogger(__name__)


def _parse_batch_response(content: str) -> EndpointBatchResult:
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        if text.endswith("```"):
            text = text.rsplit("```", 1)[0]
        text = text.strip()
    return EndpointBatchResult.model_validate(json.loads(text))


def analyze_endpoint_batch(
    api_background: str,
    endpoints: list[dict],
) -> EndpointBatchResult:
    messages = [
        {"role": "system", "content": render_match_api_batch_system()},
        {
            "role": "user",
            "content": render_match_api_batch_user(api_background, endpoints),
        },
    ]
    response = client.chat.completions.create(
        model=config.model,
        messages=messages,
        temperature=0.2,
        response_format={"type": "json_object"},
    )
    content = response.choices[0].message.content
    if not content:
        raise ValueError("LLM 返回空内容")
    try:
        result = _parse_batch_response(content)
        summaries = "\n".join(
            f"- {item.id}: {item.summary}" for item in result.endpoints
        )
        emit_stage(
            f"接口索引 Match API · 本批 {len(endpoints)} 个接口",
            f"LLM 原始输出:\n{content}\n\n解析 summary:\n{summaries}",
            limit=2500,
        )
        return result
    except Exception:
        emit_stage("接口索引 Match API · 解析失败", content[:500])
        logger.warning("批量 JSON 解析失败: %s", content[:300])
        raise
