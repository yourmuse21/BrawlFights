import unittest
from pathlib import Path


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

    def test_fighter_card_does_not_repeat_skin_description_before_full_abilities(self):
        source = (ROOT / "bot" / "handlers.py").read_text(encoding="utf-8")
        start = source.index("async def _fighter_card_content")
        end = source.index("@router.message(F.text==\"Бойцы\")", start)
        card = source[start:end]
        self.assertIn("Защита Z —", card)
        self.assertNotIn("lines.append(f\"  {skin['description']}\")", card)
