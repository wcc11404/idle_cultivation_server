import pytest

from app.game.domain.gacha import GachaData, GachaSystem
from app.game.domain.inventory.InventorySystem import InventorySystem


def _grant_crystals(client, count: int):
    result = client.set_inventory_items({"immortal_crystal": count})
    assert result.get("success"), result


def test_gacha_pool_payload(reset_client_state):
    _grant_crystals(reset_client_state, 33)

    result = reset_client_state.gacha_pool()

    assert result.get("success") is True, result
    assert result.get("reason_code") == "GACHA_POOL_SUCCEEDED"
    assert result.get("currency", {}).get("immortal_crystal") == 33
    pool = result.get("pool", {})
    assert pool.get("pool_id") == "cloud_fate"
    assert pool.get("name") == "云稷机缘"
    assert pool.get("cost", {}).get("single", {}).get("immortal_crystal") == 3
    assert pool.get("draw_counts", {}).get("multi") == 12
    assert pool.get("rarity_rates", {}).get("tian") == 2
    assert result.get("pity", {}).get("threshold") == 60
    assert any(item.get("item_id") == "blank_jade_slip" for item in pool.get("rewards_preview", []))


def test_gacha_single_draw_costs_and_grants(reset_client_state):
    _grant_crystals(reset_client_state, 10)

    result = reset_client_state.gacha_draw("single")

    assert result.get("success") is True, result
    assert result.get("reason_code") == "GACHA_DRAW_SUCCEEDED"
    assert result.get("cost", {}).get("immortal_crystal") == 3
    assert result.get("currency", {}).get("immortal_crystal") == 7
    assert len(result.get("results", [])) == 1
    assert sum(result.get("inventory_delta", {}).values()) == 1
    assert result.get("pity", {}).get("current") == 0, "首抽特殊池不计入普通保底"


def test_gacha_multi_draw_costs_and_grants_12(reset_client_state):
    _grant_crystals(reset_client_state, 30)

    result = reset_client_state.gacha_draw("multi")

    assert result.get("success") is True, result
    assert result.get("currency", {}).get("immortal_crystal") == 0
    assert len(result.get("results", [])) == 12
    assert sum(result.get("inventory_delta", {}).values()) == 12
    assert result.get("pity", {}).get("current") <= 11


def test_gacha_not_enough_crystal_does_not_grant(reset_client_state):
    _grant_crystals(reset_client_state, 2)

    result = reset_client_state.gacha_draw("single")
    inventory = reset_client_state.inventory_list().get("inventory", {})

    assert result.get("success") is False
    assert result.get("reason_code") == "NOT_ENOUGH_IMMORTAL_CRYSTAL"
    assert result.get("currency", {}) == {}
    slots = inventory.get("slots", {})
    granted_count = 0
    for slot in slots.values():
        if slot.get("id") != "immortal_crystal":
            granted_count += int(slot.get("count", 0))
    assert granted_count == 0


def test_gacha_pity_forces_tian_after_60_normal_draws():
    inventory = InventorySystem()
    inventory.add_item("immortal_crystal", 3)
    system = GachaSystem()
    system.first_draw_special_claimed = True
    system.pools["cloud_fate"]["pity_count"] = 59

    last_result = system.draw("cloud_fate", "single", "pytest-pity-direct", inventory)

    reason_data = last_result.get("reason_data", {})
    assert reason_data.get("results", [])[0].get("rarity") == "tian"
    assert reason_data.get("results", [])[0].get("is_pity") is True
    assert reason_data.get("pity", {}).get("current") == 0


def test_gacha_first_special_pool_triggers_once(reset_client_state):
    _grant_crystals(reset_client_state, 6)

    first = reset_client_state.gacha_draw("single")
    second = reset_client_state.gacha_draw("single")

    assert first.get("success") is True
    assert first.get("results", [])[0].get("item_id") in {
        "spell_hongmeng_sword_art",
        "spell_life_death_law",
        "spell_heaven_river_reverse",
    }
    assert first.get("pity", {}).get("current") == 0
    assert second.get("success") is True
    assert second.get("pity", {}).get("current") == 1


def test_gacha_operation_id_is_idempotent(reset_client_state):
    _grant_crystals(reset_client_state, 10)
    operation_id = "pytest-gacha-idempotent"

    first = reset_client_state.gacha_draw("single", operation_id=operation_id)
    second = reset_client_state.gacha_draw("single", operation_id=operation_id)

    assert first.get("success") is True
    assert second.get("success") is True
    assert first.get("results") == second.get("results")
    assert second.get("reason_data", {}).get("duplicated") is True
    assert second.get("currency", {}).get("immortal_crystal") == 7


def test_gacha_config_validation_rejects_quality():
    bad_pool = {
        "bad": {
            "pool_id": "bad",
            "rarity_rates": {"fan": 100},
            "rewards": [{"item_id": "spirit_pill", "count": 1, "rarity": "fan", "weight": 1, "quality": 0}],
            "first_draw_special_pool": [{"item_id": "spell_hongmeng_sword_art", "count": 1, "rarity": "tian", "weight": 1}],
        }
    }
    with pytest.raises(ValueError):
        GachaData._validate_pools(bad_pool)


def test_gacha_config_validation_rejects_unknown_item():
    bad_pool = {
        "bad": {
            "pool_id": "bad",
            "rarity_rates": {"fan": 100},
            "rewards": [{"item_id": "not_exists", "count": 1, "rarity": "fan", "weight": 1}],
            "first_draw_special_pool": [{"item_id": "spell_hongmeng_sword_art", "count": 1, "rarity": "tian", "weight": 1}],
        }
    }
    with pytest.raises(ValueError):
        GachaData._validate_pools(bad_pool)
