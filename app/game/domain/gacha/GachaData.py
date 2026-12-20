"""天机阁奖池配置读取与校验。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.game.domain.inventory.ItemData import ItemData
from app.game.domain.spell.SpellData import SpellData


class GachaData:
    VALID_RARITIES = {"fan", "huang", "xuan", "di", "tian"}

    _POOLS_CONFIG: dict[str, Any] = {}
    _LOADED: bool = False

    @classmethod
    def _load_config(cls) -> None:
        if cls._LOADED:
            return

        config_path = Path(__file__).resolve().parents[2] / "content" / "gacha" / "pools.json"
        with open(config_path, "r", encoding="utf-8") as file:
            config = json.load(file)
        pools = config.get("pools", {})
        if not isinstance(pools, dict):
            raise ValueError("gacha pools must be a dictionary")
        cls._validate_pools(pools)
        cls._POOLS_CONFIG = pools
        cls._LOADED = True

    @classmethod
    def get_pool(cls, pool_id: str) -> dict[str, Any]:
        cls._load_config()
        pool = cls._POOLS_CONFIG.get(pool_id, {})
        return json.loads(json.dumps(pool, ensure_ascii=False)) if pool else {}

    @classmethod
    def get_all_pools(cls) -> dict[str, Any]:
        cls._load_config()
        return json.loads(json.dumps(cls._POOLS_CONFIG, ensure_ascii=False))

    @classmethod
    def reload_for_test(cls) -> None:
        cls._POOLS_CONFIG = {}
        cls._LOADED = False
        cls._load_config()

    @classmethod
    def _validate_pools(cls, pools: dict[str, Any]) -> None:
        for pool_id, pool in pools.items():
            if not isinstance(pool, dict):
                raise ValueError(f"gacha pool {pool_id} must be a dictionary")
            if pool.get("pool_id") != pool_id:
                raise ValueError(f"gacha pool_id mismatch: {pool_id}")
            cls._validate_no_quality(pool, f"pool {pool_id}")
            cls._validate_rarity_rates(pool_id, pool.get("rarity_rates", {}))
            cls._validate_rewards(pool_id, "rewards", pool.get("rewards", []), require_active_tian=False)
            cls._validate_rewards(pool_id, "first_draw_special_pool", pool.get("first_draw_special_pool", []), require_active_tian=True)

    @classmethod
    def _validate_no_quality(cls, value: Any, path: str) -> None:
        if isinstance(value, dict):
            if "quality" in value:
                raise ValueError(f"quality is not allowed in gacha config: {path}")
            for key, child in value.items():
                cls._validate_no_quality(child, f"{path}.{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                cls._validate_no_quality(child, f"{path}[{index}]")

    @classmethod
    def _validate_rarity_rates(cls, pool_id: str, rates: Any) -> None:
        if not isinstance(rates, dict):
            raise ValueError(f"gacha pool {pool_id} rarity_rates must be a dictionary")
        for rarity, rate in rates.items():
            if rarity not in cls.VALID_RARITIES:
                raise ValueError(f"invalid rarity in gacha pool {pool_id}: {rarity}")
            if float(rate) < 0:
                raise ValueError(f"negative rarity rate in gacha pool {pool_id}: {rarity}")
        if sum(float(rate) for rate in rates.values()) <= 0:
            raise ValueError(f"gacha pool {pool_id} rarity_rates must have positive total")

    @classmethod
    def _validate_rewards(cls, pool_id: str, key: str, rewards: Any, *, require_active_tian: bool) -> None:
        if not isinstance(rewards, list) or not rewards:
            raise ValueError(f"gacha pool {pool_id} {key} must be a non-empty list")
        for reward in rewards:
            if not isinstance(reward, dict):
                raise ValueError(f"gacha pool {pool_id} {key} reward must be a dictionary")
            item_id = str(reward.get("item_id", ""))
            if not ItemData.item_exists(item_id):
                raise ValueError(f"gacha pool {pool_id} {key} has unknown item: {item_id}")
            rarity = str(reward.get("rarity", ""))
            if rarity not in cls.VALID_RARITIES:
                raise ValueError(f"gacha pool {pool_id} {key} has invalid rarity: {rarity}")
            actual_rarity = ItemData.get_item_rarity(item_id)
            if rarity != actual_rarity:
                raise ValueError(f"gacha pool {pool_id} {key} rarity mismatch for {item_id}: {rarity} != {actual_rarity}")
            if int(reward.get("count", 0)) <= 0:
                raise ValueError(f"gacha pool {pool_id} {key} count must be positive for {item_id}")
            if float(reward.get("weight", 0)) <= 0:
                raise ValueError(f"gacha pool {pool_id} {key} weight must be positive for {item_id}")
            if require_active_tian and not cls._is_active_tian_spell_item(item_id):
                raise ValueError(f"gacha pool {pool_id} {key} requires active tian spell item: {item_id}")

    @classmethod
    def _is_active_tian_spell_item(cls, item_id: str) -> bool:
        item_info = ItemData.get_item_info(item_id)
        effect = item_info.get("effect", {}) if isinstance(item_info, dict) else {}
        spell_id = str(effect.get("spell_id", ""))
        spell_info = SpellData.get_spell_info(spell_id)
        return bool(spell_info) and str(spell_info.get("type", "")) == "active" and str(spell_info.get("rarity", "")) == "tian"
