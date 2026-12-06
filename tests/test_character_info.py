from game.character_info import ability_lines


def test_player_info_lists_attack_defense_super_and_passive():
    lines = ability_lines("Шелли", 32)
    assert any(line.startswith("Атака:") and "32" in line for line in lines)
    assert any(line.startswith("Защитная способность:") and "55 HP" in line for line in lines)
    assert any(line.startswith("Суперспособность:") and "70" in line and "35" in line for line in lines)
    assert any(line.startswith("Пассивная способность:") and "50%" in line for line in lines)


def test_past_robot_info_explains_accumulated_damage_and_base_ten():
    lines = ability_lines("Робот из прошлого", 10, enemy=True)
    passive = next(line for line in lines if line.startswith("Пассивная способность:"))
    assert "10 базового урона" in passive
    assert "накопленный урон" in passive
    assert any("Помехи" in line and "30%" in line and "2 ход" in line for line in lines)


def test_enemy_multi_hit_attack_is_shown():
    lines = ability_lines("Робот-боксёр", 9, attack_hits=2, enemy=True)
    assert "2 попадания" in lines[0]


def test_skin_replaces_attack_and_defense_but_keeps_super():
    lines = ability_lines("Шелли", 32, skin_name="Бандитка Шелли")
    assert any("Ограбление" in line and "26" in line for line in lines)
    assert any("Запасные патроны" in line and "20%" in line for line in lines)
    assert any(line.startswith("Суперспособность:") and "70" in line for line in lines)
    assert any("Суперспособность S не меняется" in line for line in lines)


def test_tick_attack_description_does_not_claim_remaining_bombs_stay_on_field():
    lines = ability_lines("Тик", 19, attack_hits=3)
    attack = next(line for line in lines if line.startswith("Атака:"))
    assert "остаются на поле" not in attack.lower()
    assert "срабатывают на наступившем враге" not in attack.lower()
    assert "3 удара по 19" in attack


def test_every_skin_has_attack_and_defense_on_separate_lines():
    from game.character_info import SKIN_ABILITIES

    for fighter_name, skin_name in [
        ("Шелли", "Бандитка Шелли"),
        ("Пайпер", "Розовая Пайпер"),
        ("Эль Примо", "Вампир Эль Примо"),
        ("Поко", "Фантом Поко"),
        ("Динамайк", "Взрывной волшебник Диномайк"),
        ("Мортис", "Театральный Мортис"),
        ("Ева", "Яблочная Ева"),
        ("Фрэнк", "Пляжный Фрэнк"),
        ("Тик", "Яичный Тик"),
    ]:
        lines = ability_lines(fighter_name, 20, skin_name=skin_name)
        attack_lines = [line for line in lines if line.startswith("Атака:")]
        defense_lines = [line for line in lines if line.startswith("Защитная способность:")]
        assert len(attack_lines) == 1, skin_name
        assert len(defense_lines) == 1, skin_name
        assert SKIN_ABILITIES[skin_name]["attack_name"] in attack_lines[0]
        assert SKIN_ABILITIES[skin_name]["defense_name"] in defense_lines[0]
