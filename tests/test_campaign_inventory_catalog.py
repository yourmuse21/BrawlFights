import re
from pathlib import Path

from game.campaign import CAMPAIGN_LEVELS


def test_every_campaign_item_reward_exists_in_inventory_migration():
    migration = Path(__file__).parents[1] / "database" / "migrations" / "009_campaign_inventory_rewards.sql"
    sql = migration.read_text(encoding="utf-8")
    catalog_names = set(re.findall(r"\('([^']+)'\s*,\s*'", sql))
    reward_names = {
        level["reward"]["item"]
        for level in CAMPAIGN_LEVELS.values()
        if level.get("reward") and level["reward"].get("item")
    }
    assert reward_names
    assert reward_names <= catalog_names


def test_campaign_item_reward_types_are_not_invented():
    migration = Path(__file__).parents[1] / "database" / "migrations" / "009_campaign_inventory_rewards.sql"
    sql = migration.read_text(encoding="utf-8")
    assert "('Камера'," in sql and "'weapon')" in sql
    assert "('Щит от бака'," in sql and "'defense')" in sql
    assert "характеристики пока не заданы" in sql


def test_armor_increases_max_health_and_weapon_increases_attack_damage():
    queries = Path(__file__).parents[1] / "database" / "queries.py"
    source = queries.read_text(encoding="utf-8")
    start = source.index("async def get_team_battle_stats")
    end = source.index("async def get_daily_stats", start)
    query = source[start:end]

    # Слот определяет назначение бонуса: броня -> максимум здоровья,
    # оружие -> атака бойца (она используется как базовый итоговый урон).
    assert "WHEN et.equipment_type='defense'" in query
    assert "THEN COALESCE((et.base_stats->>'health')::int,0)" in query
    assert "WHEN et.equipment_type='weapon'" in query
    assert "THEN COALESCE((et.base_stats->>'attack')::int,0)" in query
    assert "AS weapon_damage_bonus" in query
    assert "f.base_attack AS base_attack" in query
    assert "base_defense" not in query


def test_equipment_effect_is_selected_for_inventory_screen():
    queries = Path(__file__).parents[1] / "database" / "queries.py"
    source = queries.read_text(encoding="utf-8")
    start = source.index("async def get_equipment(")
    end = source.index("async def equip_item", start)
    query = source[start:end]
    assert "et.base_stats" in query
    assert "et.effect" in query


def test_campaign_completion_serializes_first_clear_rewards_per_player():
    queries = Path(__file__).parents[1] / "database" / "queries.py"
    source = queries.read_text(encoding="utf-8")
    start = source.index("async def complete_campaign_level(")
    end = source.index("async def get_campaign_progress", start)
    function = source[start:end]

    # Прогресс уровня может отсутствовать, поэтому блокируем существующую
    # строку игрока до проверки first_clear и выдачи наград.
    player_lock = function.index("SELECT user_id FROM players WHERE user_id=$1 FOR UPDATE")
    first_clear_check = function.index("SELECT is_completed FROM campaign_progress")
    reward_grant = function.index("if first_clear and reward.get(\"item\")")
    assert player_lock < first_clear_check < reward_grant
    assert "raise PlayerNotFoundError(\"Игрок не найден.\")" in function


def test_equipment_upgrade_uses_slot_and_next_rarity_not_identical_name():
    queries = Path(__file__).parents[1] / "database" / "queries.py"
    source = queries.read_text(encoding="utf-8")
    start = source.index("async def upgrade_equipment(")
    end = source.index("async def grant_random_equipment", start)
    function = source[start:end]
    assert "WHERE equipment_type=$1 AND rarity=$2" in function
    assert 'row["equipment_type"], new_rarity' in function
    assert "WHERE name=$1 AND rarity=$2" not in function


def test_equipment_catalog_has_each_slot_and_rarity_for_upgrade_path():
    migration = Path(__file__).parents[1] / "database" / "migrations" / "006_progression_systems.sql"
    sql = migration.read_text(encoding="utf-8")
    for equipment_type in ("weapon", "defense"):
        for rarity in ("common", "rare", "epic"):
            assert f"'{equipment_type}','{rarity}'" in sql


def test_starting_new_level_does_not_overwrite_an_active_battle():
    handlers = Path(__file__).parents[1] / "bot" / "handlers.py"
    source = handlers.read_text(encoding="utf-8")
    start = source.index("async def start_level(")
    end = source.index("def _fighters_keyboard", start)
    function = source[start:end]
    restore = function.index("_get_or_restore_session(c.from_user.id, db_pool)")
    reject = function.index("У тебя уже есть незавершённый бой")
    create = function.index("sessions.create(")
    assert restore < reject < create


def test_team_queries_reuse_the_current_connection_instead_of_nested_pool_acquire():
    queries = Path(__file__).parents[1] / "database" / "queries.py"
    source = queries.read_text(encoding="utf-8")
    start = source.index("async def set_team_slot(")
    end = source.index("# ---------- Инвентарь ----------", start)
    set_slot = source[start:end]
    assert "_get_or_create_team(c,user_id)" in set_slot
    assert "get_or_create_team(pool,user_id)" not in set_slot

    start = source.index("async def get_team_battle_stats(")
    end = source.index("async def get_daily_stats", start)
    battle_stats = source[start:end]
    assert "_get_or_create_team(c, user_id)" in battle_stats
    assert "get_or_create_team(pool, user_id)" not in battle_stats


def test_team_creation_serializes_first_team_creation_per_player():
    queries = Path(__file__).parents[1] / "database" / "queries.py"
    source = queries.read_text(encoding="utf-8")
    start = source.index("async def _get_or_create_team(")
    end = source.index("async def get_or_create_team", start)
    helper = source[start:end]
    player_lock = helper.index("SELECT user_id FROM players WHERE user_id=$1 FOR UPDATE")
    team_lookup = helper.index("SELECT team_id FROM player_teams")
    team_insert = helper.index("INSERT INTO player_teams")
    assert player_lock < team_lookup < team_insert
    assert "raise PlayerNotFoundError(\"Игрок не найден.\")" in helper


def test_every_campaign_fighter_reward_exists_in_fighter_catalog():
    migration = Path(__file__).parents[1] / "database" / "migrations" / "005_game_catalog.sql"
    sql = migration.read_text(encoding="utf-8")
    catalog_names = set(re.findall(r"\('([^']+)'\s*,", sql))
    reward_names = {
        level["reward"]["fighter"]
        for level in CAMPAIGN_LEVELS.values()
        if level.get("reward") and level["reward"].get("fighter")
    }
    assert reward_names == {"Поко", "Пайпер"}
    assert reward_names <= catalog_names


def test_battle_message_displays_turn_owner_and_previous_action():
    handlers = Path(__file__).parents[1] / "bot" / "handlers.py"
    source = handlers.read_text(encoding="utf-8")
    start = source.index("def _battle_text(")
    end = source.index("async def _get_or_restore_session", start)
    function = source[start:end]
    assert "Ход: {current_side}" in function
    assert "Последнее действие:" in function
    assert "s.last_action" in function


def test_starr_drop_migration_tracks_opened_state_and_preserves_old_claims():
    migration = Path(__file__).parents[1] / "database" / "migrations" / "011_starr_drop_opening.sql"
    sql = migration.read_text(encoding="utf-8")
    assert "ADD COLUMN IF NOT EXISTS opened_at TIMESTAMPTZ" in sql
    assert "WHERE opened_at IS NULL AND reward_type <> 'campaign'" in sql
    assert "idx_starr_drops_pending" in sql


def test_starr_drop_rewards_are_connected_to_existing_equipment_catalog():
    queries = Path(__file__).parents[1] / "database" / "queries.py"
    source = queries.read_text(encoding="utf-8")
    start = source.index("async def _grant_random_equipment")
    end = source.index("# ---------- Starr Drop ----------", start)
    equipment_grant = source[start:end]
    assert "equipment_templates WHERE rarity='common'" in equipment_grant
    assert "INSERT INTO player_equipment" in equipment_grant
    assert "STARR_DROP_TABLE = (" in source
    assert '("equipment", 12, {"equipment_type": "weapon", "rarity": "common"})' in source
    assert "FROM equipment_templates et" in source
    assert "opened_at=NOW()" in source


def test_campaign_starr_drops_can_be_listed_and_opened_only_by_owner():
    queries = Path(__file__).parents[1] / "database" / "queries.py"
    source = queries.read_text(encoding="utf-8")
    assert "async def get_pending_campaign_starr_drops" in source
    assert "async def open_campaign_starr_drop" in source
    assert "WHERE drop_id=$1 AND user_id=$2 AND opened_at IS NULL FOR UPDATE" in source


def test_rewards_screen_exposes_daily_and_campaign_starr_drops():
    handlers = Path(__file__).parents[1] / "bot" / "handlers.py"
    source = handlers.read_text(encoding="utf-8")
    assert "Открыть ежедневный Starr Drop" in source
    assert "campaign_drop:{drop['drop_id']}" in source
    assert "Новая экипировка" in source


def test_each_of_first_three_daily_wins_creates_its_own_starr_drop():
    queries = Path(__file__).parents[1] / "database" / "queries.py"
    source = queries.read_text(encoding="utf-8")
    start = source.index("async def record_campaign_win(")
    end = source.index("async def get_pending_daily_starr_drops", start)
    function = source[start:end]
    assert 'drop_earned = row["wins"] <= 3' in function
    assert "INSERT INTO starr_drops(user_id, reward_type, reward_data)" in function
    assert "jsonb_build_object('win', $2::integer)" in function
    assert "daily_drop_claimed" not in function or "daily_drop_claimed = FALSE" in function


def test_rewards_screen_lists_multiple_daily_drops_individually():
    handlers = Path(__file__).parents[1] / "bot" / "handlers.py"
    source = handlers.read_text(encoding="utf-8")
    assert "get_pending_daily_starr_drops" in source
    assert "callback_data=f\"daily_drop:{drop['drop_id']}\"" in source
    assert 'F.data.startswith("daily_drop:")' in source
    assert "Неоткрытые ежедневные Starr Drop" in source


def test_super_callback_does_not_offer_manual_enemy_or_cell_selection():
    source = (Path(__file__).parents[1] / "bot" / "handlers.py").read_text(encoding="utf-8")
    start = source.index('async def use_super_callback')
    end = source.index('async def _perform_super', start)
    handler = source[start:end]
    assert 'supertarget:' not in handler
    assert 'supercell:' not in handler
    assert 'await _perform_super(c, db_pool, unit_id, None)' in handler


def test_starr_drop_callbacks_acknowledge_before_database_access_and_log_errors():
    source = (Path(__file__).parents[1] / "bot" / "handlers.py").read_text(encoding="utf-8")
    for callback_name in ("daily_drop_callback", "campaign_drop_callback"):
        start = source.index(f"async def {callback_name}")
        end = source.find("@router.", start)
        block = source[start:end if end != -1 else None]
        assert block.index('await c.answer("Открываю Starr Drop…")') < block.index('await open_campaign_starr_drop')
        assert 'logger.exception' in block
