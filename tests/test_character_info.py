from game.character_info import ability_lines


def test_player_info_lists_attack_defense_super_and_passive():
    lines = ability_lines("Шелли", 32)
    assert any(line.startswith("Атака:") and "32" in line for line in lines)
    assert any(line.startswith("Защитная способность:") and "55 HP" in line for line in lines)
    assert any(line.startswith("Суперспособность:") and "70" in line and "35" in line for line in lines)
    assert any(line.startswith("Пассивная способность:") and "50%" in line for line in lines)


def test_past_robot_info_explains_accumulated_damage_and_base_ten():
    lines = ability_lines("Робот из прошлого", 10, enemy=True)
    attack = next(line for line in lines if line.startswith("Способность A:"))
    assert "10 базового урона" in attack
    assert "накопленный урон" in attack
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



def test_white_defense_description_matches_heal_and_shield_effect():
    lines = ability_lines("Вайт", 1)
    defense = next(line for line in lines if line.startswith("Защитная способность:"))
    assert "55% недостающего HP" in defense
    assert "щит 10%" in defense
    assert "создаёт одно облако" not in defense.lower()


def test_player_attack_description_uses_current_attack_stat():
    lines = ability_lines("Шелли", 32)
    attack = next(line for line in lines if line.startswith("Атака:"))
    assert "32 урона" in attack


def test_poco_attack_description_mentions_vertical_column():
    lines = ability_lines("Поко", 22)
    attack = next(line for line in lines if line.startswith("Атака:"))
    assert "22 урона" in attack
    assert "вертикальной колонке" in attack


def test_unsupported_generic_passives_are_not_shown():
    for fighter in ("Поко", "Пайпер", "Динамайк", "Ева", "Тик"):
        lines = ability_lines(fighter, 20)
        assert not any(line.startswith("Пассивная способность:") for line in lines), fighter


def test_robot_dog_and_shooter2_specials_are_visible():
    dog = ability_lines("Робот-собачка", 16, enemy=True)
    shooter = ability_lines("Робот-стрелок 2", 18, enemy=True)
    assert any(line.startswith("Способность A:") and "Стальной рывок" in line for line in dog)
    assert any(line.startswith("Способность Z:") and "Хороший мальчик" in line for line in dog)
    assert any(line.startswith("Способность A:") and "Выследить" in line for line in shooter)
    assert any(line.startswith("Способность Z:") and "уязвимость" in line for line in shooter)


def test_robot_boxer_two_z_description_matches_one_full_turn():
    lines = ability_lines("Робот-боксёр 2", 12, attack_hits=2, enemy=True)
    defense = next(line for line in lines if line.startswith("Способность Z:"))
    assert "1 ход" in defense



def test_robot_pie_a_and_z_are_both_displayed():
    lines = ability_lines("Робот-пирог", 12, enemy=True)
    assert any(line.startswith("Способность A:") and "20%" in line for line in lines)
    assert any(line.startswith("Способность Z:") and "35 HP" in line for line in lines)


def test_boss_and_kaiju_show_specials_without_zero_damage_basic_attack():
    boss = ability_lines("Робот-босс", 0, enemy=True)
    kaiju = ability_lines("Кайдзю", 0, enemy=True)
    for lines in (boss, kaiju):
        assert not any("0 урона за попадание" in line for line in lines)
        assert any(line.startswith("Способность A:") for line in lines)
        assert any(line.startswith("Способность Z:") for line in lines)
        assert any(line.startswith("Пассивная способность:") for line in lines)



def test_eve_guard_and_theatre_mortis_skin_descriptions_match_effects():
    eve = ability_lines("Ева", 24)
    guard = next(line for line in eve if line.startswith("Защитная способность:"))
    assert "3 раунда" in guard
    assert "2 хода" in guard

    mortis = ability_lines("Мортис", 34, skin_name="Театральный Мортис")
    attack = next(line for line in mortis if line.startswith("Атака:"))
    assert "вместо неё" in attack
    assert "45 урона" in attack



def test_trashcan_robot_a_z_and_p_are_visible():
    lines = ability_lines("Робот в мусорке", 18, enemy=True)
    assert any(line.startswith("Способность A:") and "отравляет" in line for line in lines)
    assert any(line.startswith("Способность Z:") and "щит 25%" in line for line in lines)
    assert any(line.startswith("Пассивная способность:") and "25 урона" in line for line in lines)



def test_display_catalog_covers_all_campaign_enemy_types():
    from game.campaign import ENEMY_STATS
    from game.character_info import ENEMY_ABILITIES

    assert set(ENEMY_ABILITIES) == set(ENEMY_STATS)
    for enemy_name, stats in ENEMY_STATS.items():
        lines = ability_lines(
            enemy_name,
            stats["attack"],
            attack_hits=stats.get("attack_hits", 1),
            enemy=True,
        )
        assert lines, enemy_name


def test_player_and_skin_catalogs_cover_all_nine_fighters():
    from game.character_info import PLAYER_ABILITIES, SKIN_ABILITIES
    from game.skin_abilities import SKIN_NAMES

    assert set(PLAYER_ABILITIES) == set(SKIN_NAMES)
    assert set(SKIN_ABILITIES) == set(SKIN_NAMES.values())
