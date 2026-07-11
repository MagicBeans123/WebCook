"""驱动 LangGraph 执行，处理 interrupt 人机交互。"""

import logging

from langgraph.types import Command

from agent.graph import State, graph

logger = logging.getLogger(__name__)

DEFAULT_THREAD_ID = "autopostblog-main"


def _interrupt_prompts(snapshot) -> list[str]:
    prompts: list[str] = []
    for task in snapshot.tasks or []:
        for intr in task.interrupts or []:
            if intr.value is not None:
                prompts.append(str(intr.value))
    return prompts


def run(thread_id: str = DEFAULT_THREAD_ID) -> int:
    run_config = {"configurable": {"thread_id": thread_id}}

    logger.info("启动冷启动流程 (thread_id=%s)", thread_id)
    graph.invoke(State(), run_config)

    while True:
        snapshot = graph.get_state(run_config)
        if not snapshot.next:
            values = snapshot.values or {}
            error = values.get("error", "")
            detail = values.get("error_detail", "")
            if error:
                if detail:
                    logger.error("流程失败终止: error=%s detail=%s", error, detail)
                else:
                    logger.error("流程失败终止: error=%s", error)
                return 1
            logger.info("流程完成")
            return 0

        prompts = _interrupt_prompts(snapshot)
        if not prompts:
            logger.warning("存在待执行节点但无 interrupt，尝试继续")
            graph.invoke(None, run_config)
            continue

        for prompt in prompts:
            print(f"\n{prompt}")
            user_input = input("> ").strip()
            logger.info("用户输入: %s", user_input)
            graph.invoke(Command(resume=user_input), run_config)
