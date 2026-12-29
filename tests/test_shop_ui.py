import unittest
from pathlib import Path

from database.queries import (
    SHOP_EXCLUDED_FIGHTERS, TROPHY_ONLY_SKINS, SHOP_ONLY_80_GEM_SKINS,
    DROP_EXCLUDED_SKINS, skin_shop_price,
)


ROOT = Path(__file__).parents[1]


class ShopUiTests(unittest.TestCase):
    def test_main_menu_has_no_separate_skins_button(self):
        source = (ROOT / "interface" / "keyboards.py").read_text(encoding="utf-8")
        main_menu_source = source.split("def tutorial_keyboard", 1)[0]
        self.assertIn('KeyboardButton(text="Магазин")', main_menu_source)
        self.assertNotIn('KeyboardButton(text="Скины")', main_menu_source)

    def test_shop_has_three_requested_tabs(self):
        source = (ROOT / "interface" / "keyboards.py").read_text(encoding="utf-8")
        self.assertIn('callback_data="shop:fighters"', source)
        self.assertIn('callback_data="shop:skins"', source)
        self.assertIn('callback_data="shop:resources"', source)

    def test_exclusive_winter_skins_cost_80_and_are_drop_excluded(self):
        expected = {
            "Праздничный Фрэнк", "Сантамайк", "Снеговик Тик",
            "Хладнокровная Наджия", "Бревновогодний Спайк",
        }
        self.assertEqual(set(SHOP_ONLY_80_GEM_SKINS), expected)
        self.assertEqual({skin_shop_price(name) for name in expected}, {80})
        self.assertTrue(expected.issubset(set(DROP_EXCLUDED_SKINS)))

    def test_trophy_and_icy_rewards_are_not_in_shop_or_starr_drops(self):
        self.assertEqual(set(SHOP_EXCLUDED_FIGHTERS), {"Айси", "Вайт", "Скай", "Честер"})
        self.assertEqual(
            set(TROPHY_ONLY_SKINS),
            {"Звёздная Шелли", "Эль Рудо Примо", "Поко Старр"},
        )
        self.assertTrue(set(TROPHY_ONLY_SKINS).issubset(set(DROP_EXCLUDED_SKINS)))
        self.assertIn("Пингвиненок Айси", DROP_EXCLUDED_SKINS)
        self.assertEqual(skin_shop_price("Бандитка Шелли"), 50)

    def test_fighter_card_does_not_repeat_skin_description_before_full_abilities(self):
        source = (ROOT / "bot" / "handlers.py").read_text(encoding="utf-8")
        start = source.index("async def _fighter_card_content")
        end = source.index("@router.message(F.text==\"Бойцы\")", start)
        card = source[start:end]
        self.assertIn("Защита Z —", card)
        self.assertNotIn("lines.append(f\"  {skin['description']}\")", card)
