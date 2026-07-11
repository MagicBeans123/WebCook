from pathlib import Path
import logging
import tempfile

from markitdown import MarkItDown

logger = logging.getLogger(__name__)

_SUPPORTED = {
    ".pdf": "PDF",
    ".docx": "Word",
    ".doc": "Word",
    ".html": "HTML",
    ".htm": "HTML",
}


class UnitHelper:
    _converter: MarkItDown | None = None

    @classmethod
    def _get_converter(cls) -> MarkItDown:
        if cls._converter is None:
            cls._converter = MarkItDown()
        return cls._converter

    @staticmethod
    def to_markdown(source: str | Path) -> str:
        """将 PDF / Word / HTML 文件或 URL 转为 Markdown 文本。"""
        source_str = str(source)
        path = Path(source) if not source_str.startswith(("http://", "https://")) else None

        if path is not None:
            if not path.exists():
                raise FileNotFoundError(f"文件不存在: {path}")
            suffix = path.suffix.lower()
            if suffix not in _SUPPORTED:
                raise ValueError(
                    f"不支持的文件类型: {suffix}，支持 {list(_SUPPORTED.keys())}"
                )
            logger.info("正在转换 %s → Markdown: %s", _SUPPORTED[suffix], path)

        result = UnitHelper._get_converter().convert(source_str)
        text = (result.text_content or "").strip()
        if not text:
            logger.warning("转换结果为空: %s", source)
        return text

    @staticmethod
    def to_markdown_from_bytes(data: bytes, *, suffix: str) -> str:
        """从内存字节转换（例如用户上传）。"""
        suffix = suffix if suffix.startswith(".") else f".{suffix.lower()}"
        if suffix not in _SUPPORTED:
            raise ValueError(f"不支持的文件类型: {suffix}")

        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
            f.write(data)
            tmp_path = f.name

        try:
            return UnitHelper.to_markdown(tmp_path)
        finally:
            Path(tmp_path).unlink(missing_ok=True)
