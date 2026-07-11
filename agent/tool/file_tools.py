import logging
import re
from pathlib import Path

from langchain_core.tools import tool

from agent.tool._workspace import resolve_path, should_skip_dir, workspace_root

logger = logging.getLogger(__name__)

_DEFAULT_HEAD_LIMIT = 200
_MAX_READ_LINES = 500
_MAX_MATCHES = 2000


def _format_line(line_no: int, text: str) -> str:
    return f"{line_no}:{text.rstrip()}"


@tool
def glob_files(glob_pattern: str, target_directory: str = "") -> str:
    """按 glob 模式查找文件，按修改时间倒序返回路径列表。

    Args:
        glob_pattern: glob 模式，如 "**/*.py" 或 "*.md"
        target_directory: 搜索根目录，默认为项目根目录
    """
    root = resolve_path(target_directory) if target_directory else workspace_root()
    if not root.is_dir():
        return f"错误: 目录不存在 {root}"

    pattern = glob_pattern if glob_pattern.startswith("**/") else f"**/{glob_pattern}"
    matches = [
        p for p in root.glob(pattern)
        if p.is_file() and not any(should_skip_dir(part) for part in p.parents)
    ]
    matches.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    if not matches:
        return "未找到匹配文件"

    lines = [str(p.relative_to(workspace_root())) for p in matches[:_DEFAULT_HEAD_LIMIT]]
    if len(matches) > _DEFAULT_HEAD_LIMIT:
        lines.append(f"... 还有 {len(matches) - _DEFAULT_HEAD_LIMIT} 个文件未显示")
    return "\n".join(lines)


@tool
def list_dir(path: str = "", glob_pattern: str = "") -> str:
    """列出目录内容。

    Args:
        path: 目录路径，默认为项目根目录
        glob_pattern: 可选过滤模式，如 "*.py"
    """
    directory = resolve_path(path) if path else workspace_root()
    if not directory.is_dir():
        return f"错误: 目录不存在 {directory}"

    if glob_pattern:
        entries = sorted(directory.glob(glob_pattern))
    else:
        entries = sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))

    if not entries:
        return "目录为空"

    lines = []
    for entry in entries[:_DEFAULT_HEAD_LIMIT]:
        if entry.is_dir() and should_skip_dir(entry):
            continue
        kind = "dir" if entry.is_dir() else "file"
        rel = entry.relative_to(workspace_root()) if entry.is_relative_to(workspace_root()) else entry
        lines.append(f"[{kind}] {rel}")

    if len(lines) > _DEFAULT_HEAD_LIMIT:
        lines = lines[:_DEFAULT_HEAD_LIMIT]
        lines.append("... 结果已截断")
    return "\n".join(lines) if lines else "目录为空（或均为忽略项）"


@tool
def read_file(path: str, offset: int = 1, limit: int = 200) -> str:
    """读取文件内容（按行）。

    Args:
        path: 文件路径
        offset: 起始行号（从 1 开始）
        limit: 读取行数，最大 500
    """
    file_path = resolve_path(path)
    if not file_path.is_file():
        return f"错误: 文件不存在 {file_path}"

    limit = min(max(limit, 1), _MAX_READ_LINES)
    offset = max(offset, 1)

    try:
        text = file_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return f"错误: 无法以 UTF-8 读取二进制文件 {file_path}"

    lines = text.splitlines()
    start = offset - 1
    if start >= len(lines):
        return f"错误: offset {offset} 超出文件行数 {len(lines)}"

    selected = lines[start:start + limit]
    formatted = [_format_line(start + i + 1, line) for i, line in enumerate(selected)]
    header = f"文件: {file_path.relative_to(workspace_root())} (共 {len(lines)} 行)\n"
    if start + limit < len(lines):
        formatted.append(f"... 还有 {len(lines) - start - limit} 行未显示")
    return header + "\n".join(formatted)


@tool
def grep(
    pattern: str,
    path: str = "",
    glob: str = "",
    case_insensitive: bool = False,
    head_limit: int = 200,
) -> str:
    """在文件或目录中搜索正则表达式。

    Args:
        pattern: 正则表达式
        path: 文件或目录路径，默认为项目根目录
        glob: 目录搜索时的文件过滤，如 "*.py"
        case_insensitive: 是否忽略大小写
        head_limit: 最多返回的匹配行数
    """
    target = resolve_path(path) if path else workspace_root()
    flags = re.IGNORECASE if case_insensitive else 0
    try:
        regex = re.compile(pattern, flags)
    except re.error as e:
        return f"错误: 无效正则 {pattern!r}: {e}"

    head_limit = min(max(head_limit, 1), _MAX_MATCHES)
    files: list[Path] = []

    if target.is_file():
        files = [target]
    elif target.is_dir():
        iterator = target.rglob(glob or "*") if glob else target.rglob("*")
        for file_path in iterator:
            if not file_path.is_file():
                continue
            if any(should_skip_dir(part) for part in file_path.parents):
                continue
            if glob and not file_path.match(glob):
                continue
            files.append(file_path)
    else:
        return f"错误: 路径不存在 {target}"

    matches: list[str] = []
    for file_path in sorted(files):
        try:
            content = file_path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue

        rel = file_path.relative_to(workspace_root())
        for line_no, line in enumerate(content.splitlines(), start=1):
            if regex.search(line):
                matches.append(f"{rel}:{_format_line(line_no, line)}")
                if len(matches) >= head_limit:
                    break
        if len(matches) >= head_limit:
            break

    if not matches:
        return "未找到匹配"
    result = "\n".join(matches)
    if len(matches) >= head_limit:
        result += f"\n... 已达到 head_limit={head_limit}"
    return result


FILE_TOOLS = [glob_files, list_dir, read_file, grep]
