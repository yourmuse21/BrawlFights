from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from interface.premium_emoji import EMOJI_IDS

def main_menu():
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="Кампания"),KeyboardButton(text="Магазин")],
        [KeyboardButton(text="Профиль"),KeyboardButton(text="Бойцы")],
        [KeyboardButton(text="Команда"),KeyboardButton(text="Экипировка")],
        [KeyboardButton(text="Награды"),KeyboardButton(text="Инвентарь")],
        [KeyboardButton(text="Продолжить бой"),KeyboardButton(text="Режимы")],
        [KeyboardButton(text="Трофеи")]],resize_keyboard=True,input_field_placeholder="Выберите раздел")

def tutorial_keyboard():
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Продолжить")]],resize_keyboard=True)

def campaign_keyboard(unlocked: int):
    rows=[]
    for start in range(1, 26, 5):
        rows.append([
            InlineKeyboardButton(
                text=f"{n}{' 🔒' if n > unlocked else ''}",
                callback_data=f"level:{n}" if n <= unlocked else "locked"
            )
            for n in range(start, min(start + 5, 26))
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def targets_keyboard(unit_id, targets):
    rows = [
        [InlineKeyboardButton(text=f"{u.fighter_name} · {u.current_health}/{u.max_health} HP",callback_data=f"hit:{unit_id}:{u.unit_id}")]
        for u in targets
    ]
    rows.append([InlineKeyboardButton(text="↩️ Назад к действиям", callback_data=f"actionback:{unit_id}")])
    rows.append([InlineKeyboardButton(text="🚪 Отменить бой", callback_data="battlecancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def battle_keyboard(pending, enemies):
    rows=[]
    for unit in pending:
        rows.append([InlineKeyboardButton(text=f"{unit.fighter_name} · атаковать",icon_custom_emoji_id=EMOJI_IDS.get("attack"),callback_data=f"choose:{unit.unit_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None

def shop_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Бойцы", icon_custom_emoji_id=EMOJI_IDS.get("shelly"), callback_data="shop:fighters")],
        [InlineKeyboardButton(text="Скины", callback_data="shop:skins")],
        [InlineKeyboardButton(text="Ресурсы", icon_custom_emoji_id=EMOJI_IDS.get("gems"), callback_data="shop:resources")],
    ])


def shop_back_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ В магазин", callback_data="shop:home")]
    ])


def shop_resources_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="1 гем = 10 монет", icon_custom_emoji_id=EMOJI_IDS.get("gems"), callback_data="shop:exchange:gems")],
        [InlineKeyboardButton(text="10 монет = 1 гем", icon_custom_emoji_id=EMOJI_IDS.get("coins"), callback_data="shop:exchange:coins")],
        [InlineKeyboardButton(text="Starr Drop · 10 гемов", icon_custom_emoji_id=EMOJI_IDS.get("starr_drop"), callback_data="shop:buy_starr_drop")],
        [InlineKeyboardButton(text="↩️ В магазин", callback_data="shop:home")],
    ])


def modes_keyboard(unlocked: int):
    available = unlocked >= 26
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="⚔️ PvP · найти соперника" if available else "🔒 PvP · пройди уровень 25",
            callback_data="pvp:search" if available else "pvp:locked",
        )],
        [InlineKeyboardButton(
            text="🤖 Роборубка" if available else "🔒 Роборубка · пройди уровень 25",
            callback_data="roborrubka:start" if available else "roborrubka:locked",
        )],
    ])
