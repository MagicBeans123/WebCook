import json
import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class ApiCallError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None, body: Any = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.body = body


class ApiCaller:
    def __init__(
        self,
        base_url: str,
        endpoints: dict[str, dict[str, Any]],
        schemas: dict[str, Any],
        keyword_map: dict[str, str] | None = None,
        timeout: float = 30.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.endpoints = endpoints
        self.schemas = schemas
        self.keyword_map = keyword_map or {}
        self.timeout = timeout

    @classmethod
    def from_catalog(
        cls,
        meta: dict[str, Any],
        endpoints: list[dict[str, Any]],
        schemas: dict[str, Any],
        keyword_map: dict[str, str] | None = None,
        timeout: float = 30.0,
    ) -> "ApiCaller":
        endpoint_map = {ep["id"]: ep for ep in endpoints if ep.get("id")}
        return cls(
            base_url=meta.get("base_url", ""),
            endpoints=endpoint_map,
            schemas=schemas,
            keyword_map=keyword_map,
            timeout=timeout,
        )

    def resolve_endpoint_id(self, summary: str) -> str:
        endpoint_id = self.keyword_map.get(summary)
        if not endpoint_id:
            raise ApiCallError(f"未找到 summary 对应的接口: {summary}")
        return endpoint_id

    def get_endpoint(self, endpoint_id: str) -> dict[str, Any]:
        endpoint = self.endpoints.get(endpoint_id)
        if not endpoint:
            raise ApiCallError(f"未知 endpoint_id: {endpoint_id}")
        return endpoint

    @staticmethod
    def _collect_params(params: list[dict[str, Any]], values: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for param in params:
            name = param.get("name", "")
            if not name:
                continue
            if name in values:
                out[name] = values[name]
            elif param.get("required"):
                raise ApiCallError(f"缺少必填参数: {name}")
        return out

    def _build_body(self, endpoint: dict[str, Any], values: dict[str, Any]) -> dict[str, Any] | None:
        body_spec = endpoint.get("body")
        if not isinstance(body_spec, dict):
            return None
        schema_ref = body_spec.get("schema_ref")
        if not schema_ref or schema_ref not in self.schemas:
            if body_spec.get("required"):
                raise ApiCallError(f"缺少 body schema: {schema_ref}")
            return None
        properties = self.schemas[schema_ref].get("properties", {})
        if not isinstance(properties, dict):
            return None
        body = {key: values[key] for key in properties if key in values}
        required = set(self.schemas[schema_ref].get("required") or [])
        missing = [name for name in required if name not in body]
        if missing:
            raise ApiCallError(f"缺少必填 body 字段: {', '.join(missing)}")
        return body or None

    def build_request(
        self,
        endpoint_id: str,
        values: dict[str, Any],
        token: str = "",
    ) -> tuple[str, str, dict[str, Any], dict[str, str], dict[str, Any] | None]:
        endpoint = self.get_endpoint(endpoint_id)
        path_params = self._collect_params(endpoint.get("path_params", []), values)
        query_params = self._collect_params(endpoint.get("query_params", []), values)
        header_params = self._collect_params(endpoint.get("header_params", []), values)

        url_path = endpoint.get("path", "")
        for name, value in path_params.items():
            url_path = url_path.replace(f"{{{name}}}", str(value))

        url = f"{self.base_url}{url_path}"
        headers = {str(k): str(v) for k, v in header_params.items()}
        if token and "Authorization" not in headers and "authorization" not in headers:
            headers["Authorization"] = token

        body = self._build_body(endpoint, values)
        return endpoint["method"].upper(), url, query_params, headers, body

    def call(
        self,
        endpoint_id: str,
        values: dict[str, Any] | None = None,
        token: str = "",
    ) -> dict[str, Any]:
        values = values or {}
        method, url, query, headers, body = self.build_request(endpoint_id, values, token)
        logger.info("API 调用: %s %s", method, url)

        response = httpx.request(
            method=method,
            url=url,
            params=query or None,
            headers=headers or None,
            json=body,
            timeout=self.timeout,
        )

        result: dict[str, Any] = {
            "ok": response.is_success,
            "status_code": response.status_code,
            "endpoint_id": endpoint_id,
            "method": method,
            "url": str(response.url),
        }
        content_type = response.headers.get("content-type", "")
        if "application/json" in content_type:
            try:
                result["data"] = response.json()
            except json.JSONDecodeError:
                result["data"] = response.text
        else:
            result["data"] = response.text

        if not response.is_success:
            raise ApiCallError(
                f"API 调用失败: {method} {url} -> {response.status_code}",
                status_code=response.status_code,
                body=result.get("data"),
            )
        return result

    def call_by_summary(
        self,
        summary: str,
        values: dict[str, Any] | None = None,
        token: str = "",
    ) -> dict[str, Any]:
        endpoint_id = self.resolve_endpoint_id(summary)
        return self.call(endpoint_id, values, token)
