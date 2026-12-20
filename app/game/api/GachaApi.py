"""天机阁抽奖 API。"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import time

from fastapi import APIRouter, Depends

from app.core.logging.Logger import logger
from app.game.application.Dependencies import GameContext, build_token_log_context, get_game_context, get_token_info, get_write_game_context
from app.game.schemas.GachaSchema import GachaDrawRequest, GachaDrawResponse, GachaPoolResponse

router = APIRouter()


@router.get("/gacha/pool", response_model=GachaPoolResponse)
async def gacha_pool(
    pool_id: str = "cloud_fate",
    ctx: GameContext = Depends(get_game_context),
    token_info: dict = Depends(get_token_info),
):
    start_time = time.time()
    logger.info(
        f"[IN] GET /game/gacha/pool - pool_id: {pool_id} - "
        f"{build_token_log_context(token_info)}"
    )
    result = ctx.gacha_system.get_pool_payload(pool_id, ctx.inventory_system)
    reason_data = result.get("reason_data", {})
    response = GachaPoolResponse(
        success=bool(result.get("success", False)),
        operation_id="",
        timestamp=time.time(),
        reason_code=str(result.get("reason_code", "")),
        reason_data=reason_data,
        pool=reason_data.get("pool", {}),
        currency=reason_data.get("currency", {}),
        pity=reason_data.get("pity", {}),
    )
    logger.info(f"[OUT] GET /game/gacha/pool - {json.dumps(response.dict(), ensure_ascii=False)} - 耗时：{time.time() - start_time:.4f}s")
    return response


@router.post("/gacha/draw", response_model=GachaDrawResponse)
async def gacha_draw(
    request: GachaDrawRequest,
    ctx: GameContext = Depends(get_write_game_context),
    token_info: dict = Depends(get_token_info),
):
    start_time = time.time()
    logger.info(
        f"[IN] POST /game/gacha/draw - {json.dumps(request.dict(), ensure_ascii=False)} - "
        f"{build_token_log_context(token_info, request.operation_id)}"
    )
    result = ctx.gacha_system.draw(
        request.pool_id,
        request.draw_type,
        request.operation_id,
        ctx.inventory_system,
    )
    if result.get("success", False):
        ctx.db_data["gacha_system"] = ctx.gacha_system.to_dict()
        ctx.db_data["inventory"] = ctx.inventory_system.to_dict()
        ctx.player_data.data = ctx.db_data
        ctx.player_data.last_online_at = datetime.now(timezone.utc)
        await ctx.player_data.save()

    reason_data = result.get("reason_data", {})
    response = GachaDrawResponse(
        success=bool(result.get("success", False)),
        operation_id=request.operation_id,
        timestamp=request.timestamp,
        reason_code=str(result.get("reason_code", "")),
        reason_data=reason_data,
        pool_id=str(reason_data.get("pool_id", request.pool_id)),
        draw_type=str(reason_data.get("draw_type", request.draw_type)),
        cost=reason_data.get("cost", {}),
        results=reason_data.get("results", []),
        currency=reason_data.get("currency", {}),
        pity=reason_data.get("pity", {}),
        inventory_delta=reason_data.get("inventory_delta", {}),
    )
    logger.info(f"[OUT] POST /game/gacha/draw - {json.dumps(response.dict(), ensure_ascii=False)} - 耗时：{time.time() - start_time:.4f}s")
    return response
