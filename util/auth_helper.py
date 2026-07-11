import logging
import re
from typing import Any

from util.api_caller import ApiCallError, ApiCaller

logger = logging.getLogger(__name__)

_ALREADY_REGISTERED = re.compile(r"已注册|已存在|already|exist", re.IGNORECASE)
_TOKEN_KEYS = ("token", "accessToken", "access_token", "authorization")


class AuthHelper:
    @staticmethod
    def make_caller(
        meta: dict[str, Any],
        endpoints: list[dict[str, Any]],
        schemas: dict[str, Any],
        keyword_map: dict[str, str],
    ) -> ApiCaller:
        return ApiCaller.from_catalog(meta, endpoints, schemas, keyword_map)

    @staticmethod
    def resolve_endpoint_id(caller: ApiCaller, summary: str, fallback_id: str) -> str:
        endpoint_id = caller.keyword_map.get(summary)
        if endpoint_id:
            return endpoint_id
        if fallback_id in caller.endpoints:
            return fallback_id
        raise ApiCallError(f"未找到认证接口: summary={summary}, fallback={fallback_id}")

    @staticmethod
    def ensure_business_ok(payload: Any) -> Any:
        """解包 Result 包装（code/msg/data），不判断业务 code。"""
        if not isinstance(payload, dict):
            return payload
        if "data" in payload and ("code" in payload or "msg" in payload):
            return payload.get("data")
        return payload

    @staticmethod
    def fetch_verify_code(caller: ApiCaller, phone: str, default_code: str) -> str:
        if "code" not in caller.endpoints:
            logger.warning("文档中无验证码接口，使用默认验证码")
            return default_code
        try:
            result = caller.call("code", {"phone": phone})
            inner = AuthHelper.ensure_business_ok(result.get("data"))
            if isinstance(inner, str) and inner:
                return inner
            if isinstance(inner, dict):
                for key in ("code", "verifyCode", "smsCode"):
                    value = inner.get(key)
                    if value:
                        return str(value)
        except ApiCallError as exc:
            logger.warning("获取验证码失败，使用默认验证码: %s", exc.message)
        return default_code

    @staticmethod
    def is_already_registered(exc: ApiCallError) -> bool:
        text = exc.message
        body = exc.body
        if isinstance(body, dict):
            text = f"{text} {body.get('msg', '')}"
        return bool(_ALREADY_REGISTERED.search(text))

    @staticmethod
    def extract_token(result: dict[str, Any]) -> str:
        inner = AuthHelper.ensure_business_ok(result.get("data"))
        if isinstance(inner, str) and inner:
            return inner
        if isinstance(inner, dict):
            for key in _TOKEN_KEYS:
                value = inner.get(key)
                if value:
                    return str(value)
        raise ApiCallError("响应中未找到 token", body=result.get("data"))
