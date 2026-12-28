import asyncio

import pytest

from game.pvp_runtime import PvpRuntime


def team(name, health=100, attack=20):
    return [{
        "name": name,
        "base_health": health,
        "base_attack": attack,
        "weapon_damage_bonus": 0,
        "equipment_effects": [],
        "active_skin_name": "default",
    }]


@pytest.mark.asyncio
async def test_runtime_matches_two_players_and_starts_after_both_confirm():
    runtime = PvpRuntime()
    try:
        first = await runtime.enqueue(101, team("Шелли"))
        assert first.status == "queued"
        second = await runtime.enqueue(202, team("Поко"))
        assert second.status == "matched"
        match = second.match
        assert match is not None

        battle_one = runtime.get(101)[1]
        battle_two = runtime.get(202)[1]
        assert battle_one is battle_two
        assert len(battle_one.visible_units(101)) == 1
        assert len(battle_one.visible_units(202)) == 1

        # The teams are on opposite halves; a player cannot place an enemy unit.
        own_id = battle_one.visible_units(101)[0].unit_id
        with pytest.raises(ValueError):
            await runtime.place(101, own_id, 1)
        await runtime.place(101, own_id, 20)

        accepted, started, _ = await runtime.confirm_placement(101)
        assert accepted and not started
        accepted, started, _ = await runtime.confirm_placement(202)
        assert accepted and started
        assert match.phase == "battle"
        assert match.current_player_id in (101, 202)
    finally:
        await runtime.shutdown()


@pytest.mark.asyncio
async def test_runtime_keeps_simultaneous_matches_isolated():
    runtime = PvpRuntime()
    try:
        await runtime.enqueue(1, team("Шелли"))
        m1 = (await runtime.enqueue(2, team("Поко"))).match
        await runtime.enqueue(3, team("Динамайк"))
        m2 = (await runtime.enqueue(4, team("Мортис"))).match
        assert m1 is not None and m2 is not None
        assert m1.match_id != m2.match_id
        assert runtime.get(1)[1] is not runtime.get(3)[1]
        assert runtime.get(1)[1].player_ids == (1, 2)
        assert runtime.get(3)[1].player_ids == (3, 4)
    finally:
        await runtime.shutdown()


@pytest.mark.asyncio
async def test_forfeit_cleans_runtime_and_releases_both_players():
    runtime = PvpRuntime()
    try:
        await runtime.enqueue(11, team("Шелли"))
        result = await runtime.enqueue(22, team("Поко"))
        match = result.match
        assert match is not None
        await runtime.forfeit(11)
        assert match.winner_id == 22
        assert match.loser_id == 11
        assert runtime.get(11) is None
        assert runtime.get(22) is None
        # Both users can immediately enter a new queue.
        assert (await runtime.enqueue(11, team("Шелли"))).status == "queued"
    finally:
        await runtime.shutdown()
