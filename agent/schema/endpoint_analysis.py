from typing import Literal

from pydantic import BaseModel, Field


class EndpointAnalysis(BaseModel):
    summary: str = Field(description="对接口功能的简洁中文描述")
    confidence: float = Field(ge=0.0, le=1.0, description="对推断结果的信心指数，0-1")
    relation: Literal[0, 1] = Field(description="与用户关注点的相关性，0 无关，1 相关")
