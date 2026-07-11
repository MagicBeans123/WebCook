import json
import logging
import re
from typing import Any

from agent.error import ProcessError
from agent.prompt.renderer import (
    render_process_branch_planner,
    render_process_executor_system,
    render_process_master_planner,
)
from agent.llm_output import emit_list_stage, emit_stage
from agent.tool.registry import dispatch_tool
from config.config import client, config

logger = logging.getLogger(__name__)

_STEPS_RE = re.compile(r"```steps\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_BRANCH_RE = re.compile(r"```branch\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_NUMBER_PREFIX = re.compile(r"^\d+[\.\)、]\s*")
_STEP_DONE_RE = re.compile(r"\bSTEP_DONE\b", re.IGNORECASE)
_BUSINESS_OK_CODES = frozenset({1, 200, "1", "200"})


def _strip_code_fence(text: str) -> str:
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        if text.endswith("```"):
            text = text.rsplit("```", 1)[0]
    return text.strip()


def parse_steps(text: str) -> list[str]:
    match = _STEPS_RE.search(text)
    body = match.group(1) if match else _strip_code_fence(text)
    lines = []
    for line in body.splitlines():
        line = _NUMBER_PREFIX.sub("", line.strip())
        if line:
            lines.append(line)
    return lines


def parse_branch(text: str) -> list[str]:
    match = _BRANCH_RE.search(text)
    body = match.group(1) if match else _strip_code_fence(text)
    lines = []
    for line in body.splitlines():
        line = line.strip()
        if line:
            lines.append(line)
    return lines


_AUTH_SUMMARIES = frozenset({"登录", "注册"})
_AUTH_ENDPOINT_IDS = frozenset({"login", "register"})
_UPLOAD_ENDPOINT_IDS = frozenset({
    "uploadAvatar", "uploadImage", "uploadFile", "uploadShopImage",
})


_DIVERSITY_CITIES = (
    "北京", "上海", "广州", "深圳", "杭州", "成都", "武汉", "西安",
    "南京", "重庆", "天津", "苏州", "厦门", "青岛", "大连", "长沙",
)


def account_persona(account_index: int) -> dict[str, str | int]:
    """按账号序号生成差异化人设提示，避免城市/资料千篇一律。"""
    city = _DIVERSITY_CITIES[account_index % len(_DIVERSITY_CITIES)]
    return {
        "account_index": account_index + 1,
        "city_hint": city,
    }


def filter_process_keyword_map(keyword_map: dict[str, str]) -> dict[str, str]:
    """process 阶段用：剔除登录/注册与文件上传类接口。"""
    return {
        summary: eid
        for summary, eid in keyword_map.items()
        if summary not in _AUTH_SUMMARIES
        and eid not in _AUTH_ENDPOINT_IDS
        and eid not in _UPLOAD_ENDPOINT_IDS
        and "upload" not in summary.lower()
        and "上传" not in summary
    }


def build_api_catalog(
    keyword_map: dict[str, str],
    endpoints: list[dict[str, Any]],
) -> list[dict[str, str]]:
    endpoint_by_id = {ep["id"]: ep for ep in endpoints if ep.get("id")}
    catalog: list[dict[str, str]] = []
    for summary, eid in keyword_map.items():
        ep = endpoint_by_id.get(eid, {})
        catalog.append({
            "summary": summary,
            "method": ep.get("method", ""),
            "path": ep.get("path", ""),
        })
    return catalog


def _api_background(api_meta: dict[str, Any]) -> str:
    title = api_meta.get("title", "")
    desc = api_meta.get("description", "")
    base_url = api_meta.get("base_url", "")
    parts = [p for p in (title, desc, f"base_url: {base_url}" if base_url else "") if p]
    return "\n".join(parts) or "（无背景信息）"


def _chat(messages: list[dict[str, Any]], **kwargs: Any) -> str:
    response = client.chat.completions.create(
        model=config.model,
        messages=messages,
        temperature=0.2,
        **kwargs,
    )
    content = response.choices[0].message.content
    if not content:
        raise ProcessError("LLM 返回空内容")
    return content


def plan_master(
    user_focus: str,
    api_keyword_map: dict[str, str],
    api_meta: dict[str, Any],
) -> list[str]:
    prompt = render_process_master_planner(
        user_focus=user_focus,
        api_background=_api_background(api_meta),
        api_keyword_map=api_keyword_map,
    )
    content = _chat([{"role": "user", "content": prompt}])
    emit_stage("总规划 Master Planner · LLM 原始输出", content)
    steps = parse_steps(content)
    if not steps:
        raise ProcessError("总规划解析失败，未生成有效步骤")
    emit_list_stage("总规划 Master Planner · 解析步骤", steps)
    logger.info("Master Planner 生成 %s 步", len(steps))
    return steps


def plan_branch(
    current_task: str,
    api_keyword_map: dict[str, str],
    endpoints: list[dict[str, Any]],
) -> list[str]:
    catalog = build_api_catalog(api_keyword_map, endpoints)
    prompt = render_process_branch_planner(
        current_task=current_task,
        api_catalog=catalog,
    )
    content = _chat([{"role": "user", "content": prompt}])
    emit_stage(f"分支规划 Branch Planner · 任务「{current_task}」· LLM 原始输出", content)
    items = parse_branch(content)
    if not items:
        raise ProcessError(f"分支规划解析失败: {current_task}")
    emit_list_stage(f"分支规划 Branch Planner · 任务「{current_task}」· 解析接口序列", items)
    logger.info("Branch Planner [%s] 生成 %s 项", current_task, len(items))
    return items


def _assistant_tool_calls_message(message: Any) -> dict[str, Any]:
    tool_calls = []
    for tc in message.tool_calls or []:
        tool_calls.append({
            "id": tc.id,
            "type": "function",
            "function": {
                "name": tc.function.name,
                "arguments": tc.function.arguments,
            },
        })
    return {
        "role": "assistant",
        "content": message.content or "",
        "tool_calls": tool_calls,
    }


def _parse_tool_payload(raw: str) -> dict[str, Any]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {"ok": False, "error": raw}
    return parsed if isinstance(parsed, dict) else {"ok": False, "error": str(parsed)}


def _business_outcome(payload: dict[str, Any]) -> tuple[bool, str]:
    data = payload.get("data")
    if not isinstance(data, dict) or "code" not in data:
        return True, ""
    code = data.get("code")
    if code in _BUSINESS_OK_CODES:
        return True, ""
    msg = data.get("msg") or data.get("message") or ""
    return False, str(msg)


def _call_succeeded(raw_result: str) -> bool:
    payload = _parse_tool_payload(raw_result)
    http_ok = payload.get("ok", True) is not False and "error" not in payload
    biz_ok, _ = _business_outcome(payload)
    return http_ok and biz_ok


def _build_tool_observation(tool_name: str, raw_result: str) -> str:
    """将工具原始返回转为 ReAct 观察（Observation），便于模型自我纠错。"""
    payload = _parse_tool_payload(raw_result)
    http_ok = payload.get("ok", True) is not False and "error" not in payload
    biz_ok, biz_msg = _business_outcome(payload)

    lines = [f"【工具 {tool_name} 原始返回】", raw_result]
    if not http_ok:
        err = payload.get("error", "未知错误")
        status = payload.get("status_code", "")
        body = payload.get("body", "")
        lines.append(
            "【观察】HTTP 调用失败。"
            f" error={err}"
            + (f" status_code={status}" if status else "")
            + (f" body={body}" if body else "")
            + "。请根据错误信息修正 params 后重试；若字段不合法，换用合规值；同一错误最多重试 2 次。"
        )
        if "summary" in str(err) or "未找到" in str(err):
            lines.append(
                "【观察】summary 名称可能无效，请从系统提示中的「可用接口 summary」列表精确选择，一字不差。"
            )
    elif not biz_ok:
        lines.append(
            f"【观察】HTTP 成功但业务失败：{biz_msg or '见 data.code/msg'}。"
            " 请修正请求参数后重试，不要编造 id 或 url。"
        )
    else:
        lines.append(
            "【观察】调用成功。请从 data 中提取真实 id/字段供后续使用。"
            " 若本步骤目标已达成，请**立即**回复 STEP_DONE 和一句结果总结，不要继续调用工具。"
        )
    return "\n".join(lines)


def _is_step_done(content: str) -> bool:
    return bool(_STEP_DONE_RE.search(content or ""))


_REACT_NUDGE = (
    "请继续 ReAct 循环：若本步骤未完成，根据【观察】调用 call_api 或修正后重试；"
    "若已完成，请仅回复 STEP_DONE 和一句结果总结（不要编造未返回的数据）。"
)

_SUCCESS_DONE_NUDGE = (
    "接口已调用成功。若当前步骤「{branch_item}」的目标已达成，"
    "请不要再调用 call_api，直接回复 STEP_DONE 和结果摘要。"
)

_FORCE_DONE_NUDGE = (
    "已连续多次调用成功。请停止调用工具，仅回复 STEP_DONE 和本步骤结果摘要。"
)


def execute_branch_item(
    system_prompt: str,
    branch_item: str,
    openai_tools: list[dict[str, Any]],
    handlers: dict[str, Any],
    max_rounds: int | None = None,
) -> dict[str, Any]:
    max_rounds = max_rounds or config.executor_max_rounds
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": (
                f"请执行当前步骤：{branch_item}\n"
                "使用 Thought → call_api → 阅读观察 的 ReAct 方式；完成后回复 STEP_DONE。"
            ),
        },
    ]
    last_observation = ""
    success_tool_rounds = 0
    emit_stage(f"执行 Executor · 开始步骤", branch_item, limit=500)

    for round_no in range(max_rounds):
        tool_choice: str | dict = "auto"
        if success_tool_rounds >= config.executor_force_done_after:
            tool_choice = "none"
            messages.append({"role": "user", "content": _FORCE_DONE_NUDGE})

        response = client.chat.completions.create(
            model=config.model,
            messages=messages,
            tools=openai_tools,
            tool_choice=tool_choice,
            temperature=0.2,
        )
        message = response.choices[0].message
        round_label = f"执行 Executor · 第 {round_no + 1} 轮"

        if message.tool_calls:
            if message.content and message.content.strip():
                emit_stage(f"{round_label} · 思考", message.content, limit=800)
            messages.append(_assistant_tool_calls_message(message))
            round_all_ok = True
            for tc in message.tool_calls:
                raw_result = dispatch_tool(tc.function.name, tc.function.arguments, handlers)
                if not _call_succeeded(raw_result):
                    round_all_ok = False
                observation = _build_tool_observation(tc.function.name, raw_result)
                last_observation = observation
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": observation,
                })
                emit_stage(
                    f"{round_label} · 行动 {tc.function.name}",
                    f"参数:\n{tc.function.arguments}\n\n观察:\n{observation}",
                    limit=1500,
                )
                logger.info(
                    "Executor tool_call: %s args=%s",
                    tc.function.name,
                    tc.function.arguments[:200],
                )
            if round_all_ok:
                success_tool_rounds += 1
                messages.append({
                    "role": "user",
                    "content": _SUCCESS_DONE_NUDGE.format(branch_item=branch_item),
                })
            continue

        content = (message.content or "").strip()
        messages.append({"role": "assistant", "content": content})

        if _is_step_done(content):
            emit_stage(f"执行 Executor · 步骤完成", content, limit=1000)
            return {
                "done": True,
                "content": content,
                "rounds": round_no + 1,
                "last_observation": last_observation,
            }

        if content:
            emit_stage(f"{round_label} · 回复（未完成）", content, limit=800)
            messages.append({
                "role": "user",
                "content": _REACT_NUDGE,
            })
            continue

        messages.append({
            "role": "user",
            "content": "请调用 call_api 执行本步骤，或说明无法完成的原因后输出 STEP_DONE。",
        })

    emit_stage(
        "执行 Executor · 步骤失败",
        f"超过最大轮次 {max_rounds}\n最后观察:\n{last_observation}",
        limit=1500,
    )
    return {
        "done": False,
        "error": f"超过最大轮次 {max_rounds}，最后观察：{last_observation[:500]}",
    }