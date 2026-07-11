from typing import Any, List
from config.config import config, config_log
from agent.llm_process import (
    account_persona,
    build_api_catalog,
    execute_branch_item,
    filter_process_keyword_map,
    plan_branch,
    plan_master,
)
from agent.prompt.renderer import render_process_executor_system
from agent.tool.registry import register_process_tools
from util import DataHelper, ApiDocHelper, EndpointMatcher, ApiCallError, AuthHelper
from pydantic import BaseModel, Field
from langgraph.types import interrupt, Command
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
import logging as log
from annotation.annotation import set_state
from agent.error import (
    InvalidInputError,
    AccountGenerateError,
    DataLoadError,
    ProcessError,
    FormatDocError,
    MatchApiError,
    RegisterError,
    LoginError,
)

config_log()
logger = log.getLogger(__name__)


class State(BaseModel):
    messages: List[str] = Field(default_factory=lambda: []) # 消息，用于具体的runner框架
    error: str = Field(default_factory=lambda: "") # 错误类型名
    error_detail: str = Field(default_factory=lambda: "") # 错误详情（可读）
    accounts: list[list[str]] = Field(default_factory=list) # 这一个批次的处理（list 便于 checkpoint 序列化）
    handled: int = Field(default_factory=lambda: 0) # 处理多少
    state: str = Field(default_factory=lambda: "") # 当前节点
    handling: str = Field(default_factory=lambda: "") # 正在处理哪个账号
    doc_handled: bool = Field(default_factory=lambda: False) # api文档是否处理完成
    doc_path: str = Field(default_factory=lambda: "") # api文档路径

    api_meta: dict[str, Any] = Field(default_factory=dict) # API 根信息：title、base_url 等
    api_endpoints: list[dict[str, Any]] = Field(default_factory=list) # 展平后的接口列表
    api_schemas: dict[str, Any] = Field(default_factory=dict) # DTO/config 定义（未展开）

    user_focus: str = Field(default_factory=lambda: "") # 用户冷启动关注点
    api_keyword_map: dict[str, str] = Field(default_factory=dict) # 相关：summary -> endpoint id
    api_exclude_keyword_map: dict[str, str] = Field(default_factory=dict) # 无关：summary -> endpoint id
    api_indexed: bool = Field(default_factory=lambda: False) # 是否已完成接口索引

    token: str = Field(default_factory=lambda: "") # 当前账号登录 token

    plan_steps: list[str] = Field(default_factory=list) # 总规划（批次级）
    current_step: int = Field(default_factory=lambda: 0) # 当前总步骤索引
    execution_history: list[dict[str, Any]] = Field(default_factory=list) # 本账号执行记录

# ── 错误路由 ─────────────────────────────────────────
# 外部错误（用户输入）→ 原节点重试
# ProcessError（单账号）→ 跳过当前账号，继续下一账号
# 其他内部错误 → fail → END

_USER_INPUT_ERRORS = {InvalidInputError.__name__}

_USER_ERROR_ROUTE = {
    ("InvalidInputError",   "account_create"): "account_create",
    ("InvalidInputError",   "loaddata"):       "loaddata",
}


def _persist(state: State) -> dict[str, Any]:
    """LangGraph 通过返回值合并状态，节点内原地修改不会写入 checkpoint。"""
    return state.model_dump()


def _user_error_command(state: State, node: str) -> Command:
    route = _USER_ERROR_ROUTE.get((state.error, node))
    if route:
        logger.warning("用户输入错误，重试: (%s, %s) → %s", state.error, node, route)
        return Command(update=_persist(state), goto=route)
    logger.warning("未匹配的用户错误路由: (%s, %s)，留在 %s", state.error, node, node)
    return Command(update=_persist(state), goto=node)


def _route_on_error(state: State, node: str) -> Command:
    if state.error in _USER_INPUT_ERRORS:
        return _user_error_command(state, node)
    logger.error("内部错误，终止流程: (%s, %s) → fail", state.error, node)
    return Command(update=_persist(state), goto="fail")


def _doc_next_node(state: State) -> str:
    if not state.doc_handled:
        return "format_doc"
    if not state.api_indexed:
        return "collect_focus"
    return "register"


# ── 节点 ────────────────────────────────────────────

@set_state()
def entry(state: State):
    logger.info("冷启动项目入口")
    return


@set_state()
def account_create(state: State):
    logger.info("目前有%s条账号记录，未使用的有%s条",
                DataHelper.show_all(), DataHelper.show_not_handled())
    user_input = interrupt("您这次想生成多少新建账号：")
    try:
        num = int(user_input)
        if num < 0:
            raise InvalidInputError()
        DataHelper.generate_account(num)
        logger.info("完成生成%s条账号", num)
        state.error = ""
    except InvalidInputError as e:
        logger.warning("输入验证失败: %s", e.message)
        state.error = type(e).__name__
    except ValueError:
        ie = InvalidInputError()
        logger.warning("输入验证失败: %s", ie.message)
        state.error = type(ie).__name__
    except Exception as e:
        logger.exception("账号生成异常")
        state.error = AccountGenerateError(str(e)).__class__.__name__
    if state.error:
        return _route_on_error(state, "account_create")
    return Command(update=_persist(state), goto="loaddata")


@set_state()
def loaddata(state: State):
    logger.info("目前有%s条账号记录，未使用的有%s条",
                DataHelper.show_all(), DataHelper.show_not_handled())
    user_input = interrupt("您这次想处理多少账号：")
    try:
        num = int(user_input)
        if num < 0:
            raise InvalidInputError()
        if num == 0:
            state.error = ""
            return Command(update=_persist(state), goto=_doc_next_node(state))
        accounts = DataHelper.load_left(num)
        if not accounts:
            raise DataLoadError()
        state.accounts = [list(row) for row in accounts]
        state.handled = 0
        state.error = ""
        logger.info("已加载 %s 个账号", len(state.accounts))
    except InvalidInputError as e:
        logger.warning("输入验证失败: %s", e.message)
        state.error = type(e).__name__
    except DataLoadError as e:
        logger.warning("数据加载失败: %s", e.message)
        state.error = type(e).__name__
    except ValueError:
        ie = InvalidInputError()
        logger.warning("输入验证失败: %s", ie.message)
        state.error = type(ie).__name__
    except Exception as e:
        logger.exception("数据加载异常")
        state.error = DataLoadError(str(e)).__class__.__name__
    if state.error:
        return _route_on_error(state, "loaddata")
    return Command(update=_persist(state), goto=_doc_next_node(state))


def _account_next_node(state: State) -> str:
    if state.accounts and state.handled < len(state.accounts):
        return "register"
    return END


@set_state()
def register(state: State):
    if not state.accounts or state.handled >= len(state.accounts):
        logger.warning("无待处理账号，跳过账号流程")
        return Command(update=_persist(state), goto=END)
    phone, _ = state.accounts[state.handled]
    state.handling = phone
    state.error = ""
    logger.info("register 节点（选取账号）: %s", phone)
    return Command(update=_persist(state), goto="api_register")


@set_state()
def api_register(state: State):
    """调用注册接口：api_keyword_map['注册'] -> endpoint"""
    phone, password = state.accounts[state.handled]
    try:
        caller = AuthHelper.make_caller(
            state.api_meta,
            state.api_endpoints,
            state.api_schemas,
            state.api_keyword_map,
        )
        code = AuthHelper.fetch_verify_code(caller, phone, config.sms_code)
        endpoint_id = AuthHelper.resolve_endpoint_id(caller, "注册", "register")
        caller.call(
            endpoint_id,
            {
                "phone": phone,
                "password": password,
                "code": code,
                "nickName": f"技术博主{phone[-4:]}",
            },
        )
        state.error = ""
        logger.info("注册成功: %s", phone)
    except ApiCallError as exc:
        if AuthHelper.is_already_registered(exc):
            logger.warning("账号已存在，跳过注册: %s", phone)
            state.error = ""
        else:
            logger.error("注册失败: %s", exc.message)
            state.error_detail = exc.message
            state.error = RegisterError(exc.message).__class__.__name__
    except Exception as exc:
        logger.exception("注册异常")
        state.error_detail = str(exc)
        state.error = RegisterError(str(exc)).__class__.__name__
    if state.error:
        return _route_on_error(state, "api_register")
    return Command(update=_persist(state), goto="api_login")


@set_state()
def api_login(state: State):
    """调用登录接口：api_keyword_map['登录'] -> endpoint，写入 state.token"""
    phone, password = state.accounts[state.handled]
    try:
        caller = AuthHelper.make_caller(
            state.api_meta,
            state.api_endpoints,
            state.api_schemas,
            state.api_keyword_map,
        )
        code = AuthHelper.fetch_verify_code(caller, phone, config.sms_code)
        endpoint_id = AuthHelper.resolve_endpoint_id(caller, "登录", "login")
        result = caller.call(
            endpoint_id,
            {
                "phone": phone,
                "password": password,
                "code": code,
            },
        )
        state.token = AuthHelper.extract_token(result)
        state.error = ""
        logger.info("登录成功: %s", phone)
    except ApiCallError as exc:
        logger.error("登录失败: %s", exc.message)
        state.error_detail = exc.message
        state.error = LoginError(exc.message).__class__.__name__
    except Exception as exc:
        logger.exception("登录异常")
        state.error_detail = str(exc)
        state.error = LoginError(str(exc)).__class__.__name__
    if state.error:
        return _route_on_error(state, "api_login")
    return Command(update=_persist(state), goto="process")


@set_state()
def process(state: State):
    phone, _ = state.accounts[state.handled]
    try:
        tool_map = filter_process_keyword_map(state.api_keyword_map)
        api_catalog = build_api_catalog(tool_map, state.api_endpoints)
        persona = account_persona(state.handled)
        openai_tools, handlers = register_process_tools(
            state.api_meta,
            state.api_endpoints,
            state.api_schemas,
            tool_map,
            token=state.token,
        )

        if not state.plan_steps:
            state.plan_steps = plan_master(
                state.user_focus,
                tool_map,
                state.api_meta,
            )

        while state.current_step < len(state.plan_steps):
            current_task = state.plan_steps[state.current_step]
            branch_items = plan_branch(
                current_task,
                tool_map,
                state.api_endpoints,
            )

            for item in branch_items:
                system = render_process_executor_system(
                    branch_task=current_task,
                    current_branch_item=item,
                    execution_history=state.execution_history,
                    phone=phone,
                    api_catalog=api_catalog,
                    account_index=persona["account_index"],
                    city_hint=persona["city_hint"],
                )
                outcome = execute_branch_item(
                    system, item, openai_tools, handlers,
                )
                if not outcome.get("done"):
                    raise ProcessError(outcome.get("error", "执行失败"))
                state.execution_history.append({
                    "task": current_task,
                    "branch": item,
                    "result": outcome.get("content") or outcome,
                })

            state.current_step += 1
            logger.info("完成总步骤 %s/%s: %s", state.current_step, len(state.plan_steps), current_task)

        state.error = ""
    except ProcessError as exc:
        logger.error("处理账号失败，跳过当前账号: %s", exc.message)
        state.error_detail = exc.message
        state.error = ""
        return Command(update=_persist(state), goto="save")
    except Exception as exc:
        logger.exception("处理账号异常，跳过当前账号")
        state.error_detail = str(exc)
        state.error = ""
        return Command(update=_persist(state), goto="save")
    if state.error:
        return _route_on_error(state, "process")
    return Command(update=_persist(state), goto="save")


@set_state()
def save(state: State):
    try:
        DataHelper.update_cursor()
        state.handled += 1
        if state.error_detail:
            logger.warning("上一账号处理有失败记录: %s", state.error_detail)
        logger.info("已保存进度，本批次已处理 %s/%s", state.handled, len(state.accounts))
        state.error = ""
        state.error_detail = ""
    except Exception as e:
        logger.exception("保存进度异常")
        state.error = ProcessError(str(e)).__class__.__name__
    if state.error:
        return _route_on_error(state, "save")
    if state.handled == len(state.accounts):
        state.plan_steps = []
        return Command(update=_persist(state), goto=END)
    state.token = ""
    state.current_step = 0
    state.execution_history = []
    state.plan_steps = []
    return Command(update=_persist(state), goto="register")


@set_state()
def format_doc(state: State):
    try:
        loaded = ApiDocHelper.load(config.api_doc_path)
        state.doc_path = loaded["doc_path"]
        state.api_meta = loaded["meta"]
        state.api_endpoints = loaded["endpoints"]
        state.api_schemas = loaded["schemas"]
        state.doc_handled = True
        state.error = ""
        logger.info(
            "format_doc 完成: %s 个接口, base_url=%s",
            len(state.api_endpoints),
            state.api_meta.get("base_url", ""),
        )
    except Exception as e:
        logger.exception("API 文档加载失败")
        state.error = FormatDocError(str(e)).__class__.__name__
    if state.error:
        return _route_on_error(state, "format_doc")
    return _persist(state)


@set_state()
def collect_focus(state: State):
    user_input = interrupt("本次冷启动，您关注哪些功能？（如：发帖、登录、评论）")
    state.user_focus = (user_input or "").strip()
    state.error = ""
    logger.info("用户关注点: %s", state.user_focus)
    return Command(update=_persist(state), goto="match_api")


@set_state()
def match_api(state: State):
    try:
        keyword_map = EndpointMatcher.build_index(
            state.api_endpoints,
            state.api_schemas,
            state.api_meta,
            doc_path=state.doc_path,
        )
        state.api_keyword_map = keyword_map
        state.api_exclude_keyword_map = {}
        state.api_indexed = True
        state.error = ""
        logger.info("match_api 完成: 共 %s 条 summary", len(state.api_keyword_map))
    except Exception as e:
        logger.exception("接口识别失败")
        state.error = MatchApiError(str(e)).__class__.__name__
    if state.error:
        return _route_on_error(state, "match_api")
    next_node = _account_next_node(state)
    logger.info(
        "match_api 路由: accounts=%s handled=%s -> %s",
        len(state.accounts), state.handled, next_node,
    )
    return Command(update=_persist(state), goto=next_node)


@set_state()
def fail(state: State):
    detail = state.error_detail or state.error
    logger.error("流程失败终止: error=%s detail=%s", state.error, detail)
    return Command(update=_persist(state), goto=END)


# ── 构建图 ──────────────────────────────────────────

builder = StateGraph(State)

builder.add_node("entry", entry)
builder.add_node("account_create", account_create)
builder.add_node("loaddata", loaddata)
builder.add_node("process", process)
builder.add_node("save", save)
builder.add_node("format_doc", format_doc)
builder.add_node("collect_focus", collect_focus)
builder.add_node("match_api", match_api)
builder.add_node("register", register)
builder.add_node("api_register", api_register)
builder.add_node("api_login", api_login)
builder.add_node("fail", fail)

builder.add_edge(START, "entry") # 框架入口
builder.add_edge("entry","account_create")
builder.add_edge("format_doc", "collect_focus")
builder.add_edge("collect_focus", "match_api")

graph = builder.compile(checkpointer=MemorySaver())

if __name__ == '__main__':
    state = State()
    format_doc(state)
    match_api(state)
    print(f"keyword_map: {len(state.api_keyword_map)} 条")