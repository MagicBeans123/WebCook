from pathlib import Path

from config.config import BASE_DIR

_IGNORED_DIR_NAMES = {".git", ".venv", "__pycache__", "node_modules", ".idea"}


def workspace_root() -> Path:
    return BASE_DIR.resolve()


def resolve_path(path: str) -> Path:
    """解析路径并限制在工作区内。"""
    p = Path(path)
    if not p.is_absolute():
        p = workspace_root() / p
    resolved = p.resolve()
    root = workspace_root()
    if resolved != root and root not in resolved.parents:
        raise ValueError(f"路径超出工作区范围: {path}")
    return resolved


def should_skip_dir(path: Path) -> bool:
    return path.name in _IGNORED_DIR_NAMES
