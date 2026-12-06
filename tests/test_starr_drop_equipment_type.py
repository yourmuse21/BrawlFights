from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_random_equipment_insert_supplies_required_equipment_type():
    source = (ROOT / "database" / "queries.py").read_text(encoding="utf-8")
    start = source.index("async def _grant_random_equipment")
    end = source.index("async def grant_random_equipment", start)
    function = source[start:end]
    assert "equipment_type,effect_override" in function
    assert 'row["equipment_type"]' in function


def test_campaign_equipment_insert_supplies_required_equipment_type():
    source = (ROOT / "database" / "queries.py").read_text(encoding="utf-8")
    start = source.index("async def complete_campaign_level(")
    end = source.index("async def get_campaign_progress", start)
    function = source[start:end]
    assert "SELECT equipment_id,equipment_type FROM equipment_templates" in function
    assert "INSERT INTO player_equipment(user_id,equipment_id,equipment_type)" in function
    assert 'equipment["equipment_type"]' in function
