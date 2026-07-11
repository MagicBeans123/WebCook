import json
import logging
import re
from pathlib import Path
from typing import Any

from config.config import BASE_DIR
from util.unit_helper import UnitHelper

logger = logging.getLogger(__name__)

_JSON_SUFFIX = {".json"}
_MARKDOWN_SUFFIX = {".md", ".markdown", ".txt"}
_CONVERT_SUFFIX = {".pdf", ".doc", ".docx", ".html", ".htm"}

_USING_SUFFIX = re.compile(
    r"Using(?:GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)(?:_\d+)?$",
    re.IGNORECASE,
)


class ApiDocHelper:

    @staticmethod
    def resolve_path(path: str | Path) -> Path:
        p = Path(path)
        if not p.is_absolute():
            p = BASE_DIR / p
        return p.resolve()

    @staticmethod
    def _read_text(path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in _JSON_SUFFIX:
            return path.read_text(encoding="utf-8")
        if suffix in _CONVERT_SUFFIX:
            return UnitHelper.to_markdown(path)
        if suffix in _MARKDOWN_SUFFIX:
            return path.read_text(encoding="utf-8")
        raise ValueError(f"不支持的 API 文档类型: {suffix}")

    @staticmethod
    def _parse_catalog(raw: dict) -> dict:
        if "swagger" in raw or "openapi" in raw:
            return ApiDocHelper._parse_openapi(raw)
        raise ValueError("无法识别 API 文档格式，需要 Swagger 2.0 或 OpenAPI 3.x")

    @staticmethod
    def _extract_meta(raw: dict) -> dict[str, Any]:
        info = raw.get("info") or {}
        if "openapi" in raw:
            servers = raw.get("servers") or [{"url": "http://localhost:8080"}]
            base_url = str(servers[0].get("url", "http://localhost:8080")).rstrip("/")
        else:
            scheme = (raw.get("schemes") or ["http"])[0]
            host = raw.get("host", "localhost:8080")
            base_path = raw.get("basePath", "/")
            base_url = f"{scheme}://{host}{base_path}".rstrip("/")
        return {
            "title": info.get("title", ""),
            "description": info.get("description", ""),
            "base_url": base_url,
        }

    @staticmethod
    def _schemas_root(raw: dict) -> dict[str, Any]:
        if "definitions" in raw:
            return raw.get("definitions", {})
        return raw.get("components", {}).get("schemas", {})

    @staticmethod
    def _resolve_ref(ref: str, raw: dict) -> dict[str, Any]:
        if not ref.startswith("#/"):
            return {}
        node: Any = raw
        for part in ref.lstrip("#/").split("/"):
            if not isinstance(node, dict):
                return {}
            node = node.get(part, {})
        return node if isinstance(node, dict) else {}

    @staticmethod
    def _schema_name(schema: dict[str, Any]) -> str:
        if "$ref" in schema:
            ref = schema["$ref"]
            return ref.rsplit("/", 1)[-1]
        return schema.get("title") or schema.get("originalRef") or ""

    @staticmethod
    def _resolve_schema(
        schema: dict[str, Any],
        raw: dict,
        seen: frozenset[str] | None = None,
    ) -> dict[str, Any]:
        if not schema:
            return {}
        seen = seen or frozenset()

        if "$ref" in schema:
            ref = schema["$ref"]
            if ref in seen:
                return {"type": "object", "$ref": ref, "circular": True}
            target = ApiDocHelper._resolve_ref(ref, raw)
            merged = ApiDocHelper._resolve_schema(target, raw, seen | {ref})
            name = ApiDocHelper._schema_name(schema)
            if name and "title" not in merged:
                merged["title"] = name
            return merged

        resolved: dict[str, Any] = {}
        for key, value in schema.items():
            if key in ("$ref", "originalRef"):
                continue
            if key == "properties" and isinstance(value, dict):
                resolved["properties"] = {
                    prop: ApiDocHelper._resolve_schema(item, raw, seen)
                    if isinstance(item, dict) else item
                    for prop, item in value.items()
                }
            elif key == "items" and isinstance(value, dict):
                resolved["items"] = ApiDocHelper._resolve_schema(value, raw, seen)
            elif key == "allOf" and isinstance(value, list):
                merged_props: dict[str, Any] = {}
                required: list[str] = []
                for item in value:
                    part = ApiDocHelper._resolve_schema(item, raw, seen)
                    merged_props.update(part.get("properties", {}))
                    required.extend(part.get("required", []))
                resolved["type"] = "object"
                resolved["properties"] = merged_props
                if required:
                    resolved["required"] = list(dict.fromkeys(required))
            else:
                resolved[key] = value
        return resolved

    @staticmethod
    def _normalize_field_param(param: dict[str, Any]) -> dict[str, Any]:
        item: dict[str, Any] = {
            "name": param.get("name", ""),
            "required": bool(param.get("required", False)),
            "description": param.get("description", ""),
        }
        for key in ("type", "format", "default", "enum"):
            if key in param:
                item[key] = param[key]
        if "schema" in param and isinstance(param["schema"], dict):
            item["type"] = param["schema"].get("type", item.get("type", ""))
            item["format"] = param["schema"].get("format", item.get("format", ""))
        return item

    @staticmethod
    def _normalize_body(param: dict[str, Any]) -> dict[str, Any] | None:
        schema = param.get("schema") or param.get("content", {}).get("application/json", {}).get("schema")
        if not isinstance(schema, dict):
            return None
        schema_ref = ApiDocHelper._schema_name(schema) or param.get("name", "")
        if not schema_ref and "$ref" not in schema:
            return None
        body: dict[str, Any] = {
            "name": param.get("name", schema_ref),
            "required": bool(param.get("required", True)),
            "description": param.get("description", ""),
            "schema_ref": schema_ref,
        }
        if "$ref" in schema:
            body["$ref"] = schema["$ref"]
        return body

    @staticmethod
    def _split_parameters(parameters: list[dict[str, Any]]) -> dict[str, Any]:
        path_params: list[dict[str, Any]] = []
        query_params: list[dict[str, Any]] = []
        header_params: list[dict[str, Any]] = []
        body: dict[str, Any] | None = None

        for param in parameters:
            if not isinstance(param, dict):
                continue
            loc = param.get("in")
            if loc == "path":
                path_params.append(ApiDocHelper._normalize_field_param(param))
            elif loc == "query":
                query_params.append(ApiDocHelper._normalize_field_param(param))
            elif loc == "header":
                header_params.append(ApiDocHelper._normalize_field_param(param))
            elif loc == "body":
                body = ApiDocHelper._normalize_body(param)
            elif loc == "formData":
                query_params.append(ApiDocHelper._normalize_field_param(param))

        return {
            "path_params": path_params,
            "query_params": query_params,
            "header_params": header_params,
            "body": body,
        }

    @staticmethod
    def _request_body_oas3(detail: dict[str, Any]) -> dict[str, Any] | None:
        request_body = detail.get("requestBody")
        if not isinstance(request_body, dict):
            return None
        content = request_body.get("content", {})
        if not isinstance(content, dict):
            return None
        for media_type in ("application/json", "application/*+json"):
            if media_type not in content:
                continue
            schema = content[media_type].get("schema")
            if not isinstance(schema, dict):
                continue
            return ApiDocHelper._normalize_body({
                "name": ApiDocHelper._schema_name(schema) or "body",
                "required": request_body.get("required", True),
                "description": request_body.get("description", ""),
                "schema": schema,
            })
        return None

    @staticmethod
    def _normalize_operation_id(operation_id: str) -> str:
        """likeCommentUsingPUT → likeComment"""
        return _USING_SUFFIX.sub("", operation_id)

    @staticmethod
    def _normalize_summary(summary: str, description: str, method_name: str) -> str:
        """summary 与方法名相同视为自动生成，回退到 description；否则直接使用 summary。"""
        summary = (summary or "").strip()
        description = (description or "").strip()
        if summary == method_name:
            return description
        return summary

    @staticmethod
    def _flatten_operation(
        path: str,
        method: str,
        detail: dict[str, Any],
    ) -> dict[str, Any]:
        operation_id = detail.get("operationId") or f"{method}_{path}".replace("/", "_").strip("_")
        tags = detail.get("tags", []) or []
        params = ApiDocHelper._split_parameters(detail.get("parameters") or [])

        if detail.get("requestBody"):
            params["body"] = ApiDocHelper._request_body_oas3(detail)

        method_name = ApiDocHelper._normalize_operation_id(operation_id)

        return {
            "id": method_name,
            "method": method.upper(),
            "path": path,
            "summary": ApiDocHelper._normalize_summary(
                detail.get("summary", ""),
                detail.get("description", ""),
                method_name,
            ),
            "description": (detail.get("description") or "").strip(),
            "tags": tags,
            **params,
        }

    @staticmethod
    def _flatten_paths(raw: dict) -> list[dict[str, Any]]:
        endpoints: list[dict[str, Any]] = []
        http_methods = {"get", "post", "put", "delete", "patch", "head", "options"}

        for path, methods in raw.get("paths", {}).items():
            if not isinstance(methods, dict):
                continue
            for method, detail in methods.items():
                if method.lower() not in http_methods or not isinstance(detail, dict):
                    continue
                endpoints.append(
                    ApiDocHelper._flatten_operation(path, method, detail)
                )
        return endpoints

    @staticmethod
    def _collect_schemas(raw: dict) -> dict[str, Any]:
        root = ApiDocHelper._schemas_root(raw)
        return {
            name: schema
            for name, schema in root.items()
            if isinstance(schema, dict)
        }

    @staticmethod
    def _parse_openapi(raw: dict) -> dict:
        meta = ApiDocHelper._extract_meta(raw)
        return {
            "meta": meta,
            "endpoints": ApiDocHelper._flatten_paths(raw),
            "schemas": ApiDocHelper._collect_schemas(raw),
        }

    @staticmethod
    def load(path: str | Path) -> dict:
        doc_path = ApiDocHelper.resolve_path(path)
        if not doc_path.is_file():
            raise FileNotFoundError(f"API 文档不存在: {doc_path}")

        logger.info("正在加载 API 文档: %s", doc_path)
        text = ApiDocHelper._read_text(doc_path)
        raw = json.loads(text)
        parsed = ApiDocHelper._parse_catalog(raw)
        parsed["doc_path"] = str(doc_path)
        logger.info(
            "API 文档加载完成: endpoints=%s schemas=%s base_url=%s",
            len(parsed["endpoints"]),
            len(parsed["schemas"]),
            parsed["meta"]["base_url"],
        )
        return parsed
