from interface.keyboards import modes_keyboard
from interface.premium_emoji import EMOJI_IDS, fighter_emoji


def test_pvp_and_roborrubka_unlock_together_after_campaign_level_25():
    locked = modes_keyboard(25).inline_keyboard
    assert locked[0][0].callback_data == "pvp:locked"
    assert locked[1][0].callback_data == "roborrubka:locked"

    unlocked = modes_keyboard(26).inline_keyboard
    assert unlocked[0][0].callback_data == "pvp:search"
    assert unlocked[1][0].callback_data == "roborrubka:start"


def test_explosive_wizard_dynamike_skin_uses_supplied_premium_emoji():
    expected = EMOJI_IDS["dynamike_wizard"]
    for skin_name in (
        "Взрывной волшебник Диномайк",
        "Взрывной Волшебник Диномайк",
        "Взрывной волшебник Динамайк",
        "Взрывной Волшебник Динамайк",
        "Волшебник Диномайк",
    ):
        rendered = fighter_emoji("Динамайк", skin_name=skin_name)
        assert f'emoji-id="{expected}"' in rendered
