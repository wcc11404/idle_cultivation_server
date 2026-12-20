from pydantic import Field

from app.game.schemas.BaseSchema import BaseRequest, BaseResponse


class GachaPoolResponse(BaseResponse):
    pool: dict = Field(default_factory=dict)
    currency: dict = Field(default_factory=dict)
    pity: dict = Field(default_factory=dict)


class GachaDrawRequest(BaseRequest):
    pool_id: str
    draw_type: str


class GachaDrawResponse(BaseResponse):
    pool_id: str = ""
    draw_type: str = ""
    cost: dict = Field(default_factory=dict)
    results: list[dict] = Field(default_factory=list)
    currency: dict = Field(default_factory=dict)
    pity: dict = Field(default_factory=dict)
    inventory_delta: dict = Field(default_factory=dict)
