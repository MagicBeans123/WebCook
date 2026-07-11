import json
import logging

from agent.prompt.renderer import (
    render_match_api_system,
    render_match_api_user_enriched,
    render_match_api_user_lite,
)
from agent.schema.endpoint_analysis import EndpointAnalysis
from config.config import client, config

logger = logging.getLogger(__name__)


def _parse_response(content: str) -> EndpointAnalysis:
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        if text.endswith("```"):
            text = text.rsplit("```", 1)[0]
        text = text.strip()
    return EndpointAnalysis.model_validate_json(text)


def _invoke(messages: list[dict[str, str]]) -> EndpointAnalysis:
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
        return _parse_response(content)
    except Exception:
        logger.warning("JSON 解析失败，尝试 dict 校验: %s", content[:200])
        return EndpointAnalysis.model_validate(json.loads(content))


def analyze_endpoint_lite(
    api_background: str,
    user_focus: str,
    endpoint_info: dict,
) -> EndpointAnalysis:
    messages = [
        {"role": "system", "content": render_match_api_system()},
        {
            "role": "user",
            "content": render_match_api_user_lite(
                api_background, user_focus, endpoint_info,
            ),
        },
    ]
    return _invoke(messages)


def analyze_endpoint_enriched(
    api_background: str,
    user_focus: str,
    endpoint_info: dict,
    prior_analysis: EndpointAnalysis,
    added_fields: dict,
    added_labels: list[str],
) -> EndpointAnalysis:
    messages = [
        {"role": "system", "content": render_match_api_system()},
        {
            "role": "user",
            "content": render_match_api_user_enriched(
                api_background,
                user_focus,
                endpoint_info,
                prior_analysis,
                added_fields,
                added_labels,
            ),
        },
    ]
    return _invoke(messages)
