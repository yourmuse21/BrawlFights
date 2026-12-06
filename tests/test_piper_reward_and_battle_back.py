from pathlib import Path

from game.campaign import get_campaign_level

ROOT = Path(__file__).parents[1]


def test_level_15_first_clear_rewards_piper_without_replacing_team_slots():
    level = get_campaign_level(15)
    assert level["reward"]["fighter"] == "Пайпер"

    queries = (ROOT / "database" / "queries.py").read_text(encoding="utf-8")
    start = queries.index("async def complete_campaign_level(")
    end = queries.index("async def get_campaign_progress", start)
    function = queries[start:end]

    # The campaign reward grants a roster entry, not a team slot; team slots
    # remain a separate, user-editable three-fighter lineup.
    assert 'if first_clear and reward.get("fighter"):' in function
    assert "fighter_granted = await _grant_fighter(c, user_id, reward[\"fighter\"])" in function
    assert "team_slots" not in function


def test_action_target_screens_have_a_back_path_to_the_same_fighter_actions():
    keyboard_source = (ROOT / "interface" / "keyboards.py").read_text(encoding="utf-8")
    handler_source = (ROOT / "bot" / "handlers.py").read_text(encoding="utf-8")

    assert 'callback_data=f"actionback:{unit_id}"' in keyboard_source
    assert 'callback_data=f"actionback:{actor.unit_id}"' in handler_source
    assert '@router.callback_query(F.data.startswith("actionback:"))' in handler_source
    assert "reply_markup=_fighter_action_keyboard(s, unit)" in handler_source


def test_team_slot_picker_allows_swapping_an_owned_fighter_into_any_slot():
    queries = (ROOT / "database" / "queries.py").read_text(encoding="utf-8")
    handlers = (ROOT / "bot" / "handlers.py").read_text(encoding="utf-8")
    start = queries.index("async def set_team_slot(")
    end = queries.index("async def clear_team_slot", start)
    function = queries[start:end]

    assert "source_slot" in function
    assert "target_fighter_id" in function
    assert "DELETE FROM team_slots" in function
    assert "поменять слот" in handlers


def test_level_15_adds_temporary_piper_before_placement_without_owning_her():
    handlers = (ROOT / "bot" / "handlers.py").read_text(encoding="utf-8")
    session_source = (ROOT / "game" / "session.py").read_text(encoding="utf-8")
    start = handlers.index('async def start_level(')
    end = handlers.index('def _placement_text', start)
    start_level = handlers[start:end]

    assert 'if level == 15 and not any(f["name"] == "Пайпер" for f in fighters):' in start_level
    assert "FROM fighters WHERE name=\'Пайпер\'" in start_level
    assert 'fighters.append(dict(trial_piper))' in start_level
    assert 'battle_team_limit = 4 if level == 15 else 3' in session_source
    # Temporary guest is only inserted into the battle session here;
    # permanent collection grant remains in complete_campaign_level on victory.
    assert 'complete_campaign_level(db_pool, user_id, s.level, 25)' in handlers


def test_level_15_session_can_place_fourth_fighter_but_other_levels_keep_three():
    from game.session import BattleSessions
    manager = BattleSessions()
    four = [
        {"name": "Шелли", "base_health": 285, "base_attack": 32},
        {"name": "Поко", "base_health": 250, "base_attack": 22},
        {"name": "Динамайк", "base_health": 225, "base_attack": 31},
        {"name": "Пайпер", "base_health": 195, "base_attack": 30},
    ]
    level15 = manager.create(772015, 15, four)
    assert [u.fighter_name for u in level15.battle.get_alive_units("player")] == [
        "Шелли", "Поко", "Динамайк", "Пайпер"
    ]
    assert len(level15.battle.get_alive_units("player")) == 4
    other = manager.create(772014, 14, four)
    assert len(other.battle.get_alive_units("player")) == 3
