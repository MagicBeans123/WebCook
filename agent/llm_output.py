"""各 LLM 阶段的控制台与日志输出。"""

import logging

logger = logging.getLogger(__name__)

_SEPARATOR = "─" * 56
_DEFAULT_LIMIT = 2000


def _truncate(text: str, limit: int = _DEFAULT_LIMIT) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n... (已截断，共 {len(text)} 字符)"


def emit_stage(stage: str, body: str, *, limit: int = _DEFAULT_LIMIT) -> None:
    """打印并记录一个 LLM 阶段的输出。"""
    display = _truncate(body, limit)
    block = f"\n{_SEPARATOR}\n▶ {stage}\n{_SEPARATOR}\n{display}\n"
    print(block, flush=True)
    logger.info("[%s]\n%s", stage, display)


def emit_list_stage(stage: str, items: list[str], *, numbered: bool = True) -> None:
    if numbered:
        body = "\n".join(f"{i + 1}. {item}" for i, item in enumerate(items))
    else:
        body = "\n".join(items)
    emit_stage(stage, body or "（空）")
