from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_regular_equipment_rarity_values_are_scaled_from_common_base():
    sql = (ROOT / "database" / "migrations" / "013_equipment_rarity_upgrades.sql").read_text(encoding="utf-8")
    assert "WHERE rarity = 'common'" in sql
    assert "is_available = TRUE" in sql
    assert "('rare'::text, 1.5::numeric), ('epic'::text, 2.0::numeric)" in sql
    assert "round(stat.value::numeric * t.multiplier)::integer" in sql
    assert "catalog_key" in sql


def test_campaign_equipment_keeps_its_authored_rarity_values_and_effects():
    sql = (ROOT / "database" / "migrations" / "013_equipment_rarity_upgrades.sql").read_text(encoding="utf-8")
    assert "Campaign equipment keeps its hand-balanced rarity values and fixed effects" in sql
    assert "is_available = TRUE" in sql
    assert "effect" in sql


def test_inventory_displays_equipment_and_has_an_upgrade_detail_action():
    source = (ROOT / "bot" / "handlers.py").read_text(encoding="utf-8")
    assert 'F.text=="Инвентарь"' in source
    assert 'callback_data=f"bagitem:{item[\'player_equipment_id\']}"' in source
    assert 'callback_data=f"upgrade:{item_id}"' in source
    assert 'callback_data="bagback"' in source


def test_upgrade_refreshes_the_item_card_after_spending_coins():
    source = (ROOT / "bot" / "handlers.py").read_text(encoding="utf-8")
    start = source.index("async def upgrade_callback(")
    end = source.index("@router.message(F.text==\"Награды\")", start)
    handler = source[start:end]
    assert "await upgrade_equipment" in handler
    assert "_equipment_inventory_item_view" in handler
    assert "edit_text(text,reply_markup=keyboard)" in handler


def test_upgrade_costs_remain_250_then_400_and_item_identity_is_preserved():
    source = (ROOT / "database" / "queries.py").read_text(encoding="utf-8")
    start = source.index("async def upgrade_equipment(")
    end = source.index("async def _grant_random_equipment", start)
    function = source[start:end]
    assert '"common":("rare",250)' in function
    assert '"rare":("epic",400)' in function
    assert "WHERE catalog_key=$1 AND rarity=$2" in function
    assert "UPDATE player_equipment SET equipment_id=$2 WHERE player_equipment_id=$1" in function
