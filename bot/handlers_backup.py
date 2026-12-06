from aiogram import Router, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery
from aiogram.exceptions import TelegramBadRequest
from database.queries import (register_player,get_player,get_tutorial_progress,set_tutorial_step,
    complete_tutorial,get_owned_fighters,get_campaign_progress,complete_campaign_level,
    purchase_fighter,InsufficientFundsError,get_team,set_team_slot,clear_team_slot,get_equipment,equip_item,upgrade_equipment,record_campaign_win,claim_daily_starr_drop,get_daily_stats,get_pending_campaign_starr_drops,open_campaign_starr_drop,get_team_battle_stats,get_skin_catalog,purchase_skin,set_active_skin,save_active_battle,load_active_battle,delete_active_battle,get_inventory)
from interface.keyboards import main_menu,tutorial_keyboard,campaign_keyboard,targets_keyboard,shop_keyboard
from game.session import sessions
from game.battle_view import format_battle_board
from game.targeting import get_available_targets
from game.narrative import INTRO, get_level_start, get_level_after
from game.tutorial import transition_tutorial_step

router=Router()

async def _transition_tutorial_step(db_pool, user_id: int, expected: str, next_step: str):
    """Однократный переход шага обучения, если он всё ещё ожидается."""
    return await transition_tutorial_step(
        db_pool, user_id, expected, next_step,
        get_tutorial_progress, set_tutorial_step,
    )


async def _advance_tutorial(db_pool, user_id: int, expected: str, next_step: str, text: str):
    """Однократный переход обучения; возвращает текст только при реальном переходе."""
    changed = await _transition_tutorial_step(db_pool, user_id, expected, next_step)
    return text if changed else None

@router.message(CommandStart())
async def start_handler(message:Message,db_pool):
    u=message.from_user
    await register_player(db_pool,u.id,u.username,u.full_name)
    player=await get_player(db_pool,u.id)
    progress=await get_tutorial_progress(db_pool,u.id)
    if progress is None:
        await message.answer("Не удалось загрузить обучение. Проверь миграции базы данных.")
    elif progress["completed_at"] is None:
        step = progress["current_step"]
        if step == "intro":
            await message.answer(INTRO, reply_markup=tutorial_keyboard())
        elif step == "brem_dialogue":
            await message.answer(
                "Брем: Рад знакомству! Добро пожаловать в Brawl Fights.\n\n"
                "Впереди тебя ждут сражения, новые бойцы и множество испытаний.",
                reply_markup=tutorial_keyboard(),
            )
        elif step == "campaign_intro":
            await message.answer(
                "Брем: Теперь пора познакомиться с кампанией!\n\n"
                "Тебя ждут сражения, новые противники и награды. Я помогу тебе освоить основы.",
                reply_markup=tutorial_keyboard(),
            )
        elif step == "await_level1":
            await message.answer(
                "Брем: Твоё первое испытание уже ждёт! Открой «Кампания» и выбери уровень 1.",
                reply_markup=main_menu(),
            )
        else:
            await message.answer(
                "Обучение продолжается. Вернись к текущему сражению.",
                reply_markup=tutorial_keyboard(),
            )
    else:
        await message.answer(f"С возвращением, {player['display_name']}!\n🪙 {player['coins']} монет · 💎 {player['gems']} гемов",reply_markup=main_menu())

@router.message(Command("help"))
async def help_handler(message:Message):
    await message.answer("Brawl Fights — пошаговая тактическая RPG. Выбирай бойца, затем цель атаки. Команда /start открывает главное меню.")

@router.message(F.text=="Продолжить")
async def tutorial_continue(message:Message,db_pool):
    p=await get_tutorial_progress(db_pool,message.from_user.id)
    if p is None:
        return await message.answer("Прогресс обучения не найден. Отправь /start.")
    if p["completed_at"] is not None:
        return await message.answer("Обучение уже завершено.",reply_markup=main_menu())
    if p["current_step"] == "intro":
        await set_tutorial_step(db_pool, message.from_user.id, "brem_dialogue")
        return await message.answer(
            "Брем: Рад знакомству! Добро пожаловать в Brawl Fights.\n\n"
            "Впереди тебя ждут сражения, новые бойцы и множество испытаний.",
            reply_markup=tutorial_keyboard(),
        )
    elif p["current_step"] == "brem_dialogue":
        await set_tutorial_step(db_pool, message.from_user.id, "campaign_intro")
        return await message.answer(
            "Брем: Теперь пора познакомиться с кампанией!\n\n"
            "Тебя ждут сражения, новые противники и награды. Я помогу тебе освоить основы.",
            reply_markup=tutorial_keyboard(),
        )
    elif p["current_step"] == "campaign_intro":
        await set_tutorial_step(db_pool, message.from_user.id, "await_level1")
        return await message.answer(
            "Брем: Ну что, пора начинать твоё первое испытание!\n\n"
            "Открой «Кампания» и выбери уровень 1.",
            reply_markup=main_menu(),
        )
    elif p["current_step"] == "await_level1":
        return await message.answer(
            "Брем: Твоё первое испытание уже ждёт! Открой «Кампания» и выбери уровень 1.",
            reply_markup=main_menu(),
        )
    await message.answer("Продолжи обучение в текущем сражении.",reply_markup=tutorial_keyboard())

@router.message(F.text=="Профиль")
async def profile(message:Message,db_pool):
    p=await get_player(db_pool,message.from_user.id)
    if not p: return await message.answer("Профиль не найден. Отправь /start.")
    await message.answer(f"👤 ПРОФИЛЬ\nИмя: {p['display_name']}\nID: {p['user_id']}\n\n🪙 Монеты: {p['coins']}\n💎 Гемы: {p['gems']}\n🏆 Следующий уровень кампании: {min(p['campaign_level'],25)}")

@router.message(F.text=="Кампания")
async def campaign(message:Message,db_pool):
    p=await get_player(db_pool,message.from_user.id)
    if not p: return await message.answer("Сначала отправь /start.")
    await message.answer(f"КАМПАНИЯ\nОткрыто до уровня {min(p['campaign_level'],25)}. Выбери испытание:",reply_markup=campaign_keyboard(min(p['campaign_level'],25)))

@router.callback_query(F.data=="locked")
async def locked(c:CallbackQuery):
    await c.answer("Сначала пройди предыдущие уровни.",show_alert=True)

@router.callback_query(F.data.startswith("level:"))
async def start_level(c:CallbackQuery,db_pool):
    level=int(c.data.split(":")[1])
    # Не перезаписываем незавершённую сессию при повторном выборе уровня.
    # Сначала предлагаем продолжить сохранённый бой.
    active_session = await _get_or_restore_session(c.from_user.id, db_pool)
    if active_session is not None:
        return await c.answer(
            "У тебя уже есть незавершённый бой. Нажми «Продолжить бой».",
            show_alert=True,
        )
    p=await get_player(db_pool,c.from_user.id)
    if not p or level>min(p["campaign_level"],25):
        return await c.answer("Этот уровень ещё закрыт.",show_alert=True)
    fighters=await get_team_battle_stats(db_pool,c.from_user.id)
    if not fighters: return await c.answer("У тебя нет бойцов.",show_alert=True)
    try: s=sessions.create(c.from_user.id,level,fighters)
    except ValueError as e: return await c.answer(str(e),show_alert=True)
    await save_active_battle(db_pool,c.from_user.id,level,sessions.export(c.from_user.id))
    await c.answer()
    opening = get_level_start(level)
    if opening:
        await c.message.answer(opening)
    if level == 1:
        await set_tutorial_step(db_pool, c.from_user.id, "level1_wait_select")
    elif level == 2:
        await set_tutorial_step(db_pool, c.from_user.id, "level2_wait_damage")
    elif level == 3:
        await set_tutorial_step(db_pool, c.from_user.id, "level3_wait_charge")
    await save_active_battle(db_pool,c.from_user.id,level,sessions.export(c.from_user.id))
    await _edit_message(
        c.message,
        _placement_text(s) + "\n\nВыбери бойца, затем свободную клетку в нижних двух рядах. Когда закончишь — нажми «Готово».",
        reply_markup=_placement_keyboard(s),
    )

def _placement_text(s):
    return _battle_text(s) + "\n\nРАССТАНОВКА: твои бойцы должны находиться в рядах 4–5."

def _placement_keyboard(s):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    rows = []
    for unit in s.battle.get_alive_units("player"):
        rows.append([InlineKeyboardButton(
            text=f"📍 {unit.fighter_name} · ряд {(unit.position-1)//5+1}, клетка {(unit.position-1)%5+1}",
            callback_data=f"place:{unit.unit_id}")])
    rows.append([InlineKeyboardButton(text="✅ Готово", callback_data="placeconfirm")])
    return InlineKeyboardMarkup(inline_keyboard=rows)