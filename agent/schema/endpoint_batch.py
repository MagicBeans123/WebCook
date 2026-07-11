from pydantic import BaseModel, Field


class EndpointBatchItem(BaseModel):
    id: str = Field(description="接口 id，与输入一致")
    summary: str = Field(description="简洁中文用例名")


class EndpointBatchResult(BaseModel):
    endpoints: list[EndpointBatchItem] = Field(default_factory=list)
