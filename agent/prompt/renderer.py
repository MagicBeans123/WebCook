from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from agent.schema.endpoint_analysis import EndpointAnalysis

_TEMPLATE_DIR = Path(__file__).parent / "templates"

_env = Environment(
    loader=FileSystemLoader(_TEMPLATE_DIR),
    autoescape=select_autoescape(enabled_extensions=()),
    trim_blocks=True,
    lstrip_blocks=True,
)

_DEFAULT_FOCUS = "（未指定，请仅根据接口信息推断功能）"


def _normalize_focus(user_focus: str) -> str:
    return (user_focus or "").strip() or _DEFAULT_FOCUS


def render_match_api_system() -> str:
    return _env.get_template("match_api/system.j2").render().strip()


def render_match_api_user_lite(
    api_background: str,
    user_focus: str,
    endpoint_info: dict[str, Any],
) -> str:
    return _env.get_template("match_api/user_lite.j2").render(
        api_background=api_background,
        user_focus=_normalize_focus(user_focus),
        endpoint_info=endpoint_info,
    ).strip()


def render_match_api_batch_system() -> str:
    return _env.get_template("match_api/batch_system.j2").render().strip()


def render_match_api_batch_user(
    api_background: str,
    endpoints: list[dict[str, Any]],
) -> str:
    return _env.get_template("match_api/batch_user.j2").render(
        api_background=api_background,
        endpoints=endpoints,
    ).strip()


def render_match_api_user_enriched(
    api_background: str,
    user_focus: str,
    endpoint_info: dict[str, Any],
    prior_analysis: EndpointAnalysis,
    added_fields: dict[str, Any],
    added_labels: list[str],
) -> str:
    return _env.get_template("match_api/user_enriched.j2").render(
        api_background=api_background,
        user_focus=_normalize_focus(user_focus),
        endpoint_info=endpoint_info,
        prior_analysis=prior_analysis.model_dump(),
        added_fields=added_fields,
        added_labels=added_labels,
    ).strip()


def render_process_master_planner(
    user_focus: str,
    api_background: str,
    api_keyword_map: dict[str, str],
) -> str:
    return _env.get_template("process/master_planner.j2").render(
        user_focus=_normalize_focus(user_focus),
        api_background=api_background,
        api_keyword_map=api_keyword_map,
    ).strip()


def render_process_branch_planner(
    current_task: str,
    api_catalog: list[dict[str, str]],
) -> str:
    return _env.get_template("process/branch_planner.j2").render(
        current_task=current_task,
        api_catalog=api_catalog,
    ).strip()


def render_process_executor_system(
    branch_task: str,
    current_branch_item: str,
    execution_history: list[dict[str, Any]],
    phone: str,
    api_catalog: list[dict[str, str]] | None = None,
    account_index: int = 1,
    city_hint: str = "",
) -> str:
    return _env.get_template("process/executor_system.j2").render(
        branch_task=branch_task,
        current_branch_item=current_branch_item,
        execution_history=execution_history,
        phone=phone,
        api_catalog=api_catalog or [],
        account_index=account_index,
        city_hint=city_hint,
    ).strip()
