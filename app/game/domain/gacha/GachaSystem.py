"""天机阁抽奖结算。"""

from __future__ import annotations

import copy
import random
from typing import Any

from app.game.domain.inventory.InventorySystem import InventorySystem
from app.game.domain.inventory.ItemData import ItemData
from .GachaData import GachaData


class GachaSystem:
    DEFAULT_POOL_ID = "cloud_fate"
    CURRENCY_ITEM_ID = "immortal_crystal"
    MAX_PROCESSED_OPERATIONS = 30

    def __init__(self):
        self.first_draw_special_claimed: bool = False
        self.pools: dict[str, Any] = {}
        self._ensure_pool_state(self.DEFAULT_POOL_ID)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "GachaSystem":
        system = cls()
        source = data if isinstance(data, dict) else {}
        system.first_draw_special_claimed = bool(source.get("first_draw_special_claimed", False))
        pools = source.get("pools", {})
        system.pools = copy.deepcopy(pools) if isinstance(pools, dict) else {}
        system._ensure_pool_state(cls.DEFAULT_POOL_ID)
        return system

    def to_dict(self) -> dict[str, Any]:
        self._trim_processed_operations()
        return {
            "first_draw_special_claimed": self.first_draw_special_claimed,
            "pools": copy.deepcopy(self.pools),
        }

    def get_pool_payload(self, pool_id: str, inventory_system: InventorySystem) -> dict[str, Any]:
        pool = GachaData.get_pool(pool_id)
        if not pool:
            return self._build_result(False, "POOL_NOT_FOUND", {"pool_id": pool_id})
        self._ensure_pool_state(pool_id)
        state = self.pools[pool_id]
        pity_config = pool.get("pity", {})
        threshold = int(pity_config.get("threshold", 60))
        pity_count = int(state.get("pity_count", 0))
        return self._build_result(True, "GACHA_POOL_SUCCEEDED", {
            "pool": self._build_public_pool(pool),
            "currency": {self.CURRENCY_ITEM_ID: inventory_system.get_item_count(self.CURRENCY_ITEM_ID)},
            "pity": {
                "threshold": threshold,
                "current": pity_count,
                "remaining": max(0, threshold - pity_count),
                "target_rarity": str(pity_config.get("target_rarity", "tian")),
            },
        })

    def draw(self, pool_id: str, draw_type: str, operation_id: str, inventory_system: InventorySystem) -> dict[str, Any]:
        pool = GachaData.get_pool(pool_id)
        if not pool:
            return self._build_result(False, "POOL_NOT_FOUND", {"pool_id": pool_id})
        if not bool(pool.get("is_open", False)):
            return self._build_result(False, "POOL_CLOSED", {"pool_id": pool_id})
        if draw_type not in ["single", "multi"]:
            return self._build_result(False, "INVALID_DRAW_TYPE", {"draw_type": draw_type})

        self._ensure_pool_state(pool_id)
        state = self.pools[pool_id]
        processed = state.get("processed_operations", {})
        if operation_id and operation_id in processed:
            snapshot = copy.deepcopy(processed[operation_id])
            snapshot["reason_data"]["duplicated"] = True
            return snapshot

        cost = self._get_cost(pool, draw_type)
        for item_id, count in cost.items():
            if not inventory_system.has_item(item_id, count):
                return self._build_result(False, "NOT_ENOUGH_IMMORTAL_CRYSTAL", {
                    "required": cost,
                    "current": {item_id: inventory_system.get_item_count(item_id)}
                })

        draw_count = int(pool.get("draw_counts", {}).get(draw_type, 1))
        results = self._settle_results(pool, state, draw_count)
        inventory_before = self._count_result_items(inventory_system, results)

        for item_id, count in cost.items():
            inventory_system.remove_item(item_id, count)
        for result in results:
            inventory_system.add_item(str(result.get("item_id", "")), int(result.get("count", 1)))

        inventory_delta = self._build_inventory_delta(inventory_before, results)
        state["total_draw_count"] = int(state.get("total_draw_count", 0)) + draw_count

        pity_payload = self._build_pity_payload(pool, state)
        response = self._build_result(True, "GACHA_DRAW_SUCCEEDED", {
            "pool_id": pool_id,
            "draw_type": draw_type,
            "cost": cost,
            "results": results,
            "currency": {self.CURRENCY_ITEM_ID: inventory_system.get_item_count(self.CURRENCY_ITEM_ID)},
            "pity": pity_payload,
            "inventory_delta": inventory_delta,
        })
        if operation_id:
            state.setdefault("processed_operations", {})[operation_id] = copy.deepcopy(response)
            self._trim_processed_operations()
        return response

    def _settle_results(self, pool: dict[str, Any], state: dict[str, Any], draw_count: int) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        normal_draws = draw_count
        if not self.first_draw_special_claimed:
            special_reward = self._pick_weighted(pool.get("first_draw_special_pool", []))
            results.append(self._build_result_item(special_reward, is_pity=False))
            self.first_draw_special_claimed = True
            normal_draws -= 1

        for _index in range(max(0, normal_draws)):
            result = self._draw_normal(pool, state)
            results.append(result)
        return results

    def _draw_normal(self, pool: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        pity_config = pool.get("pity", {})
        threshold = int(pity_config.get("threshold", 60))
        target_rarity = str(pity_config.get("target_rarity", "tian"))
        next_pity = int(state.get("pity_count", 0)) + 1
        is_pity = next_pity >= threshold
        rarity = target_rarity if is_pity else self._pick_rarity(pool.get("rarity_rates", {}))
        rewards = [reward for reward in pool.get("rewards", []) if str(reward.get("rarity", "")) == rarity]
        if not rewards:
            rewards = [reward for reward in pool.get("rewards", []) if str(reward.get("rarity", "")) == target_rarity]
            rarity = target_rarity
            is_pity = True
        reward = self._pick_weighted(rewards)
        result = self._build_result_item(reward, is_pity=is_pity)
        if str(result.get("rarity", "")) == target_rarity:
            state["pity_count"] = 0
        else:
            state["pity_count"] = next_pity
        return result

    def _pick_rarity(self, rates: dict[str, Any]) -> str:
        total = sum(float(value) for value in rates.values())
        roll = random.uniform(0, total)
        cursor = 0.0
        for rarity, rate in rates.items():
            cursor += float(rate)
            if roll <= cursor:
                return str(rarity)
        return "fan"

    def _pick_weighted(self, rewards: list[dict[str, Any]]) -> dict[str, Any]:
        total = sum(float(reward.get("weight", 1)) for reward in rewards)
        roll = random.uniform(0, total)
        cursor = 0.0
        for reward in rewards:
            cursor += float(reward.get("weight", 1))
            if roll <= cursor:
                return reward
        return rewards[-1]

    def _build_result_item(self, reward: dict[str, Any], *, is_pity: bool) -> dict[str, Any]:
        item_id = str(reward.get("item_id", ""))
        return {
            "item_id": item_id,
            "name": ItemData.get_item_name(item_id),
            "count": int(reward.get("count", 1)),
            "rarity": str(reward.get("rarity", ItemData.get_item_rarity(item_id))),
            "is_pity": bool(is_pity),
        }

    def _build_public_pool(self, pool: dict[str, Any]) -> dict[str, Any]:
        rewards_preview = []
        for reward in pool.get("rewards", []):
            item_id = str(reward.get("item_id", ""))
            rewards_preview.append({
                "item_id": item_id,
                "name": ItemData.get_item_name(item_id),
                "count": int(reward.get("count", 1)),
                "rarity": str(reward.get("rarity", ItemData.get_item_rarity(item_id))),
            })
        return {
            "pool_id": str(pool.get("pool_id", "")),
            "name": str(pool.get("name", "")),
            "description": str(pool.get("description", "")),
            "is_open": bool(pool.get("is_open", False)),
            "cost": copy.deepcopy(pool.get("cost", {})),
            "draw_counts": copy.deepcopy(pool.get("draw_counts", {})),
            "rarity_rates": copy.deepcopy(pool.get("rarity_rates", {})),
            "rewards_preview": rewards_preview,
        }

    def _build_pity_payload(self, pool: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        pity_config = pool.get("pity", {})
        threshold = int(pity_config.get("threshold", 60))
        current = int(state.get("pity_count", 0))
        return {
            "threshold": threshold,
            "current": current,
            "remaining": max(0, threshold - current),
            "target_rarity": str(pity_config.get("target_rarity", "tian")),
        }

    def _get_cost(self, pool: dict[str, Any], draw_type: str) -> dict[str, int]:
        raw_cost = pool.get("cost", {}).get(draw_type, {})
        return {str(item_id): int(count) for item_id, count in raw_cost.items()}

    def _ensure_pool_state(self, pool_id: str) -> None:
        self.pools.setdefault(pool_id, {})
        state = self.pools[pool_id]
        state.setdefault("pity_count", 0)
        state.setdefault("total_draw_count", 0)
        state.setdefault("processed_operations", {})

    def _trim_processed_operations(self) -> None:
        for state in self.pools.values():
            processed = state.get("processed_operations", {})
            if not isinstance(processed, dict) or len(processed) <= self.MAX_PROCESSED_OPERATIONS:
                continue
            keys = list(processed.keys())
            for key in keys[:-self.MAX_PROCESSED_OPERATIONS]:
                processed.pop(key, None)

    def _count_result_items(self, inventory_system: InventorySystem, results: list[dict[str, Any]]) -> dict[str, int]:
        item_ids = {str(result.get("item_id", "")) for result in results}
        return {item_id: inventory_system.get_item_count(item_id) for item_id in item_ids}

    def _build_inventory_delta(self, before: dict[str, int], results: list[dict[str, Any]]) -> dict[str, int]:
        delta: dict[str, int] = {}
        for result in results:
            item_id = str(result.get("item_id", ""))
            delta[item_id] = delta.get(item_id, 0) + int(result.get("count", 1))
        return delta

    @staticmethod
    def _build_result(success: bool, reason_code: str, reason_data: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "success": success,
            "reason_code": reason_code,
            "reason_data": reason_data or {},
        }
