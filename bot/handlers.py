from aiogram import Router, F
import logging
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.exceptions import TelegramBadRequest
from html import escape
import re
from database.queries import (register_player,get_player,get_tutorial_progress,set_tutorial_step,
    complete_tutorial,get_owned_fighters,get_campaign_progress,complete_campaign_level,
    purchase_fighter,InsufficientFundsError,get_team,set_team_slot,clear_team_slot,get_equipment,equip_item,upgrade_equipment,record_campaign_win,get_daily_stats,get_pending_campaign_starr_drops,get_pending_daily_starr_drops,open_campaign_starr_drop,get_team_battle_stats,get_skin_catalog,get_fighter_skin_options,purchase_skin,set_active_skin,save_active_battle,load_active_battle,delete_active_battle,get_inventory,reset_player_progress,grant_lucky_starr_drop,add_currency,get_shop_fighters,exchange_currency,purchase_starr_drop,grant_fighter,claim_new_year_gift)
from interface.keyboards import main_menu,tutorial_keyboard,campaign_keyboard,targets_keyboard,shop_keyboard,modes_keyboard
from game.session import sessions
from game.pvp_runtime import pvp_runtime
from game.battle_view import format_battle_board, format_unit_state
from game.targeting import get_available_targets
from interface.premium_emoji import emoji, fighter_emoji, has_custom_emoji, EMOJI_IDS, FIGHTER_EMOJI, SKIN_EMOJI
from game.narrative import INTRO, get_level_start, get_level_after
from game.tutorial import transition_tutorial_step
from game.trophies import TROPHY_REWARDS, get_league, get_trophy_state, claim_trophy_reward

router=Router()
logger = logging.getLogger(__name__)

# Закрытая тестовая команда: доступна только владельцу тестового аккаунта.
_TEST_ADMIN_IDS = {5247931702, 7145301595}
_SANDBOX_SETUPS = {}

@router.message(Command("give"))
async def give_currency_command(message: Message, db_pool):
    if message.from_user.id not in _TEST_ADMIN_IDS:
        return await message.answer("Эта команда недоступна.")
    parts = (message.text or "").split()
    if len(parts) != 3:
        return await message.answer("Формат: /give <монеты> <гемы>\nНапример: /give 100000 100000")
    try:
        coins, gems = (int(value) for value in parts[1:])
        if coins < 0 or gems < 0 or (coins == 0 and gems == 0):
            raise ValueError
    except ValueError:
        return await message.answer("Укажи целые неотрицательные суммы; хотя бы одна должна быть больше нуля.")
    try:
        if coins:
            await add_currency(db_pool, message.from_user.id, "coins", coins, "Тестовая команда /give")
        if gems:
            await add_currency(db_pool, message.from_user.id, "gems", gems, "Тестовая команда /give")
        player = await get_player(db_pool, message.from_user.id)
        await message.answer(f"Тестовая валюта начислена.\n🪙 Монеты: {player['coins']}\n💎 Гемы: {player['gems']}")
    except Exception:
        logger.exception("Не удалось выполнить /give для тестового аккаунта")
        await message.answer("Не удалось начислить валюту. Проверь журнал запуска.")

@router.message(Command("givefighters"))
async def give_test_fighters_command(message: Message, db_pool):
    """Выдаёт десять новых бойцов только владельцу тестового аккаунта."""
    if message.from_user.id not in _TEST_ADMIN_IDS:
        return await message.answer("Эта команда недоступна.")

    fighter_names = (
        "Байрон", "Лу", "Наджия", "Винс", "Спайк",
        "Вольт", "Честер", "Вайт", "Айси", "Скай",
    )
    try:
        granted = []
        already_owned = []
        for fighter_name in fighter_names:
            if await grant_fighter(db_pool, message.from_user.id, fighter_name):
                granted.append(fighter_name)
            else:
                already_owned.append(fighter_name)

        await message.answer(
            "Тестовый набор бойцов готов!\n"
            f"Добавлено: {len(granted)} из 10.\n"
            f"Уже было в коллекции: {len(already_owned)}.\n\n"
            + "\n".join(f"• {name}" for name in fighter_names)
            + "\n\nОткрой «Бойцы», чтобы собрать команду."
        )
    except Exception:
        logger.exception("Не удалось выдать тестовый набор бойцов")
        await message.answer(
            "Не удалось выдать бойцов. Проверь, что миграция "
            "017_add_ten_fighters.sql применена и бот перезапущен."
        )



@router.message(Command("sandbox"))
async def sandbox_command(message: Message, db_pool):
    if message.from_user.id not in _TEST_ADMIN_IDS:
        return await message.answer("Эта команда недоступна.")
    active = await _get_or_restore_session(message.from_user.id, db_pool)
    if active is not None and getattr(active, "mode", "campaign") != "sandbox":
        return await message.answer("Сначала заверши или отмени текущий обычный бой.")
    if active is not None:
        sessions.remove(message.from_user.id)
    async with db_pool.acquire() as conn:
        rows = await conn.fetch("SELECT name FROM fighters ORDER BY name")
    fighter_names = [str(row["name"]) for row in rows]
    if not fighter_names:
        return await message.answer("Каталог бойцов пуст. Проверь миграции базы данных.")
    from game.campaign import ENEMY_STATS
    _SANDBOX_SETUPS[message.from_user.id] = {
        "fighters": fighter_names, "enemies": list(ENEMY_STATS),
        "position": None, "side": None, "move_unit_id": None,
        "pending_fighter": None, "skin_options": [], "skin_target_unit_id": None,
    }
    s = sessions.create_sandbox_empty(message.from_user.id)
    await message.answer(
        "🧪 <b>ПЕСОЧНИЦА — РЕДАКТОР ПОЛЯ</b>\n\n"
        "Поле полностью пустое. Нажми любую клетку, выбери сторону и затем бойца или противника. "
        "Можно расставить несколько любых бойцов и врагов, перемещать и удалять их. "
        "Супер заряжен на 100%. Бой начинается сразу после первой расстановки.",
        reply_markup=_battle_keyboard(s), parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("sandbox:cell:"))
async def sandbox_select_cell(c: CallbackQuery, db_pool):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    s = sessions.get(c.from_user.id)
    setup = _SANDBOX_SETUPS.get(c.from_user.id)
    if s is None or s.mode != "sandbox" or setup is None:
        return await c.answer("Песочница не найдена. Отправь /sandbox.", show_alert=True)
    try:
        position = int(c.data.rsplit(":", 1)[1])
        if not 1 <= position <= 25:
            raise ValueError
    except ValueError:
        return await c.answer("Некорректная клетка.", show_alert=True)
    moving_id = setup.get("move_unit_id")
    if moving_id is not None:
        unit = s.battle.get_unit(moving_id)
        if unit is None:
            setup["move_unit_id"] = None
            return await c.answer("Боец больше не найден.", show_alert=True)
        if s.battle.get_unit_at(position) is not None:
            return await c.answer("Клетка занята. Выбери пустую.", show_alert=True)
        if not s.battle.move_unit(moving_id, position):
            return await c.answer("Не удалось переместить бойца.", show_alert=True)
        setup["move_unit_id"] = None
        await c.answer("Боец перемещён.")
        return await _update_battle_screen(c.message, db_pool, c.from_user.id, s)
    if s.battle.get_unit_at(position) is not None:
        return await c.answer("Эта клетка уже занята.", show_alert=True)
    setup["position"] = position
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🟦 Поставить нашего бойца", callback_data="sandbox:side:player")],
        [InlineKeyboardButton(text="🟥 Поставить противника", callback_data="sandbox:side:enemy")],
        [InlineKeyboardButton(text="↩️ Назад к полю", callback_data="sandbox:back")],
    ])
    await c.answer()
    await _edit_message(c.message, f"Клетка <b>{position}</b> выбрана. Кого поставить?", reply_markup=markup)


@router.callback_query(F.data.startswith("sandbox:side:"))
async def sandbox_choose_side(c: CallbackQuery):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    setup = _SANDBOX_SETUPS.get(c.from_user.id)
    side = c.data.rsplit(":", 1)[1]
    if setup is None or setup.get("position") is None or side not in {"player", "enemy"}:
        return await c.answer("Сначала выбери свободную клетку.", show_alert=True)
    setup["side"] = side
    names = setup["fighters"] if side == "player" else setup["enemies"]
    prefix = "fighter" if side == "player" else "enemy"
    buttons = [InlineKeyboardButton(text=name[:60], callback_data=f"sandbox:add:{prefix}:{i}") for i, name in enumerate(names)]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    rows.append([InlineKeyboardButton(text="↩️ Назад к полю", callback_data="sandbox:back")])
    await c.answer()
    await _edit_message(
        c.message, "Выбери бойца для своей команды:" if side == "player" else "Выбери противника:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("sandbox:add:"))
async def sandbox_add_unit(c: CallbackQuery, db_pool):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    s = sessions.get(c.from_user.id)
    setup = _SANDBOX_SETUPS.get(c.from_user.id)
    if s is None or setup is None or setup.get("position") is None:
        return await c.answer("Сначала выбери клетку на поле.", show_alert=True)
    try:
        _, _, kind, raw_index = c.data.split(":")
        index, position = int(raw_index), int(setup["position"])
        if kind == "fighter":
            name = setup["fighters"][index]
            async with db_pool.acquire() as conn:
                row = await conn.fetchrow("SELECT name, base_health, base_attack FROM fighters WHERE name=$1", name)
            if row is None:
                return await c.answer("Боец не найден в каталоге.", show_alert=True)
            async with db_pool.acquire() as conn:
                skin_rows = await conn.fetch(
                    "SELECT name FROM skins WHERE fighter_id=(SELECT fighter_id FROM fighters WHERE name=$1) AND is_default=FALSE ORDER BY skin_id",
                    name,
                )
            skin_options = ["default"] + [str(item["name"]) for item in skin_rows]
            if len(skin_options) > 1:
                setup["pending_fighter"] = dict(row)
                setup["skin_options"] = skin_options
                buttons = [
                    [InlineKeyboardButton(
                        text="Стандартный образ" if skin == "default" else skin,
                        callback_data=f"sandbox:skin:{i}",
                    )]
                    for i, skin in enumerate(skin_options)
                ]
                buttons.append([InlineKeyboardButton(text="↩️ Назад к полю", callback_data="sandbox:back")])
                await c.answer()
                return await _edit_message(
                    c.message, f"Выбери скин для {name}:",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
                )
            choice = dict(row)
            choice["active_skin_name"] = "default"
            sessions.add_sandbox_unit(c.from_user.id, "player", choice, position)
        elif kind == "enemy":
            sessions.add_sandbox_unit(c.from_user.id, "enemy", setup["enemies"][index], position)
        else:
            raise ValueError("Неизвестный тип участника.")
    except (ValueError, IndexError, KeyError) as exc:
        return await c.answer(str(exc) or "Некорректный выбор.", show_alert=True)
    except Exception:
        logger.exception("Не удалось поставить сущность в песочнице")
        return await c.answer("Не удалось добавить бойца. Проверь журнал запуска.", show_alert=True)
    setup["position"] = None
    setup["side"] = None
    await c.answer("Добавлено на поле.")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data.startswith("sandbox:skin:"))
async def sandbox_add_with_skin(c: CallbackQuery, db_pool):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    s = sessions.get(c.from_user.id)
    setup = _SANDBOX_SETUPS.get(c.from_user.id)
    if s is None or s.mode != "sandbox" or setup is None or setup.get("pending_fighter") is None:
        return await c.answer("Сначала выбери бойца.", show_alert=True)
    try:
        index = int(c.data.rsplit(":", 1)[1])
        skin_name = setup["skin_options"][index]
        position = int(setup["position"])
        choice = dict(setup["pending_fighter"])
        choice["active_skin_name"] = skin_name
        sessions.add_sandbox_unit(c.from_user.id, "player", choice, position)
    except (ValueError, IndexError, KeyError) as exc:
        return await c.answer(str(exc) or "Некорректный выбор скина.", show_alert=True)
    setup["position"] = None
    setup["side"] = None
    setup["pending_fighter"] = None
    setup["skin_options"] = []
    await c.answer("Боец со скином добавлен на поле.")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data.startswith("sandbox:unit:"))
async def sandbox_unit_menu(c: CallbackQuery):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    s = sessions.get(c.from_user.id)
    if s is None or s.mode != "sandbox":
        return await c.answer("Песочница не найдена.", show_alert=True)
    try:
        unit_id = int(c.data.rsplit(":", 1)[1])
    except ValueError:
        return await c.answer("Некорректный боец.", show_alert=True)
    unit = s.battle.get_unit(unit_id)
    if unit is None or not unit.is_alive:
        return await c.answer("Боец не найден.", show_alert=True)
    side_label = "Наша команда" if unit.side == "player" else "Противник"
    menu_rows = [
        [InlineKeyboardButton(text="⚔️ Открыть действия", callback_data=f"cell:{unit.position}")],
    ]
    if unit.side == "player":
        menu_rows.append([InlineKeyboardButton(text="🎨 Сменить скин", callback_data=f"sandbox:skinmenu:{unit_id}")])
    menu_rows.extend([
        [InlineKeyboardButton(text="↔️ Переместить", callback_data=f"sandbox:move:{unit_id}")],
        [InlineKeyboardButton(text="🗑 Удалить с поля", callback_data=f"sandbox:remove:{unit_id}")],
        [InlineKeyboardButton(text="↩️ Назад к полю", callback_data="sandbox:back")],
    ])
    markup = InlineKeyboardMarkup(inline_keyboard=menu_rows)
    await c.answer()
    await _edit_message(c.message, f"{side_label}: <b>{escape(unit.fighter_name)}</b>\n🎨 Скин: {escape(unit.skin_name if unit.skin_name != 'default' else 'Стандартный образ')}\n❤️ {unit.current_health}/{unit.max_health}\n⚔️ Атака: {unit.attack}\nКлетка: {unit.position}", reply_markup=markup)


@router.callback_query(F.data.startswith("sandbox:skinmenu:"))
async def sandbox_skin_menu(c: CallbackQuery, db_pool):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    s = sessions.get(c.from_user.id)
    setup = _SANDBOX_SETUPS.get(c.from_user.id)
    try:
        unit_id = int(c.data.rsplit(":", 1)[1])
    except ValueError:
        return await c.answer("Некорректный боец.", show_alert=True)
    unit = s.battle.get_unit(unit_id) if s is not None and setup is not None else None
    if unit is None or not unit.is_alive or unit.side != "player":
        return await c.answer("Боец не найден.", show_alert=True)
    async with db_pool.acquire() as conn:
        skin_rows = await conn.fetch(
            "SELECT name FROM skins WHERE fighter_id=(SELECT fighter_id FROM fighters WHERE name=$1) AND is_default=FALSE ORDER BY skin_id",
            unit.fighter_name,
        )
    setup["skin_target_unit_id"] = unit_id
    setup["skin_options"] = ["default"] + [str(item["name"]) for item in skin_rows]
    buttons = [
        [InlineKeyboardButton(
            text=("✅ " if skin == unit.skin_name else "") + ("Стандартный образ" if skin == "default" else skin),
            callback_data=f"sandbox:skinapply:{i}",
        )]
        for i, skin in enumerate(setup["skin_options"])
    ]
    buttons.append([InlineKeyboardButton(text="↩️ К бойцу", callback_data=f"sandbox:unit:{unit_id}")])
    await c.answer()
    await _edit_message(c.message, f"Выбери образ для {unit.fighter_name}:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))


@router.callback_query(F.data.startswith("sandbox:skinapply:"))
async def sandbox_apply_skin(c: CallbackQuery, db_pool):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    s = sessions.get(c.from_user.id)
    setup = _SANDBOX_SETUPS.get(c.from_user.id)
    if s is None or s.mode != "sandbox" or setup is None:
        return await c.answer("Песочница не найдена.", show_alert=True)
    try:
        index = int(c.data.rsplit(":", 1)[1])
        skin_name = setup["skin_options"][index]
        unit_id = int(setup["skin_target_unit_id"])
        unit = s.battle.get_unit(unit_id)
        if unit is None or not unit.is_alive or unit.side != "player":
            raise ValueError("Боец не найден.")
        unit.skin_name = skin_name
        # При смене образа в уже открытом бою убираем служебные
        # визуальные эффекты базовых Честера и Вайта у их скинов.
        if skin_name != "default":
            if unit.fighter_name == "Честер":
                unit.effects.pop("chester_bells", None)
            elif unit.fighter_name == "Вайт":
                unit.effects.pop("white_clouds", None)
    except (ValueError, IndexError, KeyError, TypeError) as exc:
        return await c.answer(str(exc) or "Некорректный выбор скина.", show_alert=True)
    setup["skin_target_unit_id"] = None
    setup["skin_options"] = []
    await c.answer("Скин изменён.")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data.startswith("sandbox:move:"))
async def sandbox_move_unit(c: CallbackQuery):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    s, setup = sessions.get(c.from_user.id), _SANDBOX_SETUPS.get(c.from_user.id)
    try:
        unit_id = int(c.data.rsplit(":", 1)[1])
    except ValueError:
        return await c.answer("Некорректный боец.", show_alert=True)
    if s is None or setup is None or s.battle.get_unit(unit_id) is None:
        return await c.answer("Боец не найден.", show_alert=True)
    setup["move_unit_id"] = unit_id
    await c.answer("Выбери свободную клетку.")
    await _edit_message(c.message, "Нажми свободную клетку, чтобы переместить бойца.", reply_markup=_battle_keyboard(s))


@router.callback_query(F.data.startswith("sandbox:remove:"))
async def sandbox_remove_unit(c: CallbackQuery, db_pool):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    s = sessions.get(c.from_user.id)
    try:
        unit_id = int(c.data.rsplit(":", 1)[1])
    except ValueError:
        return await c.answer("Некорректный боец.", show_alert=True)
    if s is None or s.mode != "sandbox" or s.battle.get_unit(unit_id) is None:
        return await c.answer("Боец не найден.", show_alert=True)
    s.battle.units.pop(unit_id, None)
    s.turns.acted_unit_ids.discard(unit_id)
    s.battle.delayed_events = [e for e in s.battle.delayed_events if e.get("source_id") != unit_id and e.get("target_id") != unit_id]
    await c.answer("Удалено с поля.")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data == "sandbox:back")
async def sandbox_back_to_board(c: CallbackQuery):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    s, setup = sessions.get(c.from_user.id), _SANDBOX_SETUPS.get(c.from_user.id)
    if s is None or setup is None:
        return await c.answer("Песочница не найдена.", show_alert=True)
    setup["position"] = None
    setup["side"] = None
    setup["pending_fighter"] = None
    setup["skin_options"] = []
    setup["skin_target_unit_id"] = None
    await c.answer()
    await _edit_message(c.message, _battle_text(s) + "\n\nНажми пустую клетку, чтобы добавить участника.", reply_markup=_battle_keyboard(s))


@router.callback_query(F.data == "sandbox:chargeall")
async def sandbox_recharge_all(c: CallbackQuery, db_pool):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    s = sessions.get(c.from_user.id)
    if s is None or s.mode != "sandbox":
        return await c.answer("Активная песочница не найдена.", show_alert=True)
    s.battle.reset_team_super_charge(100)
    await c.answer("Супер заряжен на 100%.")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data == "sandbox:clear")
async def sandbox_clear_field(c: CallbackQuery, db_pool):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    s = sessions.get(c.from_user.id)
    if s is None or s.mode != "sandbox":
        return await c.answer("Активная песочница не найдена.", show_alert=True)
    s.battle.units.clear()
    s.battle.delayed_events.clear()
    s.turns.acted_unit_ids.clear()
    s.turns.current_side = "player"
    s.battle.reset_team_super_charge(100)
    setup = _SANDBOX_SETUPS.get(c.from_user.id)
    if setup:
        setup["position"] = setup["side"] = setup["move_unit_id"] = None
    await c.answer("Поле очищено.")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data.startswith("sandbox:charge:"))
async def sandbox_recharge_super(c: CallbackQuery, db_pool):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    s = sessions.get(c.from_user.id)
    if s is None or getattr(s, "mode", "") != "sandbox":
        return await c.answer("Активная песочница не найдена.", show_alert=True)
    try:
        unit_id = int(c.data.rsplit(":", 1)[1])
    except ValueError:
        return await c.answer("Некорректный боец.", show_alert=True)
    unit = s.battle.get_unit(unit_id)
    if unit is None or unit.side != "player" or not unit.is_alive:
        return await c.answer("Боец не найден.", show_alert=True)
    s.battle.reset_team_super_charge(100)
    await c.answer("Супер снова заряжен на 100%.")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data.startswith("sandbox:moths:"))
async def sandbox_add_moths(c: CallbackQuery, db_pool):
    if c.from_user.id not in _TEST_ADMIN_IDS:
        return await c.answer("Эта команда недоступна.", show_alert=True)
    s = sessions.get(c.from_user.id)
    if s is None or getattr(s, "mode", "") != "sandbox":
        return await c.answer("Активная песочница не найдена.", show_alert=True)
    try:
        unit_id = int(c.data.rsplit(":", 1)[1])
    except ValueError:
        return await c.answer("Некорректный боец.", show_alert=True)
    unit = s.battle.get_unit(unit_id)
    if unit is None or unit.fighter_name != "Винс":
        return await c.answer("Это управление доступно только Винсу.", show_alert=True)
    moths = unit.effects.get("vince_moths")
    if moths is None:
        return await c.answer("Шкала мотыльков не найдена.", show_alert=True)
    moths.power += 5
    await c.answer(f"У Винса теперь {moths.power} мотыльков.")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.message(Command("testmax"))
async def test_max_progress_command(message: Message, db_pool):
    """Выдаёт тестовый баланс и открывает кампанию только тестовому администратору."""
    if message.from_user.id not in _TEST_ADMIN_IDS:
        return await message.answer("Эта команда недоступна.")

    user_id = message.from_user.id
    player = await get_player(db_pool, user_id)
    if player is None:
        return await message.answer("Сначала зарегистрируйся через /start.")

    # Значение ниже максимума PostgreSQL INTEGER; повторный вызов не суммирует баланс.
    test_balance = 1_000_000_000
    try:
        async with db_pool.acquire() as conn:
            async with conn.transaction():
                balances = await conn.fetchrow(
                    """
                    UPDATE players
                    SET coins = $2, gems = $2, campaign_level = 26, updated_at = NOW()
                    WHERE user_id = $1
                    RETURNING coins, gems, campaign_level
                    """,
                    user_id, test_balance,
                )
                if balances is None:
                    return await message.answer("Профиль не найден. Отправь /start.")

                for currency in ("coins", "gems"):
                    await conn.execute(
                        """
                        INSERT INTO currency_transactions
                            (user_id, currency, operation, amount, balance_after, reason)
                        VALUES ($1, $2, 'credit', $3, $3, 'Тестовая команда /testmax')
                        """,
                        user_id, currency, test_balance,
                    )
                await conn.execute(
                    """
                    INSERT INTO player_skins(user_id, skin_id)
                    SELECT $1, s.skin_id
                    FROM skins s
                    JOIN fighters f ON f.fighter_id = s.fighter_id
                    WHERE (f.name, s.name) IN (
                        ('Шелли', 'Звёздная Шелли'),
                        ('Эль Примо', 'Эль Рудо Примо'),
                        ('Поко', 'Поко Старр')
                    )
                    ON CONFLICT (user_id, skin_id) DO NOTHING
                    """,
                    user_id,
                )

        await message.answer(
            "Тестовый прогресс активирован!\n"
            f"🪙 Монеты: {balances['coins']}\n"
            f"💎 Гемы: {balances['gems']}\n"
            "🔓 Кампания: открыты все 25 уровней.\n"
            "🌟 Тестовые PvP-скины Звёздная Шелли, Эль Рудо Примо и Поко Старр добавлены в коллекцию.\n\n"
            "Бойцы и экипировка автоматически не выдавались."
        )
    except Exception:
        logger.exception("Не удалось выполнить /testmax для тестового аккаунта")
        await message.answer("Не удалось включить тестовый прогресс. Проверь журнал запуска.")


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

@router.message(Command("reset_progress"))
async def reset_progress_command(message: Message):
    user_id = message.from_user.id
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="🗑 Да, полностью сбросить",
            callback_data=f"reset_progress:confirm:{user_id}",
        )],
        [InlineKeyboardButton(
            text="Отмена",
            callback_data=f"reset_progress:cancel:{user_id}",
        )],
    ])
    await message.answer(
        "⚠️ ПОЛНЫЙ СБРОС ПРОГРЕССА\n\n"
        "Будут удалены бойцы (кроме стартовой Шелли), команда, экипировка, "
        "инвентарь, награды, валюта, кампания и текущее обучение.\n\n"
        "После сброса ты начнёшь игру заново: 100 монет, 10 гемов, Шелли "
        "и обучение с самого начала. Это действие нельзя отменить.\n\n"
        "Подтверди сброс:",
        reply_markup=keyboard,
    )


@router.callback_query(F.data.startswith("reset_progress:"))
async def reset_progress_callback(c: CallbackQuery, db_pool):
    try:
        _, action, owner_id = c.data.split(":", 2)
        owner_id = int(owner_id)
    except (ValueError, TypeError):
        return await c.answer("Некорректный запрос.", show_alert=True)

    if c.from_user.id != owner_id:
        return await c.answer("Эта кнопка предназначена не тебе.", show_alert=True)

    if action == "cancel":
        await c.answer("Сброс отменён.")
        return await c.message.edit_text("Сброс прогресса отменён.")

    if action != "confirm":
        return await c.answer("Неизвестное действие.", show_alert=True)

    try:
        await reset_player_progress(db_pool, owner_id)
    except Exception as e:
        await c.answer("Не удалось выполнить сброс.", show_alert=True)
        await c.message.answer(f"Ошибка сброса: {e}")
        return

    # Удаляем сессию из оперативной памяти, если она была загружена.
    try:
        sessions.remove(owner_id)
    except (KeyError, ValueError):
        pass

    await c.answer("Прогресс полностью сброшен!")
    await c.message.edit_text(
        "✅ Прогресс сброшен.\n\n"
        "Отправь /start, чтобы начать Brawl Fights заново."
    )


@router.message(Command("help"))
async def help_handler(message:Message):
    await message.answer(
        "Brawl Fights — пошаговая тактическая RPG. Выбирай бойца, затем действие.\n\n"
        "/start — главное меню\n"
        "/cancel_battle — отменить незавершённый бой без сброса прогресса"
    )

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
    trophies = int(p.get("trophies", 0))
    league = get_league(trophies)
    league_key = {"Бронза": "league_bronze", "Серебро": "league_silver",
                  "Золото": "league_gold", "Алмаз": "league_diamond"}[league["name"]]
    await message.answer(
        f"{emoji('inventory', '👤')} <b>ПРОФИЛЬ</b>\nИмя: {p['display_name']}\nID: {p['user_id']}\n\n"
        f"{emoji('coins', '🪙')} Монеты: {p['coins']}\n{emoji('gems', '💎')} Гемы: {p['gems']}\n"
        f"{emoji('campaign', '🏆')} Следующий уровень кампании: {min(p['campaign_level'],25)}\n\n"
        f"{emoji('trophy', '🏆')} Трофеи PvP: <b>{trophies}/500</b>\n"
        f"{emoji(league_key, '🥉')} Лига: <b>{league['name']}</b>\n"
        f"⚔️ Победы: {p.get('pvp_wins', 0)} · Поражения: {p.get('pvp_losses', 0)}",
        parse_mode="HTML",
    )


def _trophy_reward_label(kind, value):
    if kind == "coins":
        return f"{emoji('coins', '🪙')} {value} монет"
    if kind == "gems":
        return f"{emoji('gems', '💎')} {value} гемов"
    if kind == "starr_drops":
        return f"{emoji('starr_drop', '🎁')} {value} старр-дроп(ов)"
    if kind == "fighter":
        return f"{fighter_emoji(value, '⚔️')} Боец «{value}»"
    if kind == "skin":
        return f"{fighter_emoji('', '🎨', value)} Скин «{value}»"
    return f"🎁 {value}"


async def _show_trophy_road(target, db_pool, user_id: int, edit: bool = False):
    state = await get_trophy_state(db_pool, user_id)
    trophies = state["trophies"]
    league = get_league(trophies)
    lower = int(league["minimum"])
    upper = int(league["maximum"])
    progress = 10 if upper == lower else max(0, min(10, round((trophies - lower) / (upper - lower) * 10)))
    bar = emoji("trophy", "🏆") * progress + "▫️" * (10 - progress)
    league_key = {"Бронза": "league_bronze", "Серебро": "league_silver",
                  "Золото": "league_gold", "Алмаз": "league_diamond"}[league["name"]]
    lines = [
        f"{emoji('trophy', '🏆')} <b>ДОРОЖКА ТРОФЕЕВ</b>",
        f"{emoji(league_key, '🥉')} Лига: <b>{league['name']}</b>",
        f"{emoji('trophy', '🏆')} <b>{trophies}/500</b>",
        f"<code>{bar}</code>",
        f"Победы: {state['wins']} · Поражения: {state['losses']}",
        "",
        "<b>Награды:</b>",
    ]
    rows = []
    for milestone, kind, value in TROPHY_REWARDS:
        label = _trophy_reward_label(kind, value)
        if milestone in state["claimed"]:
            mark = emoji("claimed", "✅")
            lines.append(f"{mark} <b>{milestone}</b> — {label}")
        elif trophies >= milestone:
            lines.append(f"🟢 <b>{milestone}</b> — {label} · доступно")
            rows.append([InlineKeyboardButton(
                text=f"Забрать награду · {milestone}",
                icon_custom_emoji_id=EMOJI_IDS.get("trophy"),
                callback_data=f"trophy:claim:{milestone}",
            )])
        else:
            lines.append(f"▫️ <b>{milestone}</b> — {label}")
    if trophies >= 500:
        lines.extend(["", "🏁 Максимум достигнут: выше 500 трофеев пока нельзя."])
    else:
        lines.extend(["", "Награды можно забирать после достижения нужного рубежа."])
    markup = InlineKeyboardMarkup(inline_keyboard=rows) if rows else None
    content = "\n".join(lines)
    if edit:
        await _edit_message(target, content, reply_markup=markup)
    else:
        await target.answer(content, reply_markup=markup, parse_mode="HTML")


@router.message(F.text=="Трофеи")
async def trophy_road_screen(message: Message, db_pool):
    await _show_trophy_road(message, db_pool, message.from_user.id)


@router.callback_query(F.data.startswith("trophy:claim:"))
async def trophy_claim_callback(c: CallbackQuery, db_pool):
    try:
        milestone = int(c.data.rsplit(":", 1)[1])
        reward = await claim_trophy_reward(db_pool, c.from_user.id, milestone)
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    label = _trophy_reward_label(reward["kind"], reward["value"])
    await c.answer(f"Награда за {milestone} трофеев получена!")
    await _show_trophy_road(c.message, db_pool, c.from_user.id, edit=True)
    await c.message.answer(f"🎉 Получено: {label}", parse_mode="HTML")


@router.message(F.text=="Кампания")
async def campaign(message:Message,db_pool):
    p=await get_player(db_pool,message.from_user.id)
    if not p: return await message.answer("Сначала отправь /start.")
    await message.answer(f"КАМПАНИЯ\nОткрыто до уровня {min(p['campaign_level'],25)}. Выбери испытание:",reply_markup=campaign_keyboard(min(p['campaign_level'],26)))

@router.callback_query(F.data == "roborrubka:locked")
async def roborrubka_locked(c: CallbackQuery):
    await c.answer("Роборубка откроется после победы на 25-м уровне.", show_alert=True)

@router.callback_query(F.data == "roborrubka:start")
async def roborrubka_start_not_ready(c: CallbackQuery, db_pool):
    if pvp_runtime.is_busy(c.from_user.id):
        return await c.answer("Сначала выйди из поиска или заверши PvP-матч.", show_alert=True)
    player = await get_player(db_pool, c.from_user.id)
    if not player or int(player["campaign_level"]) < 26:
        return await c.answer("Сначала пройди 25-й уровень кампании.", show_alert=True)
    active_session = await _get_or_restore_session(c.from_user.id, db_pool)
    if active_session is not None:
        return await c.answer("Сначала заверши или отмени текущий бой.", show_alert=True)
    fighters = list(await get_team_battle_stats(db_pool, c.from_user.id))
    if not fighters:
        return await c.answer("Сначала собери команду из бойцов.", show_alert=True)
    try:
        s = sessions.create_roborrubka(c.from_user.id, fighters)
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Роборубка началась!")
    await save_active_battle(db_pool, c.from_user.id, 25, sessions.export(c.from_user.id))
    await c.message.answer(
        "🤖 РОБОРУБКА\n\nБесконечный режим! На поле уже три случайных робота. "
        "Новые роботы появляются каждые 4 твоих командных хода. За каждые 3 победы выдаётся Starr Drop. "
        "После каждой пятой победы появляется робот-босс.\n\n" + _battle_text(s) + "\n\nТвой ход:",
        reply_markup=_fighters_keyboard(s),
        parse_mode="HTML",
    )

@router.callback_query(F.data=="locked")
async def locked(c:CallbackQuery):
    await c.answer("Сначала пройди предыдущие уровни.",show_alert=True)

@router.callback_query(F.data.startswith("level:"))
async def start_level(c:CallbackQuery,db_pool):
    if pvp_runtime.is_busy(c.from_user.id):
        return await c.answer("Сначала выйди из поиска или заверши PvP-матч.", show_alert=True)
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
    fighters=list(await get_team_battle_stats(db_pool,c.from_user.id))
    if not fighters: return await c.answer("У тебя нет бойцов.",show_alert=True)
    # На 15-м уровне Пайпер временно присоединяется к отряду ДО боя.
    # Это гостевой боец только для этой битвы: в player_fighters/team_slots
    # она не записывается до победы над боссом (награда выдаётся ниже).
    if level == 15 and not any(f["name"] == "Пайпер" for f in fighters):
        async with db_pool.acquire() as conn:
            trial_piper = await conn.fetchrow(
                """SELECT name, base_health, base_attack,
                          'default'::text AS active_skin_name,
                          0::integer AS weapon_damage_bonus,
                          '[]'::jsonb AS equipment_effects
                   FROM fighters WHERE name='Пайпер'"""
            )
        if trial_piper is None:
            return await c.answer("Не удалось подготовить Пайпер для этого боя.", show_alert=True)
        fighters.append(dict(trial_piper))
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

def _unit_button_emoji_key(unit, battle=None):
    """Premium Emoji активного скина/бойца с учётом головы Тика."""
    if unit.fighter_name == "Голова Тика":
        # Голова наследует оформление Тика, который её призвал.
        if battle is not None:
            event = next(
                (
                    event for event in battle.delayed_events
                    if event.get("kind") == "tick_head"
                    and event.get("summon_id") == unit.unit_id
                ),
                None,
            )
            source = battle.get_unit(int(event["source_id"])) if event else None
            if source is not None:
                return SKIN_EMOJI.get(source.skin_name or "") or FIGHTER_EMOJI.get("Тик")
        return FIGHTER_EMOJI.get("Тик")

    if unit.fighter_name == "Тик" and battle is not None:
        head_is_alive = any(
            event.get("kind") == "tick_head"
            and event.get("source_id") == unit.unit_id
            and (head := battle.get_unit(int(event.get("summon_id", 0)))) is not None
            and head.is_alive
            for event in battle.delayed_events
        )
        if head_is_alive:
            return "tick_headless"

    return SKIN_EMOJI.get(unit.skin_name or "") or FIGHTER_EMOJI.get(unit.fighter_name)


def _unit_button_emoji(unit, battle=None):
    """Unicode fallback для клиентов/ботов без поддержки custom emoji в кнопках."""
    fallback = {
        "Шелли": "🔫", "Пайпер": "🎯", "Поко": "🎸", "Мортис": "🦇",
        "Ева": "🥚", "Фрэнк": "🔨", "Динамайк": "💣", "Тик": "🤖",
        "Голова Тика": "🤖", "Ель Примо": "💪", "Эль Примо": "💪",
        "Робот-боксёр": "🥊", "Робот-боксёр 2": "🥊", "Робот в мусорке": "🥊",
        "Робот-стрелок": "🤖", "Робот-стрелок 2": "🤖", "Робот-собачка": "🐶",
        "Робот-босс": "☠️", "Кайдзю": "🦖", "Робот-пирог": "🥧",
        "Робот из прошлого": "🦾",
    }
    return fallback.get(unit.fighter_name, "👤")


def _unit_button_custom_emoji_id(unit, battle=None):
    """ID Premium Emoji активного скина или оригинального пина бойца."""
    emoji_key = _unit_button_emoji_key(unit, battle)
    return EMOJI_IDS.get(emoji_key) if emoji_key else None


def _battle_grid_keyboard(s, placement=False):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    cells = {}
    for unit in s.battle.get_alive_units():
        for position in unit.occupied_positions:
            cells[position] = unit
    rows = []
    selected_id = getattr(s, "selected_placement_unit", None) if placement else None
    sandbox = getattr(s, "mode", "") == "sandbox"
    for row in range(5):
        buttons = []
        for col in range(5):
            pos = row * 5 + col + 1
            unit = cells.get(pos)
            if sandbox:
                label = _unit_button_emoji(unit, s.battle) if unit is not None else "＋"
                callback = f"sandbox:unit:{unit.unit_id}" if unit is not None else f"sandbox:cell:{pos}"
                custom_emoji_id = _unit_button_custom_emoji_id(unit, s.battle) if unit is not None else None
                if custom_emoji_id:
                    buttons.append(InlineKeyboardButton(text="ㅤ", icon_custom_emoji_id=custom_emoji_id, callback_data=callback))
                else:
                    buttons.append(InlineKeyboardButton(text=label, callback_data=callback))
                continue
            if placement and selected_id is not None:
                if unit is not None and unit.unit_id == selected_id:
                    label, callback = "📍", f"place:{selected_id}"
                elif row >= 3 and unit is None:
                    label, callback = "ㅤ", f"placecell:{selected_id}:{pos}"
                elif unit is not None and unit.side == "player":
                    label, callback = _unit_button_emoji(unit, s.battle), f"place:{unit.unit_id}"
                elif unit is not None:
                    label, callback = _unit_button_emoji(unit, s.battle), f"cell:{pos}"
                else:
                    label, callback = "ㅤ", "noop"
            elif placement:
                if unit is not None and unit.side == "player":
                    label, callback = _unit_button_emoji(unit, s.battle), f"place:{unit.unit_id}"
                elif unit is not None:
                    label, callback = _unit_button_emoji(unit, s.battle), f"cell:{pos}"
                else:
                    label, callback = "ㅤ", "noop"
            elif unit is not None:
                label, callback = _unit_button_emoji(unit, s.battle), f"cell:{pos}"
            else:
                label, callback = "ㅤ", "noop"
            custom_emoji_id = _unit_button_custom_emoji_id(unit, s.battle) if unit is not None and label == _unit_button_emoji(unit, s.battle) else None
            if custom_emoji_id:
                buttons.append(InlineKeyboardButton(text="ㅤ", icon_custom_emoji_id=custom_emoji_id, callback_data=callback))
            else:
                buttons.append(InlineKeyboardButton(text=label, callback_data=callback))
        rows.append(buttons)
    if sandbox:
        rows.append([InlineKeyboardButton(text="📖 Журнал", callback_data="journal")])
        rows.append([InlineKeyboardButton(text="⚡ Зарядить супер на 100%", callback_data="sandbox:chargeall")])
        rows.append([InlineKeyboardButton(text="🧹 Очистить поле", callback_data="sandbox:clear")])
        rows.append([InlineKeyboardButton(text="🚪 Закрыть песочницу", callback_data="battlecancel")])
    elif placement:
        rows.append([InlineKeyboardButton(text="✅ Подтвердить", callback_data="placeconfirm")])
    else:
        rows.append([InlineKeyboardButton(text="📖 Журнал", callback_data="journal")])
        rows.append([InlineKeyboardButton(text="⏭ Закончить ход", callback_data="endturn")])
        rows.append([InlineKeyboardButton(text="🏳️ Окончить бой", callback_data="finishbattle")])
        rows.append([InlineKeyboardButton(text="🚪 Отменить бой", callback_data="battlecancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _placement_keyboard(s):
    return _battle_grid_keyboard(s, placement=True)


def _battle_keyboard(s):
    return _battle_grid_keyboard(s, placement=False)

@router.callback_query(F.data.startswith("place:"))
async def select_placement_unit(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s or s.placement_complete:
        return await c.answer("Этап расстановки уже завершён.", show_alert=True)
    uid = int(c.data.split(":", 1)[1])
    unit = s.battle.get_unit(uid)
    if unit is None or unit.side != "player" or not unit.is_alive:
        return await c.answer("Боец не найден.", show_alert=True)
    s.selected_placement_unit = uid
    await save_active_battle(db_pool, c.from_user.id, s.level, sessions.export(c.from_user.id))
    await c.answer()
    await _edit_message(
        c.message,
        f"Выбери клетку для {unit.fighter_name}:",
        reply_markup=_placement_keyboard(s),
    )

@router.callback_query(F.data.startswith("placecell:"))
async def move_placement_unit(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s or s.placement_complete:
        return await c.answer("Расстановка уже завершена.", show_alert=True)
    _, uid, pos = c.data.split(":")
    uid, pos = int(uid), int(pos)
    unit = s.battle.get_unit(uid)
    if s.selected_placement_unit != uid or unit is None:
        return await c.answer("Сначала выбери бойца.", show_alert=True)
    if pos not in s.battle.PLAYER_POSITIONS or s.battle.get_unit_at(pos) not in (None, unit):
        return await c.answer("Эта клетка занята или недоступна.", show_alert=True)
    if not s.battle.move_unit(uid, pos):
        return await c.answer("Не удалось переместить бойца.", show_alert=True)
    s.selected_placement_unit = None
    await save_active_battle(db_pool, c.from_user.id, s.level, sessions.export(c.from_user.id))
    await c.answer("Позиция установлена.")
    await _edit_message(
        c.message,
        _placement_text(s) + "\n\nМожешь переставить других бойцов или нажать «Готово».",
        reply_markup=_placement_keyboard(s),
    )

@router.callback_query(F.data == "placeback")
async def placement_back(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    s.selected_placement_unit = None
    await c.answer()
    await _edit_message(c.message, _placement_text(s), reply_markup=_placement_keyboard(s))

@router.callback_query(F.data.in_({"placeconfirm", "placement_confirm", "ready"}))
async def confirm_placement(c: CallbackQuery, db_pool):
    """Надёжно завершает расстановку и открывает экран боя.

    Callback подтверждается Telegram сразу, до любых запросов к БД.
    Даже если сохранение снимка или редактирование старого сообщения
    завершится ошибкой, игрок получает экран боя, а ошибка попадает в лог.
    Повторный клик безопасен и не сбрасывает уже сделанные действия.
    """
    import logging
    logger = logging.getLogger(__name__)

    # Важно: Telegram ждёт answerCallbackQuery. Раньше он вызывался ПОСЛЕ
    # обращения к БД, из-за чего при зависшем/ошибочном запросе кнопка
    # визуально "ничего не делала".
    try:
        await c.answer("Запускаю бой…")
    except Exception:
        logger.exception("Не удалось подтвердить callback расстановки")

    try:
        s = await _get_or_restore_session(c.from_user.id, db_pool)
    except Exception:
        logger.exception("Ошибка загрузки боя при подтверждении расстановки user_id=%s", c.from_user.id)
        await c.bot.send_message(
            c.from_user.id,
            "Не удалось загрузить текущий бой. Прогресс не сброшен. "
            "Попробуй ещё раз или используй /cancel_battle для отмены боя."
        )
        return

    if not s:
        await c.bot.send_message(
            c.from_user.id,
            "Активный бой не найден. Прогресс кампании сохранён. "
            "Открой кампанию и запусти уровень заново."
        )
        return

    try:
        if not s.placement_complete:
            s.confirm_placement()

        # Защитная нормализация фазы. После расстановки первым всегда ходит игрок.
        s.placement_complete = True
        s.selected_placement_unit = None
        s.turns.current_side = "player"
        s.turns.acted_unit_ids.clear()

        pending = s.turns.get_pending_units()
        if not pending:
            # Восстанавливаем список действий из живых не-призванных бойцов.
            # Если список всё равно пуст, не показываем ложный экран боя.
            live_players = [
                u for u in s.battle.get_alive_units("player")
                if not getattr(u, "is_summon", False)
            ]
            if live_players:
                s.turns.acted_unit_ids = set()
                pending = s.turns.get_pending_units()

        if not pending:
            raise RuntimeError(
                "После подтверждения расстановки нет доступных бойцов: "
                f"alive_players={len(s.battle.get_alive_units('player'))}, "
                f"battle_finished={s.battle.is_finished}, "
                f"current_side={s.turns.current_side}"
            )

        battle_text = _battle_text(s) + "\n\nВыбери бойца для действия:"
        keyboard = _fighters_keyboard(s)

    except Exception as exc:
        logger.exception("Ошибка подготовки экрана боя user_id=%s", c.from_user.id)
        await c.bot.send_message(
            c.from_user.id,
            "Не удалось подготовить экран боя. Сама расстановка сохранена в памяти. "
            f"Причина: {str(exc)[:300]}"
        )
        return

    # Снимок сохраняем, но ошибка БД не должна блокировать начало боя.
    try:
        await save_active_battle(
            db_pool, c.from_user.id, s.level, sessions.export(c.from_user.id)
        )
    except Exception:
        logger.exception("Не удалось сохранить бой после расстановки user_id=%s", c.from_user.id)
        try:
            await c.bot.send_message(
                c.from_user.id,
                "⚠️ Бой запускается, но не удалось сохранить его снимок в базе. "
                "Не перезапускай бота до устранения ошибки."
            )
        except Exception:
            logger.exception("Не удалось отправить предупреждение о сохранении боя")

    # Старая клавиатура расстановки отключается только как дополнительная мера.
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        logger.debug("Не удалось убрать старую клавиатуру расстановки", exc_info=True)

    # Отдельное сообщение гарантирует, что экран с боевыми действиями будет виден.
    try:
        await c.bot.send_message(c.from_user.id, battle_text, reply_markup=keyboard, parse_mode="HTML")
    except Exception:
        logger.exception("Не удалось отправить экран боя через bot.send_message")
        try:
            await c.message.answer(battle_text, reply_markup=keyboard, parse_mode="HTML")
        except Exception:
            logger.exception("Не удалось отправить экран боя через message.answer")
            raise


def _fighters_keyboard(s):
    if not s.placement_complete:
        return _placement_keyboard(s)
    return _battle_keyboard(s)


def _fighter_action_keyboard(s, unit):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    from game.character_info import SKIN_ABILITIES, PLAYER_ABILITIES
    skin_actions = SKIN_ABILITIES.get(unit.skin_name, {})
    base_actions = PLAYER_ABILITIES.get(unit.fighter_name, {})
    attack_label = skin_actions.get("attack_name", base_actions.get("attack_name", "Атака"))
    defense_label = skin_actions.get("defense_name", base_actions.get("defense_name", "Защитная способность"))
    skin_suffix = f" · {unit.skin_name}" if unit.skin_name != "default" else ""
    rows = [[InlineKeyboardButton(
        text=f"A: {attack_label}{skin_suffix}",
        icon_custom_emoji_id=EMOJI_IDS.get("attack"),
        callback_data=f"attack:{unit.unit_id}",
    )]]
    if s.level >= 2:
        rows.append([InlineKeyboardButton(
            text=f"Z: {defense_label}{skin_suffix}",
            icon_custom_emoji_id=EMOJI_IDS.get("defense_ability"),
            callback_data=f"defend:{unit.unit_id}",
        )])
    if s.level >= 3:
        super_names = {
            "Шелли": "Суперобстрел", "Эль Примо": "Могучий локоть",
            "Пайпер": "Мерри Поппинс", "Поко": "Музыкальный аккорд",
            "Динамайк": "Большой взрыв", "Мортис": "Порождение ночи",
            "Ева": "В атаку, дети!", "Фрэнк": "Гроссмейстерский удар",
            "Тик": "Головоломка", "Байрон":"Микстура", "Лу":"М-м-мороз", "Наджия":"Змеетресение", "Винс":"Мои маленькие друзья", "Спайк":"Пол — это кактус!", "Вольт":"Суперпрыжок", "Честер":"Что в коробке?", "Вайт":"Как в тумане", "Айси":"Снежная турель", "Скай":"Каток",
        }
        super_id = {
            "Шелли": "shelly_super", "Эль Примо": "el_primo_super",
            "Пайпер": "piper_super", "Поко": "poco_super",
            "Динамайк": "dynamike_super", "Мортис": "mortis_super",
            "Ева": "eve_super", "Фрэнк": "frank_super", "Тик": "tick_super", "Байрон":"byron_super", "Лу":"lou_super", "Наджия":"nadjiya_super", "Винс":"vince_super", "Спайк":"spike_super", "Вольт":"volt_super", "Честер":"chester_super", "Вайт":"white_super", "Айси":"icy_super", "Скай":"sky_super",
        }.get(unit.fighter_name)
        vince_ready = unit.fighter_name != "Винс" or (unit.effects.get("vince_moths") is not None and unit.effects["vince_moths"].power >= 5)
        if super_id and super_id in s.executor.ability_handlers and vince_ready:
            rows.append([InlineKeyboardButton(
                text=f"S: {super_names.get(unit.fighter_name, 'Супер')} ({s.battle.get_team_super_charge()}%)",
                icon_custom_emoji_id=EMOJI_IDS.get("super"),
                callback_data=f"super:{unit.unit_id}",
            )])
    if getattr(s, "mode", "") == "sandbox":
        rows.append([InlineKeyboardButton(text="⚡ Зарядить супер до 100%", callback_data=f"sandbox:charge:{unit.unit_id}")])
        if unit.fighter_name == "Винс":
            rows.append([InlineKeyboardButton(text="🦋 Добавить 5 мотыльков", callback_data=f"sandbox:moths:{unit.unit_id}")])
    rows.append([InlineKeyboardButton(text="⏭ Закончить ход", callback_data="endturn")])
    rows.append([InlineKeyboardButton(text="ℹ️ Инфо", callback_data="info")])
    rows.append([InlineKeyboardButton(text="↩️ Назад к бойцам", callback_data="battleback")])
    rows.append([InlineKeyboardButton(text="🚪 Отменить бой", callback_data="battlecancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _ally_targets_keyboard(s, actor):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    rows = [[InlineKeyboardButton(text=f"{u.fighter_name} · {u.current_health}/{u.max_health} HP", callback_data=f"dtarget:{actor.unit_id}:{u.unit_id}")]
            for u in s.battle.get_alive_units(actor.side)]
    rows.append([InlineKeyboardButton(text="↩️ Назад к действиям", callback_data=f"actionback:{actor.unit_id}")])
    rows.append([InlineKeyboardButton(text="🚪 Отменить бой", callback_data="battlecancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _info_keyboard(s):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    rows = []
    for side, label in (("player", "🟦"), ("enemy", "🔴")):
        for u in s.battle.get_alive_units(side):
            rows.append([InlineKeyboardButton(text=f"{label} {u.fighter_name} · {u.current_health}/{u.max_health} HP", callback_data=f"info:{u.unit_id}")])
    rows.append([InlineKeyboardButton(text="↩️ Назад к бою", callback_data="battleback")])
    rows.append([InlineKeyboardButton(text="🚪 Отменить бой", callback_data="battlecancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _unit_position_label(unit):
    """Координаты верхней левой клетки бойца в поле 5×5."""
    positions = sorted(getattr(unit, "occupied_positions", ()) or ())
    if not positions:
        return ""
    position = int(positions[0])
    row = (position - 1) // 5 + 1
    column = (position - 1) % 5 + 1
    return f" ({row} р./{column} кл.)"


def _info_text(s, unit):
    from game.character_info import ability_lines
    from game.charge_status import get_charge_statuses
    side_icon = emoji("health", "❤️")
    portrait = fighter_emoji(unit.fighter_name, "👤", unit.skin_name)
    lines = [
        f"{portrait} <b>{unit.fighter_name}</b>{_unit_position_label(unit)}",
        f"{'🟦' if unit.side == 'player' else '🔴'} {'Твоя команда' if unit.side == 'player' else 'Противники'}",
        f"{side_icon} {unit.current_health}/{unit.max_health}",
    ]
    lines.extend(ability_lines(
        unit.fighter_name, unit.attack, unit.attack_hits,
        enemy=(unit.side == "enemy"), skin_name=unit.skin_name,
    ))
    if unit.fighter_name == "Робот из прошлого" and unit.side == "enemy":
        lines.append(f"Текущий накопленный урон: {unit.past_robot_damage}")
    if unit.fighter_name == "Робот из прошлого" and unit.unit_id in s.battle.special_turn_limits:
        lines.append(f"Особое правило уровня: исчезает через ограниченное число ходов (лимит: {s.battle.special_turn_limits[unit.unit_id]}).")
    if unit.damage_bonus:
        lines.append(f"Бонус экипировки к урону: +{unit.damage_bonus}")
    if unit.side == "player":
        lines.append(f"Общий заряд суперспособности команды: {s.battle.get_team_super_charge()}%")
    lines.extend(get_charge_statuses(s.battle, unit))
    if unit.effects:
        from game.effect_display import format_effect_status
        lines.append("ЭФФЕКТЫ:")
        effect_names = {
            "percent_shield": "Снижение входящего урона",
            "flat_shield": "Поглощающий щит",
            "damage_intercept": "Перенаправление урона на защитника",
            "damage_vampirism": "Вампиризм",
            "venom_guard": "Ядовитая защита",
            "damage_reflect": "Отражение урона",
            "negative_immunity": "Иммунитет к отрицательным эффектам",
            "weakness": "Снижение атаки",
            "damage_boost": "Усиление урона",
            "damage_taken_up": "Уязвимость к урону",
            "dodge_chance": "Шанс уклонения",
            "interference": "Помехи",
            "silence": "Запрет суперспособности",
            "skin_charge_dynamike": "Зарядка магической защиты",
            "poison": "Яд",
            "stun": "Оглушение", "byron_poison":"Ядовитый токсин", "nadjiya_poison":"Змеиный яд", "chester_poison":"Яд Честера", "freeze_points":"Заморозка", "vince_mark":"Метка Винса", "vince_moths":"Мотыльки", "volt_level":"Уровень Вольта", "white_clouds":"Облака", "chester_bells":"Бубенцы", "icy_shield":"Поглощающий щит Айси", "chester_flat_damage":"Бонус Честера", "byron_heal":"Исцеление Байрона", "white_regen":"Исцеление Вайта",
        }
        for effect in unit.effects.values():
            if effect.name == "skin_charge_dynamike":
                continue  # уже показано отдельной строкой как зарядка Z
            duration_unit = "раунд." if effect.round_based else "ход."
            if effect.name == "damage_boost":
                detail = f"+{effect.power}% к урону"
            elif effect.name == "weakness":
                detail = f"−{effect.power}% к наносимому урону"
            elif effect.name == "dodge_chance":
                detail = f"{effect.power}% шанс промаха атакующего"
            elif effect.name == "interference":
                detail = f"{effect.power}% шанс отмены атаки"
            elif effect.name == "damage_taken_up":
                detail = f"+{effect.power}% входящего урона"
            else:
                detail = f"сила {effect.power}"
            stun_remaining = effect.duration - 1 if effect.name == "stun" and unit.side == s.turns.current_side else None
            status_label = format_effect_status(effect, duration_override=stun_remaining)
            if status_label:
                lines.append(f"• {status_label}")
            else:
                lines.append(f"• {effect_names.get(effect.name, effect.name)}: {detail} · {effect.duration} {duration_unit}")
    return "\n".join(lines)

def _battle_text(s):
    from game.charge_status import get_charge_statuses
    from game.effect_display import format_effect_status
    b=s.battle
    current_side = "игрока" if s.turns.current_side == "player" else "противников"
    if getattr(s, "mode", "campaign") == "roborrubka":
        lines=[f"{emoji('robot_boss', '🤖')} <b>РОБОРУБКА</b> · Раунд {s.turns.round_number}",
               f"Побеждено роботов: {sum(1 for u in b.units.values() if u.side == 'enemy' and not u.is_alive and not u.is_summon and u.fighter_name != 'Робот-босс')}",
               f"Командных ходов: {s.roborrubka_turns}", f"Ход: {current_side}", "", "Поле боя отображается на кнопках ниже."]
        if not b.get_alive_units("enemy"):
            lines.append("\nВолна очищена. Нажми «Закончить ход»: новые роботы появляются каждые 4 командных хода.")
    elif getattr(s, "mode", "campaign") == "sandbox":
        lines=[f"🧪 <b>ПЕСОЧНИЦА</b> · Раунд {s.turns.round_number}", f"Ход: {current_side}", "", "Поле боя отображается на кнопках ниже."]
    else:
        lines=[f"{emoji('attack', '⚔️')} <b>УРОВЕНЬ {s.level}</b> · Раунд {s.turns.round_number}", f"Ход: {current_side}", "", "Поле боя отображается на кнопках ниже."]
    last = s.last_action
    if last:
        actor = b.get_unit(int(last.get("unit_id", 0)))
        actor_name = actor.fighter_name if actor else "Боец"
        kind = last.get("kind")
        if last.get("skipped"):
            action_text = "пропустил действие" if kind != "wait" else "не смог выполнить действие"
        elif kind == "attack":
            action_text = "совершил атаку"
        elif kind == "charge":
            charge_name = last.get("charge_name") or "атаки"
            charge_total = int(last.get("charge_total", 2) or 2)
            if last.get("charge_continuation"):
                action_text = f"{ 'пропустил ход зарядки' if last.get('skipped') else 'продолжил зарядку' } {charge_name} ({charge_total} хода)"
            else:
                action_text = f"начал зарядку {charge_name} ({charge_total} хода)"
        elif kind == "ability":
            action_text = "применил способность"
        elif kind == "heal":
            action_text = "восстановил здоровье союзнику"
        elif kind == "defend":
            action_text = "применил защиту"
        elif kind == "defensive":
            action_text = last.get("description") or "применил защитную способность"
        else:
            action_text = "совершил действие"
        has_description = bool(last.get("description"))
        if has_description and kind not in {"defensive"}:
            action_text += " · " + str(last["description"])
        targets = [
            b.get_unit(int(target_id)).fighter_name
            for target_id in last.get("affected_target_ids", [])
            if b.get_unit(int(target_id)) is not None
        ]
        if targets and not has_description:
            action_text += " → " + ", ".join(targets)
        damage = int(last.get("damage", 0) or 0)
        if not has_description:
            if damage > 0:
                action_text += f" · урон {damage}"
            elif damage < 0:
                action_text += f" · лечение {abs(damage)}"
        healed = int(last.get("healed", 0) or 0)
        if healed > 0:
            action_text += f" · восстановлено {healed} HP"
        lines.append(f"Последнее действие: {actor_name} {action_text}")
    for side,title in (("player","ТВОЯ КОМАНДА"),("enemy","ПРОТИВНИКИ")):
        lines.append("\n"+title)
        for u in b.get_alive_units(side):
            statuses = []
            if u.rage_active:
                statuses.append("ЯРОСТЬ (+10% урона)")
            statuses.extend(get_charge_statuses(b, u))
            for effect in u.effects.values():
                label = format_effect_status(effect)
                if label:
                    statuses.append(label)
            for event in b.delayed_events:
                if event.get("kind") == "lou_cactus" and event.get("target_id") == u.unit_id:
                    statuses.append(f"{emoji('lou_cactus', '🌵')} ({max(0, int(event.get('remaining_rounds', 0)))})")
            status = " · " + " · ".join(statuses) if statuses else ""
            unit_state = format_unit_state(u)
            lines.append(f"{fighter_emoji(u.fighter_name, '👤', u.skin_name)} <b>{u.fighter_name}</b>{unit_state}{_unit_position_label(u)} · {emoji('health', '❤️')} {u.current_health}/{u.max_health}{status}")
    return "\n".join(lines)

def _battle_journal_text(s):
    """Формирует список пяти последних действий, включая действия противников."""
    history = list(getattr(s, "action_history", []) or [])
    if not history and s.last_action:
        history = [s.last_action]
    journal_title = f"{emoji('attack', '⚔️')} <b>ЖУРНАЛ БОЯ</b>"
    if not history:
        return journal_title + "\n\nПока в этом бою ещё не было действий."

    lines = [journal_title, "Последние действия (от новых к старым):", ""]
    for entry in reversed(history[-5:]):
        actor = s.battle.get_unit(int(entry.get("unit_id", 0) or 0))
        actor_name = escape(actor.fighter_name if actor else "Боец")
        side = "🟦" if actor is None or actor.side == "player" else "🔴"
        kind = entry.get("kind")
        if entry.get("skipped"):
            action = "пропустил действие"
        elif kind == "attack":
            action = "атаковал"
        elif kind == "ability":
            action = "применил суперспособность"
        elif kind == "defend":
            action = "применил защиту"
        elif kind == "defensive":
            action = escape(str(entry.get("description") or "применил защитную способность"))
        elif kind == "heal":
            action = "восстановил здоровье"
        elif kind == "charge":
            charge = escape(str(entry.get("charge_name") or "атаку"))
            action = f"заряжал {charge}"
        elif kind == "wait":
            action = "пропустил действие"
        else:
            action = "совершил действие"

        description = entry.get("description")
        if description and kind != "defensive":
            action += " · " + escape(str(description))
        else:
            targets = []
            for target_id in entry.get("affected_target_ids", []) or []:
                target = s.battle.get_unit(int(target_id))
                if target is not None:
                    targets.append(escape(target.fighter_name))
            if targets:
                action += " → " + ", ".join(dict.fromkeys(targets))
            damage = int(entry.get("damage", 0) or 0)
            if damage > 0:
                action += f" · урон {damage}"
            elif damage < 0:
                action += f" · лечение {abs(damage)}"
        lines.append(f"{side} <b>{actor_name}</b>: {action}")

    return "\n".join(lines)


async def _get_or_restore_session(user_id, db_pool):
    session = sessions.get(user_id)
    if session is not None:
        return session
    saved = await load_active_battle(db_pool, user_id)
    if saved is None:
        return None
    try:
        data = saved["session_data"]
        if isinstance(data, str):
            import json
            data = json.loads(data)
        return sessions.restore(user_id, saved["campaign_level"], data)
    except Exception:
        logger.exception("Не удалось восстановить сохранённый бой пользователя %s; запись оставлена в БД", user_id)
        return None


async def _edit_message(message: Message, text: str, reply_markup=None):
    """Редактирует сообщение; при отклонении Premium Emoji сохраняет доступные."""
    try:
        if has_custom_emoji(text):
            await message.edit_text(text, reply_markup=reply_markup, parse_mode="HTML")
        else:
            await message.edit_text(text, reply_markup=reply_markup)
    except TelegramBadRequest as exc:
        error = str(exc).lower()
        if "message is not modified" in error:
            return
        if "entity_text_invalid" not in error or not has_custom_emoji(text):
            raise

        def replace_emoji_id(source: str, emoji_id: str | None, fallback: str) -> str:
            if not emoji_id:
                return source
            pattern = rf'<tg-emoji\b(?=[^>]*emoji-id="{re.escape(emoji_id)}")[^>]*>(.*?)</tg-emoji>'
            return re.sub(pattern, lambda match: fallback, source, flags=re.DOTALL)

        # Удаляем по одному именно проблемный ID. Сначала пробуем убрать
        # значок уровня: если портрет валиден, он останется в сообщении.
        level_fallback = replace_emoji_id(
            text, EMOJI_IDS.get("volt_level"), "✦"
        )
        try:
            await message.edit_text(
                level_fallback, reply_markup=reply_markup, parse_mode="HTML"
            )
            return
        except TelegramBadRequest as retry_exc:
            if "entity_text_invalid" not in str(retry_exc).lower():
                raise

        # Если ошибка осталась, значит, вероятно, Telegram отклоняет портрет.
        # Повторяем с исходным текстом, убрав только портрет и сохранив уровень.
        portrait_fallback = replace_emoji_id(
            text, EMOJI_IDS.get("volt"), "⚡"
        )
        try:
            await message.edit_text(
                portrait_fallback, reply_markup=reply_markup, parse_mode="HTML"
            )
            return
        except TelegramBadRequest as retry_exc:
            if "entity_text_invalid" not in str(retry_exc).lower():
                raise

        # Оба варианта отклонены — оставляем обычные символы, не ломая бой.
        fallback_text = re.sub(
            r'<tg-emoji\b[^>]*>(.*?)</tg-emoji>',
            r'\1',
            text,
            flags=re.DOTALL,
        )
        await message.edit_text(
            fallback_text, reply_markup=reply_markup, parse_mode="HTML"
        )


async def _show_battle_result(message: Message, text: str):
    """Показывает итог боя и отдельным сообщением прикрепляет Reply-клавиатуру.

    Telegram не разрешает использовать ReplyKeyboardMarkup в edit_text:
    редактируемое сообщение поддерживает только InlineKeyboardMarkup.
    """
    await _edit_message(message, text)
    await message.answer("Главное меню:", reply_markup=main_menu())


async def _resolve_finished_battle(message: Message, user_id: int, db_pool, s):
    if getattr(s, "mode", "campaign") == "roborrubka":
        result_text = "🤖 РОБОРУБКА ЗАВЕРШЕНА\n\nТвоя команда побеждена. Все полученные Starr Drop сохранены в разделе «Награды»."
        await _show_battle_result(message, result_text)
        sessions.remove(user_id)
        await delete_active_battle(db_pool, user_id)
        return
    """Показывает итог и только после успешного редактирования закрывает сессию.

    completion_result сохраняется в снимке боя. Если Telegram временно не
    принял edit_text, игрок сможет нажать «Продолжить бой»: награды повторно
    не начисляются, а показ итогового экрана будет повторён.
    """
    # Если награды уже выданы, не выполняем их повторно.
    if s.completion_result:
        await _show_battle_result(message, s.completion_result)
        sessions.remove(user_id)
        await delete_active_battle(db_pool, user_id)
        return

    await save_active_battle(db_pool, user_id, s.level, sessions.export(user_id))

    if s.battle.winner == "player":
        reward_result = await complete_campaign_level(db_pool, user_id, s.level, 25)
        if s.battle.lucky_drop_earned:
            await grant_lucky_starr_drop(db_pool, user_id, s.level)
        daily = await record_campaign_win(db_pool, user_id)
        extra = (
            "\n🎁 За эту победу получен Starr Drop! Нажми «Награды»."
            if daily["drop_earned"]
            else f"\nПобед, дающих Starr Drop, сегодня: {min(daily['wins'], 3)}/3"
        )
        reward_lines = (
            [f"{emoji('coins', '🪙')} Монеты: +{reward_result['coins_awarded']}"]
            if reward_result["coins_awarded"] else []
        )
        if reward_result.get("fighter"):
            reward_lines.append(f"Новый боец: {reward_result['fighter']}")
        if reward_result.get("item"):
            equipment_icon = emoji(
                "weapon" if reward_result.get("item_type") == "weapon" else "armor",
                "⚔️" if reward_result.get("item_type") == "weapon" else "🛡",
            )
            reward_lines.append(f"{equipment_icon} Новая экипировка: {reward_result['item']} (раздел «Экипировка»)")
        if reward_result.get("starr_drops"):
            reward_lines.append(f"{emoji('starr_drop', '🎁')} Starr Drop: ×{reward_result['starr_drops']}")
        if s.battle.lucky_drop_earned:
            reward_lines.append("Везучий удар: получен дополнительный Starr Drop!")
        reward_text = (
            "\n".join(reward_lines)
            if reward_lines else "Дополнительная награда не предусмотрена."
        )
        result_text = (
            f"{emoji('victory', '🏆')} <b>ПОБЕДА!</b> Уровень {s.level} пройден.\n"
            f"{reward_text}\n"
            f"Баланс: {reward_result['balance']} {emoji('coins', '🪙')}{extra}"
        )
        after_scene = get_level_after(s.level)
        if s.level == 5:
            await complete_tutorial(db_pool, user_id)

        # Сначала фиксируем итог, затем пытаемся показать его в Telegram.
        # Если edit_text завершится ошибкой, снимок останется доступен.
        s.completion_result = result_text
        await save_active_battle(db_pool, user_id, s.level, sessions.export(user_id))
        await _show_battle_result(message, result_text)

        sessions.remove(user_id)
        await delete_active_battle(db_pool, user_id)

        if after_scene:
            await message.answer(after_scene)
        if s.level == 5:
            await message.answer(
                "Добро пожаловать в Brawl Fights! "
                "Сражайся ради славы и покажи, какой ты стратег.",
                reply_markup=main_menu(),
            )
        return

    result_text = "Поражение. Попробуй изменить состав и тактику."
    s.completion_result = result_text
    await save_active_battle(db_pool, user_id, s.level, sessions.export(user_id))
    await _show_battle_result(message, result_text)
    sessions.remove(user_id)
    await delete_active_battle(db_pool, user_id)


async def _update_battle_screen(message: Message, db_pool, user_id: int, s, extra_text=None):
    """Сохраняет бой и редактирует текущий экран; завершённый бой переводит в итог."""
    if getattr(s, "mode", "campaign") == "roborrubka":
        enemies_before = len(s.battle.get_alive_units("enemy"))
        bosses_before = s.roborrubka_bosses_spawned
        spawns_before = s.roborrubka_spawns
        drops = sessions.process_roborrubka_progress(s)
        for _ in range(drops):
            await grant_lucky_starr_drop(db_pool, user_id, 0)
        if enemies_before == 0 and s.battle.get_alive_units("enemy"):
            spawned_regular = s.roborrubka_spawns - spawns_before
            wave_text = f"🤖 Новая волна: появилось {spawned_regular} случайных роботов!"
            if s.roborrubka_bosses_spawned > bosses_before:
                wave_text += "\n☠️ К ним присоединился робот-босс!"
            extra_text = (extra_text + "\n\n" if extra_text else "") + wave_text
        if drops:
            extra_text = (extra_text + "\n\n" if extra_text else "") + f"🎁 Получено Starr Drop: ×{drops}! Открой раздел «Награды»."
    if getattr(s, "mode", "campaign") == "sandbox":
        # В песочнице уничтожение одной из сторон не закрывает редактор:
        # можно добавить новых участников и продолжить проверку.
        if s.battle.is_finished:
            s.battle.is_finished = False
            s.battle.winner = None
            s.turns.current_side = "player"
            s.turns.acted_unit_ids.clear()
            extra_text = (extra_text + "\n\n" if extra_text else "") + "🧪 Сторона уничтожена. Поле осталось доступно для дальнейших тестов."
        text = _battle_text(s)
        if extra_text:
            text += "\n\n" + extra_text
        text += "\n\nНажми пустую клетку, чтобы добавить участника, или выбери бойца на поле."
        await _edit_message(message, text, reply_markup=_battle_keyboard(s))
        return
    if s.battle.is_finished:
        await _resolve_finished_battle(message, user_id, db_pool, s)
        return
    await save_active_battle(db_pool, user_id, s.level, sessions.export(user_id))
    text = _battle_text(s)
    if extra_text:
        text += "\n\n" + extra_text
    text += "\n\nТвой ход:"
    await _edit_message(message, text, reply_markup=_battle_keyboard(s))


@router.callback_query(F.data == "noop")
async def battle_grid_noop(c: CallbackQuery):
    await c.answer()


@router.callback_query(F.data.startswith("cell:"))
async def battle_grid_cell(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    try:
        position = int(c.data.split(":", 1)[1])
    except (ValueError, IndexError):
        return await c.answer("Некорректная клетка.", show_alert=True)
    unit = s.battle.get_unit_at(position)
    if unit is None:
        return await c.answer()
    if unit.side == "enemy":
        await c.answer()
        return await _edit_message(
            c.message, _info_text(s, unit),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="↩️ Назад к полю", callback_data="battleback")]
            ]),
        )
    pending_ids = {u.unit_id for u in s.turns.get_pending_units()}
    if unit.unit_id in pending_ids:
        await c.answer()
        approximate_damage = unit.attack + unit.damage_bonus
        prompt = (
            f"{fighter_emoji(unit.fighter_name, '⚔️', unit.skin_name)} <b>{unit.fighter_name}</b>{_unit_position_label(unit)}\n"
            f"❤️ Здоровье: {unit.current_health}/{unit.max_health}\n"
            f"Урон за попадание: примерно {approximate_damage}\n"
            f"Попаданий за атаку: {unit.attack_hits}\n"
            f"Примерный суммарный урон: {approximate_damage * unit.attack_hits}\n\n"
            "Выбери действие:"
        )
        if s.level == 1:
            tutorial_text = await _advance_tutorial(
                db_pool, c.from_user.id, "level1_wait_select", "level1_wait_attack",
                "Шелли: Сначала нам доступна только обычная атака. Нажми «Атака», а затем выбери цель!",
            )
            if tutorial_text:
                prompt = tutorial_text + "\n\n" + prompt
        elif s.level == 2 and unit.fighter_name == "Шелли":
            tutorial_text = await _advance_tutorial(
                db_pool, c.from_user.id, "level2_wait_defense", "level2_select_defense",
                "Шелли: Теперь можно использовать мою аптечку! Выбери «Защитная способность», а затем союзника, которого нужно вылечить на 55 HP.",
            )
            if tutorial_text:
                prompt = tutorial_text + "\n\n" + prompt
        elif s.level == 3 and s.battle.get_team_super_charge() >= 100:
            tutorial_text = await _advance_tutorial(
                db_pool, c.from_user.id, "level3_wait_charge", "level3_wait_super",
                "Шелли: Супер полностью заряжен! Выбери суперспособность, чтобы применить её.",
            )
            if tutorial_text:
                prompt = tutorial_text + "\n\n" + prompt
        return await _edit_message(c.message, prompt, reply_markup=_fighter_action_keyboard(s, unit))
    await c.answer()
    return await _edit_message(
        c.message, _info_text(s, unit),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="↩️ Назад к полю", callback_data="battleback")]
        ]),
    )


@router.callback_query(F.data == "finishbattle")
async def finish_battle_prompt(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if s is None:
        return await c.answer("Активного боя нет.", show_alert=True)
    if s.battle.is_finished or s.completion_result:
        return await c.answer("Бой уже завершён.", show_alert=True)
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏳️ Да, сдаться", callback_data="finishbattle:confirm")],
        [InlineKeyboardButton(text="↩️ Продолжить бой", callback_data="finishbattle:back")],
    ])
    await c.answer()
    await _edit_message(
        c.message,
        "🏳️ <b>ОКОНЧИТЬ БОЙ?</b>\n\n"
        "Если подтвердить, бой немедленно завершится поражением. "
        "Награды за победу не начисляются. Это действие нельзя отменить.",
        reply_markup=markup,
    )


@router.callback_query(F.data.startswith("finishbattle:"))
async def finish_battle_confirm(c: CallbackQuery, db_pool):
    action = c.data.split(":", 1)[1]
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if s is None:
        return await c.answer("Активного боя нет.", show_alert=True)
    if action == "back":
        await c.answer()
        return await _edit_message(
            c.message, _battle_text(s) + "\n\nТвой ход:",
            reply_markup=_fighters_keyboard(s),
        )
    if action != "confirm":
        return await c.answer("Неизвестное действие.", show_alert=True)
    if s.battle.is_finished or s.completion_result:
        return await c.answer("Бой уже завершён.", show_alert=True)
    s.battle.is_finished = True
    s.battle.winner = "enemy"
    await c.answer("Поражение")
    await _resolve_finished_battle(c.message, c.from_user.id, db_pool, s)


@router.callback_query(F.data.startswith("choose:"))
async def choose_attacker(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    if not s.placement_complete:
        return await c.answer("Сначала заверши расстановку бойцов.", show_alert=True)
    uid = int(c.data.split(":", 1)[1])
    unit = s.battle.get_unit(uid)
    if not unit or unit.side != "player" or uid not in [x.unit_id for x in s.turns.get_pending_units()]:
        return await c.answer("Этот боец сейчас не может действовать.", show_alert=True)
    await c.answer()
    approximate_damage = unit.attack + unit.damage_bonus
    prompt = (
        f"{fighter_emoji(unit.fighter_name, '⚔️', unit.skin_name)} <b>{unit.fighter_name}</b>{_unit_position_label(unit)}\n"
        f"❤️ Здоровье: {unit.current_health}/{unit.max_health}\n"
        f"Урон за попадание: примерно {approximate_damage}\n"
        f"Попаданий за атаку: {unit.attack_hits}\n"
        f"Примерный суммарный урон: {approximate_damage * unit.attack_hits}\n\n"
        "Выбери действие:"
    )
    if s.level == 1:
        tutorial_text = await _advance_tutorial(
            db_pool, c.from_user.id, "level1_wait_select", "level1_wait_attack",
            "Шелли: Сначала нам доступна только обычная атака. Нажми «Атака», а затем выбери цель!",
        )
        if tutorial_text:
            prompt = tutorial_text + "\n\n" + prompt
    elif s.level == 2 and unit.fighter_name == "Шелли":
        tutorial_text = await _advance_tutorial(
            db_pool, c.from_user.id, "level2_wait_defense", "level2_select_defense",
            "Шелли: Теперь можно использовать мою аптечку! Выбери «Защитная способность», а затем союзника, которого нужно вылечить на 55 HP.",
        )
        if tutorial_text:
            prompt = tutorial_text + "\n\n" + prompt
    elif s.level == 3 and s.battle.get_team_super_charge() >= 100:
        tutorial_text = await _advance_tutorial(
            db_pool, c.from_user.id, "level3_wait_charge", "level3_wait_super",
            "Шелли: Супер полностью заряжен! Выбери суперспособность, чтобы применить её.",
        )
        if tutorial_text:
            prompt = tutorial_text + "\n\n" + prompt
    await _edit_message(c.message, prompt, reply_markup=_fighter_action_keyboard(s, unit))


@router.callback_query(F.data.startswith("actionback:"))
async def battle_action_back(c: CallbackQuery, db_pool):
    """Возвращает из выбора цели к меню действий того же бойца без траты хода."""
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    try:
        unit_id = int(c.data.split(":", 1)[1])
    except (TypeError, ValueError):
        return await c.answer("Некорректный запрос.", show_alert=True)
    unit = s.battle.get_unit(unit_id)
    if (unit is None or unit.side != "player"
            or unit_id not in [x.unit_id for x in s.turns.get_pending_units()]):
        return await c.answer("Этот боец уже не может действовать.", show_alert=True)
    await c.answer()
    await _edit_message(
        c.message,
        f"Выбран {unit.fighter_name}. Какое действие выполнить?",
        reply_markup=_fighter_action_keyboard(s, unit),
    )


@router.callback_query(F.data == "endturn")
async def end_player_turn_callback(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    if not s.placement_complete:
        return await c.answer("Сначала заверши расстановку бойцов.", show_alert=True)
    if s.battle.is_finished:
        return await c.answer("Бой уже завершён.", show_alert=True)
    if s.turns.current_side != "player":
        return await c.answer("Сейчас ход противников.", show_alert=True)
    try:
        sessions.end_player_turn(c.from_user.id)
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Ход завершён")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data == "journal")
async def battle_journal(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    await c.answer()
    await _edit_message(
        c.message,
        _battle_journal_text(s),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="↩️ Назад к полю", callback_data="battleback")]
        ]),
    )


@router.callback_query(F.data == "battleback")
async def battle_back(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    await c.answer()
    await _edit_message(c.message, _battle_text(s) + "\n\nТвой ход:", reply_markup=_fighters_keyboard(s))


@router.callback_query(F.data == "info")
async def battle_info(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    await c.answer()
    await _edit_message(c.message, "ℹ️ Информация о бойцах и противниках. Выбери персонажа:", reply_markup=_info_keyboard(s))


@router.callback_query(F.data.startswith("info:"))
async def battle_info_unit(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    unit = s.battle.get_unit(int(c.data.split(":", 1)[1]))
    if unit is None:
        return await c.answer("Персонаж не найден.", show_alert=True)
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    await c.answer()
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ К списку", callback_data="info")],
        [InlineKeyboardButton(text="⚔️ Назад к бою", callback_data="battleback")],
        [InlineKeyboardButton(text="🚪 Отменить бой", callback_data="battlecancel")],
    ])
    await _edit_message(c.message, _info_text(s, unit), reply_markup=markup)



@router.callback_query(F.data.startswith("attack:"))
async def select_attack(c: CallbackQuery, db_pool):
    logger.info(
        "SELECT_ATTACK: user=%s callback=%s",
        c.from_user.id,
        c.data,
    )

    # Подтверждаем нажатие до восстановления сессии и расчёта целей:
    # Telegram ограничивает время жизни callback query.
    try:
        await c.answer()
    except Exception:
        logger.debug("SELECT_ATTACK: callback query уже недействителен", exc_info=True)

    try:
        s = await _get_or_restore_session(c.from_user.id, db_pool)

        if not s:
            return await _edit_message(c.message, "Бой не найден. Вернись в меню боя.")

        if not s.placement_complete:
            return await _edit_message(c.message, "Сначала заверши расстановку бойцов.")

        uid = int(c.data.split(":", 1)[1])
        unit = s.battle.get_unit(uid)

        if unit is None:
            return await _edit_message(c.message, "Боец не найден.")

        if unit.side != "player":
            return await _edit_message(c.message, "Это не твой боец.")

        pending_ids = {
            x.unit_id for x in s.turns.get_pending_units()
        }

        if uid not in pending_ids:
            return await _edit_message(c.message, "Этот боец уже не может действовать.")

        if unit.fighter_name == "Вайт":
            result, s = sessions.act(c.from_user.id, uid, None)
            return await _update_battle_screen(c.message, db_pool, c.from_user.id, s)
        if unit.fighter_name == "Наджия":
            # У обычной Наджии и Хладнокровной Наджии одна и та же
            # двухэтапная атака: сначала выбираем вазу, затем змею.
            targets = get_available_targets(s.battle, unit, attack_type="piercing")
            if not targets: return await _edit_message(c.message, "Нет доступных целей.")
            rows = [[InlineKeyboardButton(text=f"{u.fighter_name} · {u.current_health}/{u.max_health} HP", callback_data=f"nadjiyavase:{uid}:{u.unit_id}")] for u in targets]
            rows.append([InlineKeyboardButton(text="↩️ Назад к действиям", callback_data=f"actionback:{uid}")])
            return await _edit_message(c.message, "Выбери врага для вазы:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        attack_type = "normal"
        # Метатели и пронзающие сохраняют свободный выбор цели и с активным скином.
        if unit.fighter_name in {"Динамайк", "Тик", "Наджия"}:
            attack_type = "thrower" if unit.fighter_name in {"Динамайк", "Тик"} else "piercing"
        if unit.fighter_name == "Вольт":
            level = unit.effects.get("volt_level")
            if level is not None and level.power >= 3:
                attack_type = "direct"
        targets = get_available_targets(s.battle, unit, attack_type=attack_type)

        logger.info(
            "SELECT_ATTACK: unit=%s targets=%s",
            uid,
            [u.unit_id for u in targets],
        )

        if not targets:
            return await _edit_message(c.message, "Нет доступных целей.")

        from game.character_info import SKIN_ABILITIES

        attack_name = SKIN_ABILITIES.get(
            unit.skin_name, {}
        ).get("attack_name", "обычную атаку")

        await _edit_message(
            c.message,
            f"{unit.fighter_name} применяет "
            f"«{attack_name}». Выбери цель:",
            reply_markup=targets_keyboard(uid, targets),
        )

        logger.info(
            "SELECT_ATTACK: target menu opened for unit=%s",
            uid,
        )

    except Exception as exc:
        logger.exception(
            "SELECT_ATTACK ERROR: user=%s callback=%s",
            c.from_user.id,
            c.data,
        )

        try:
            await _edit_message(
                c.message,
                f"Не удалось открыть выбор цели ({type(exc).__name__}). Нажми «Назад к бойцам» и попробуй ещё раз.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="↩️ Назад к бойцам", callback_data="battleback")]
                ]),
            )
        except Exception:
            logger.exception("Не удалось показать ошибку SELECT_ATTACK")


@router.callback_query(F.data.startswith("defend:"))
async def select_defensive(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    if s.level < 2:
        return await c.answer("Защитные способности откроются со 2-го уровня.", show_alert=True)
    uid = int(c.data.split(":", 1)[1])
    unit = s.battle.get_unit(uid)
    if unit is None or uid not in [x.unit_id for x in s.turns.get_pending_units()]:
        return await c.answer("Этот боец уже не может действовать.", show_alert=True)
    if unit.skin_name == "Яблочная Ева" or (
        unit.fighter_name == "Поко" and unit.skin_name in (None, "", "default")
    ):
        try:
            _, s = sessions.use_defensive(c.from_user.id, uid)
        except (ValueError, RuntimeError) as exc:
            return await c.answer(str(exc), show_alert=True)
        await c.answer("Защитная способность применена!")
        await _update_battle_screen(c.message, db_pool, c.from_user.id, s)
        return
    await c.answer()
    from game.character_info import SKIN_ABILITIES
    defense_name = SKIN_ABILITIES.get(unit.skin_name, {}).get("defense_name", "защитной способностью")
    await _edit_message(c.message, f"{unit.fighter_name} применяет «{defense_name}». Выбери союзника:", reply_markup=_ally_targets_keyboard(s, unit))


@router.callback_query(F.data.startswith("dtarget:"))
async def apply_defensive_target(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    _, uid, tid = c.data.split(":")
    try:
        _, s = sessions.use_defensive(c.from_user.id, int(uid), int(tid))
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    actor = s.battle.get_unit(int(uid))
    if actor is not None and actor.fighter_name == "Честер":
        await c.answer(s.last_action.get("description", "Джокер применён!") if s.last_action else "Джокер применён!")
    else:
        await c.answer("Защитная способность применена!")
    if s.level == 2 and actor is not None and actor.fighter_name == "Шелли":
        await _transition_tutorial_step(db_pool, c.from_user.id, "level2_select_defense", "level2_fighting")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data.startswith("super:"))
async def use_super_callback(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    if not s.placement_complete:
        return await c.answer("Сначала заверши расстановку бойцов.", show_alert=True)
    unit_id = int(c.data.split(":", 1)[1])
    unit = s.battle.get_unit(unit_id)
    if unit is None or unit_id not in [u.unit_id for u in s.turns.get_pending_units()]:
        return await c.answer("Этот боец уже не может действовать.", show_alert=True)
    if s.level < 3:
        return await c.answer("Суперспособности откроются с 3-го уровня кампании.", show_alert=True)
    # У Наджии место призыва определяется автоматически: перед ней
    # либо в точке попадания последней вазы.
    await _perform_super(c, db_pool, unit_id, None)


async def _perform_super(c: CallbackQuery, db_pool, unit_id: int, target_id: int | None):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    try:
        _, s = sessions.use_super(c.from_user.id, unit_id, target_id)
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Супер применён!")
    if s.level == 3:
        await _transition_tutorial_step(db_pool, c.from_user.id, "level3_wait_super", "level3_fighting")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data.startswith("supertarget:"))
async def super_target_callback(c: CallbackQuery, db_pool):
    _, uid, tid = c.data.split(":")
    await _perform_super(c, db_pool, int(uid), int(tid))


@router.callback_query(F.data.startswith("nadjiyasuper:"))
async def nadjiya_super_target_callback(c: CallbackQuery, db_pool):
    # Старые кнопки тоже не должны позволять вручную выбирать точку призыва.
    _, uid, _tid = c.data.split(":")
    await _perform_super(c, db_pool, int(uid), None)


@router.callback_query(F.data.startswith("supercell:"))
async def super_cell_callback(c: CallbackQuery, db_pool):
    _, uid, position = c.data.split(":")
    await _perform_super(c, db_pool, int(uid), int(position))


@router.callback_query(F.data.startswith("nadjiyavase:"))
async def nadjiya_vase_callback(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    _, uid, vase_id = c.data.split(":")
    uid, vase_id = int(uid), int(vase_id)
    actor = s.battle.get_unit(uid)
    if actor is None or uid not in [u.unit_id for u in s.turns.get_pending_units()]:
        return await c.answer("Этот боец уже не может действовать.", show_alert=True)
    vase = s.battle.get_unit(vase_id)
    if vase is None or not vase.is_alive or vase.side == actor.side:
        return await c.answer("Цель вазы больше недоступна.", show_alert=True)
    vase_row, vase_col = divmod(vase.position - 1, 5)
    direction = -1 if actor.side == "player" else 1
    snake_targets = [
        u for u in get_available_targets(s.battle, actor, attack_type="piercing")
        if not (
            (u.position - 1) % 5 == vase_col
            and ((u.position - 1) // 5 - vase_row) * direction >= 0
        )
    ]
    rows = [[InlineKeyboardButton(text=f"{u.fighter_name} · {u.current_health}/{u.max_health} HP", callback_data=f"nadjiyasnake:{uid}:{vase_id}:{u.unit_id}")] for u in snake_targets]
    rows.append([InlineKeyboardButton(text="Только ваза", callback_data=f"nadjiyasnake:{uid}:{vase_id}:0")])
    if s.battle.get_team_super_charge() >= 100 and "silence" not in actor.effects:
        rows.append([InlineKeyboardButton(text="Супер вместо змеи", callback_data=f"nadjiyavase_super:{uid}:{vase_id}")])
    await c.answer()
    return await _edit_message(c.message, "Ваза выбрана. Выбери змею или, если супер заряжен, используй его вместо змеи:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("nadjiyavase_super:"))
async def nadjiya_vase_super_callback(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    _, uid, vase_id = c.data.split(":")
    uid, vase_id = int(uid), int(vase_id)
    actor = s.battle.get_unit(uid)
    if actor is None or uid not in [u.unit_id for u in s.turns.get_pending_units()]:
        return await c.answer("Этот боец уже не может действовать.", show_alert=True)
    if s.battle.get_team_super_charge() < 100 or "silence" in actor.effects:
        return await c.answer("Супер сейчас недоступен.", show_alert=True)
    try:
        # 0 — служебный маркер: применить супер после броска вазы,
        # но не запрашивать отдельную клетку появления змей.
        _, s = sessions.act(c.from_user.id, uid, vase_id, followup_super_target_id=0)
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Ваза брошена, супер Наджии применён!")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data.startswith("nadjiyavase_super_place:"))
async def nadjiya_vase_super_place_callback(c: CallbackQuery, db_pool):
    # Совместимость со старыми сообщениями: переданный target_id игнорируется.
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    _, uid, vase_id, _target_id = c.data.split(":")
    uid, vase_id = int(uid), int(vase_id)
    try:
        _, s = sessions.act(c.from_user.id, uid, vase_id, followup_super_target_id=0)
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Ваза брошена, супер Наджии применён!")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data.startswith("nadjiyasnake:"))
async def nadjiya_snake_callback(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    _, uid, vase_id, snake_id = c.data.split(":")
    try:
        _, s = sessions.act(c.from_user.id, int(uid), int(vase_id), int(snake_id) or None)
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Ваза и змея применены!" if int(snake_id) else "Ваза применена!")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data.startswith("hit:"))
async def hit_target(c: CallbackQuery, db_pool):
    # Сразу подтверждаем нажатие, до загрузки сессии и выполнения атаки.
    try:
        await c.answer()
    except Exception:
        logger.debug("HIT_TARGET: callback query уже недействителен", exc_info=True)

    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await _edit_message(c.message, "Бой не найден.")
    if not s.placement_complete:
        return await _edit_message(c.message, "Сначала заверши расстановку бойцов.")

    _, uid, tid = c.data.split(":")
    try:
        result, s = sessions.act(c.from_user.id, int(uid), int(tid))
    except (ValueError, RuntimeError) as e:
        return await _edit_message(c.message, str(e))

    tutorial_messages = []

    if s.level == 1:
        text = await _advance_tutorial(
            db_pool, c.from_user.id, "level1_wait_attack", "level1_fighting",
            "Шелли: Отлично, враг даже получил больше урона, потому что я не люблю тех, кто стоит на моем пути.\nПобеди этого врага!",
        )
        if text:
            tutorial_messages.append(text)

    if s.level == 2:
        shelly = next(
            (u for u in s.battle.get_alive_units("player") if u.fighter_name == "Шелли"),
            None,
        )
        if shelly and shelly.current_health < shelly.max_health:
            text = await _advance_tutorial(
                db_pool, c.from_user.id, "level2_wait_damage", "level2_wait_defense",
                "Шелли: Эти роботы сильные, но у меня есть аптечка.\n"
                "Это моя Защитная способность.\n"
                "Выбери меня.\n"
                "Защитная способность позволяет каждому бойцу применить собственный эффект на союзника. "
                "Выбери Шелли, нажми «Защитная способность» и выбери союзника для лечения на 55 HP.",
            )
            if text:
                tutorial_messages.append(text)

    extra_text = "\n\n".join(tutorial_messages) if tutorial_messages else None
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s, extra_text)


def _owned_fighters_keyboard(owned):
    rows = [
        [InlineKeyboardButton(
            text=(
                f"{fighter['name']} · ур. {fighter['level']}"
                + (f" · 🎨 {fighter['active_skin_name']}" if fighter.get("active_skin_name") and fighter.get("active_skin_name") != "default" else "")
            ),
            callback_data=f"fightercard:{fighter['fighter_id']}",
        )]
        for fighter in owned
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _sync_equipped_skin_to_active_battle(db_pool, user_id, fighter_name, skin_name):
    """Обновляет активный/сохранённый бой после смены скина."""
    s = await _get_or_restore_session(user_id, db_pool)
    if s is None:
        return False
    changed = False
    for unit in s.battle.get_alive_units("player"):
        if unit.fighter_name == fighter_name:
            unit.skin_name = skin_name or "default"
            # Скин мог быть надет уже после создания боевого юнита.
            # Скрываем базовую механику Честера/Вайта в статусах скинов.
            if unit.skin_name != "default":
                if unit.fighter_name == "Честер":
                    unit.effects.pop("chester_bells", None)
                elif unit.fighter_name == "Вайт":
                    unit.effects.pop("white_clouds", None)
            changed = True
    if changed:
        await save_active_battle(db_pool, user_id, s.level, sessions.export(user_id))
    return changed


async def _fighter_card_content(db_pool, user_id, fighter_id):
    owned = await get_owned_fighters(db_pool, user_id)
    fighter = next((f for f in owned if int(f["fighter_id"]) == fighter_id), None)
    if fighter is None:
        raise ValueError("Этого бойца нет в твоей коллекции.")
    from game.character_info import ability_lines, SKIN_ABILITIES
    from database.queries import skin_shop_price
    rarity_names = {"common": "обычная", "rare": "редкая", "epic": "эпическая"}
    lines = [
        f"{fighter_emoji(fighter['name'], '👤', fighter.get('active_skin_name'))} <b>{fighter['name']}</b>",
        f"{emoji('health', '❤️')} {fighter['base_health']}",
        f"{emoji('target', '🎯')} {fighter['base_attack']} за попадание",
        f"Описание: {fighter['description']}",
        f"Активный скин: {fighter.get('active_skin_name') if fighter.get('active_skin_name') and fighter.get('active_skin_name') != 'default' else 'Стандартный образ'}",
        "",
        "СПОСОБНОСТИ",
    ]
    lines.extend(ability_lines(
        fighter["name"], int(fighter["base_attack"]), 1, enemy=False,
        skin_name=fighter.get("active_skin_name"),
    ))
    skins = await get_fighter_skin_options(db_pool, user_id, fighter_id)
    lines.extend(["", "🎨 СКИНЫ", "Скин меняет обычную атаку A и защитную способность Z. Суперспособность S остаётся прежней."])
    if not skins:
        lines.append("Для этого бойца пока нет скинов.")
    else:
        for skin in skins:
            status = "надет" if skin["is_active"] else ("есть" if skin["is_owned"] else f"{skin_shop_price(skin['name'])} 💎")
            lines.append(f"• {skin['name']} — {status}")
            # В skins.description хранится краткий пересказ A/Z; полные
            # описания ниже уже показывают те же способности без дублей.
            skin_data = SKIN_ABILITIES.get(skin["name"])
            if skin_data:
                lines.append(f"  Атака A — {skin_data['attack_name']}: {skin_data['attack']}")
                lines.append(f"  Защита Z — {skin_data['defense_name']}: {skin_data['defense']}")
    rows = []
    for skin in skins:
        if skin["is_owned"] and not skin["is_active"]:
            rows.append([InlineKeyboardButton(
                text=f"Надеть: {skin['name']}",
                callback_data=f"fighter_skin_use:{fighter_id}:{skin['skin_id']}",
            )])
        elif not skin["is_owned"] and not skin["is_default"]:
            rows.append([InlineKeyboardButton(
                text=f"Купить: {skin['name']} · {skin_shop_price(skin['name'])} 💎",
                callback_data=f"fighter_skin_buy:{fighter_id}:{skin['skin_id']}",
            )])
    rows.append([InlineKeyboardButton(text="↩️ К списку бойцов", callback_data="fightersback")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(F.text=="Бойцы")
async def fighters(message:Message,db_pool):
    owned=await get_owned_fighters(db_pool,message.from_user.id)
    if not owned:
        return await message.answer("Коллекция пуста.")
    await message.answer("🧩 ТВОИ БОЙЦЫ\nВыбери персонажа, чтобы посмотреть характеристики, способности и сменить скин:", reply_markup=_owned_fighters_keyboard(owned))


@router.callback_query(F.data.startswith("fightercard:"))
async def fighter_card_callback(c:CallbackQuery,db_pool):
    try:
        fighter_id=int(c.data.split(":",1)[1])
        text,keyboard=await _fighter_card_content(db_pool,c.from_user.id,fighter_id)
        await c.answer()
        await _edit_message(c.message,text,reply_markup=keyboard)
    except (ValueError,TypeError) as e:
        await c.answer(str(e),show_alert=True)


@router.callback_query(F.data=="fightersback")
async def fighters_back_callback(c:CallbackQuery,db_pool):
    owned=await get_owned_fighters(db_pool,c.from_user.id)
    await c.answer()
    await _edit_message(c.message,"🧩 ТВОИ БОЙЦЫ\nВыбери персонажа, чтобы посмотреть характеристики, способности и сменить скин:",reply_markup=_owned_fighters_keyboard(owned))


@router.callback_query(F.data.startswith("fighter_skin_use:"))
async def fighter_skin_use_callback(c:CallbackQuery,db_pool):
    try:
        _,fighter_id,skin_id=c.data.split(":",2)
        fighter_id,skin_id=int(fighter_id),int(skin_id)
        await set_active_skin(db_pool,c.from_user.id,skin_id)
        options = await get_fighter_skin_options(db_pool,c.from_user.id,fighter_id)
        active = next((item for item in options if int(item["skin_id"]) == skin_id and item["is_active"]), None)
        fighter = next((item for item in await get_owned_fighters(db_pool,c.from_user.id) if int(item["fighter_id"]) == fighter_id), None)
        synced = False
        if active and fighter:
            synced = await _sync_equipped_skin_to_active_battle(db_pool,c.from_user.id,fighter["name"],active["name"])
        text,keyboard=await _fighter_card_content(db_pool,c.from_user.id,fighter_id)
        await c.answer("Скин надет и применён к текущему бою!" if synced else "Скин надет! Он будет использоваться в следующем бою.")
        await _edit_message(c.message,text,reply_markup=keyboard)
    except (ValueError,TypeError) as e:
        await c.answer(str(e),show_alert=True)


@router.callback_query(F.data.startswith("fighter_skin_buy:"))
async def fighter_skin_buy_callback(c:CallbackQuery,db_pool):
    try:
        _,fighter_id,skin_id=c.data.split(":",2)
        fighter_id,skin_id=int(fighter_id),int(skin_id)
        await purchase_skin(db_pool,c.from_user.id,skin_id)
        text,keyboard=await _fighter_card_content(db_pool,c.from_user.id,fighter_id)
        await c.answer("Скин куплен! Теперь его можно надеть.")
        await _edit_message(c.message,text,reply_markup=keyboard)
    except (ValueError,TypeError,InsufficientFundsError) as e:
        await c.answer(str(e),show_alert=True)

async def _shop_home_content(db_pool, user_id):
    player = await get_player(db_pool, user_id)
    text = (f"{emoji('shop', '🛒')} <b>МАГАЗИН</b>\n\n"
            f"{emoji('coins', '🪙')} {player['coins']}   {emoji('gems', '💎')} {player['gems']}\n\n"
            "Выбери категорию товаров:")
    return text, shop_keyboard()


async def _shop_category_content(db_pool, user_id, category):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    from database.queries import skin_shop_price
    player = await get_player(db_pool, user_id)
    if category == "fighters":
        fighters = await get_shop_fighters(db_pool, user_id)
        lines = [f"{emoji('target', '🧩')} <b>БОЙЦЫ</b>", f"Баланс: {emoji('gems', '💎')} {player['gems']}", f"Цена: 100 {emoji('gems', '💎')}"]
        rows = [[InlineKeyboardButton(text=f"{fighter['name']} · 100", icon_custom_emoji_id=EMOJI_IDS.get("gems"),
                    callback_data=f"shop:buyfighter:{fighter['fighter_id']}")]
                for fighter in fighters]
        if not fighters:
            lines.append("\nТы уже собрал всех доступных бойцов.")
        rows.append([InlineKeyboardButton(text="↩️ В магазин", callback_data="shop:home")])
        return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)
    if category == "skins":
        skins = [skin for skin in await get_skin_catalog(db_pool, user_id) if not skin["is_owned"]]
        lines = [f"{emoji('scroll', '🎨')} <b>СКИНЫ</b>", f"Баланс: {emoji('gems', '💎')} {player['gems']}", "Обычные скины — 50 гемов; зимние эксклюзивы — 80 гемов."]
        rows = [[InlineKeyboardButton(text=f"{skin['fighter_name']} · {skin['name']} · {skin_shop_price(skin['name'])}", icon_custom_emoji_id=EMOJI_IDS.get("gems"),
                    callback_data=f"shop:buyskin:{skin['skin_id']}")]
                for skin in skins]
        if not skins:
            lines.append("\nНет доступных скинов: сначала открой соответствующих бойцов или собери все скины.")
        rows.append([InlineKeyboardButton(text="↩️ В магазин", callback_data="shop:home")])
        return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)
    if category == "resources":
        from interface.keyboards import shop_resources_keyboard
        text = (f"{emoji('gems', '💱')} <b>РЕСУРСЫ</b>\n\n"
                f"{emoji('coins', '🪙')} {player['coins']}   {emoji('gems', '💎')} {player['gems']}\n\n"
                f"Курс обмена: 1 {emoji('gems', '💎')} = 10 {emoji('coins', '🪙')}.\n"
                f"Также здесь можно купить Starr Drop за 10 {emoji('gems', '💎')}.\n"
                "Выбери направление обмена или покупку Starr Drop.")
        return text, shop_resources_keyboard()
    raise ValueError("Неизвестная вкладка магазина.")


@router.message(F.text=="Магазин")
async def shop(message:Message,db_pool):
    text, keyboard = await _shop_home_content(db_pool, message.from_user.id)
    await message.answer(text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(F.data == "shop:home")
async def shop_home_callback(c: CallbackQuery, db_pool):
    text, keyboard = await _shop_home_content(db_pool, c.from_user.id)
    await c.answer()
    await _edit_message(c.message, text, reply_markup=keyboard)


@router.callback_query(F.data == "shop:gift")
async def shop_new_year_gift_callback(c: CallbackQuery):
    text = (
        f"{emoji('new_year_greeting', '🎄')} <b>С наступающим новым годом!</b>\n\n"
        "Растопите свои сердца и заморозьте врага снежками вместе с нашим подарком!"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Забрать", callback_data="gift:claim")],
        [InlineKeyboardButton(text="↩️ В магазин", callback_data="shop:home")],
    ])
    await c.answer()
    await _edit_message(c.message, text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(F.data == "gift:claim")
async def claim_new_year_gift_callback(c: CallbackQuery, db_pool):
    try:
        granted = await claim_new_year_gift(db_pool, c.from_user.id)
        if granted:
            text = (
                f"{fighter_emoji('Айси', '🐧')} <b>Новогодний подарок получен!</b>\n\n"
                "В твою коллекцию добавлены боец Айси и скин «Пингвинёнок Айси». "
                "С наступающим Новым годом!"
            )
            await c.answer("Подарок получен!")
        else:
            text = (
                f"{fighter_emoji('Айси', '🐧')} <b>Ты уже забрал новогодний подарок.</b>\n\n"
                "Айси и скин «Пингвинёнок Айси» уже должны быть в твоей коллекции. "
                "С наступающим Новым годом!"
            )
            await c.answer("Этот подарок уже был получен.", show_alert=True)
        await _edit_message(c.message, text, reply_markup=None, parse_mode="HTML")
    except Exception:
        logger.exception("Не удалось выдать новогодний подарок: user_id=%s", c.from_user.id)
        await c.answer("Не удалось выдать подарок. Попробуй ещё раз позже.", show_alert=True)


@router.callback_query(F.data.in_({"shop:fighters", "shop:skins", "shop:resources"}))
async def shop_category_callback(c: CallbackQuery, db_pool):
    category = c.data.split(":", 1)[1]
    text, keyboard = await _shop_category_content(db_pool, c.from_user.id, category)
    await c.answer()
    await _edit_message(c.message, text, reply_markup=keyboard)


@router.callback_query(F.data.startswith("shop:buyfighter:"))
async def shop_buy_fighter_callback(c: CallbackQuery, db_pool):
    try:
        fighter_id = int(c.data.rsplit(":", 1)[1])
        fighter = next((item for item in await get_shop_fighters(db_pool, c.from_user.id)
                        if int(item["fighter_id"]) == fighter_id), None)
        if fighter is None:
            raise ValueError("Этот боец уже получен или больше недоступен.")
        await purchase_fighter(db_pool, c.from_user.id, fighter["name"], 100)
        text, keyboard = await _shop_category_content(db_pool, c.from_user.id, "fighters")
        await c.answer(f"{fighter['name']} добавлен в коллекцию!")
        await _edit_message(c.message, text, reply_markup=keyboard)
    except (ValueError, TypeError, InsufficientFundsError) as e:
        await c.answer(str(e), show_alert=True)


@router.callback_query(F.data.startswith("shop:buyskin:"))
async def shop_buy_skin_callback(c: CallbackQuery, db_pool):
    try:
        skin_id = int(c.data.rsplit(":", 1)[1])
        await purchase_skin(db_pool, c.from_user.id, skin_id)
        text, keyboard = await _shop_category_content(db_pool, c.from_user.id, "skins")
        await c.answer("Скин куплен!")
        await _edit_message(c.message, text, reply_markup=keyboard)
    except (ValueError, TypeError, InsufficientFundsError) as e:
        await c.answer(str(e), show_alert=True)


@router.callback_query(F.data.startswith("shop:exchange:"))
async def shop_exchange_direction_callback(c: CallbackQuery, db_pool):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    direction = c.data.rsplit(":", 1)[1]
    if direction not in {"coins", "gems"}:
        return await c.answer("Неизвестное направление обмена.", show_alert=True)
    if direction == "gems":
        amounts = (1, 5, 10)
        title = "Сколько гемов обменять на монеты?"
        rows = [[InlineKeyboardButton(text=f"{amount} → {amount * 10} монет", icon_custom_emoji_id=EMOJI_IDS.get("gems"),
                    callback_data=f"shop:trade:gems:{amount}")] for amount in amounts]
    else:
        amounts = (10, 50, 100)
        title = "Сколько монет обменять на гемы?"
        rows = [[InlineKeyboardButton(text=f"{amount} → {amount // 10} гемов", icon_custom_emoji_id=EMOJI_IDS.get("coins"),
                    callback_data=f"shop:trade:coins:{amount}")] for amount in amounts]
    rows.append([InlineKeyboardButton(text="↩️ К обмену", callback_data="shop:resources")])
    await c.answer()
    await _edit_message(c.message, title, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "shop:buy_starr_drop")
async def shop_buy_starr_drop_callback(c: CallbackQuery, db_pool):
    try:
        result = await purchase_starr_drop(db_pool, c.from_user.id, 10)
        text, keyboard = await _shop_category_content(db_pool, c.from_user.id, "resources")
        await c.answer("Starr Drop куплен! Открой его в разделе «Награды».", show_alert=True)
        await _edit_message(c.message, text + "\n\n🎁 Купленный Starr Drop уже ждёт тебя в разделе «Награды».", reply_markup=keyboard)
    except (ValueError, TypeError, InsufficientFundsError) as e:
        await c.answer(str(e), show_alert=True)


@router.callback_query(F.data.startswith("shop:trade:"))
async def shop_trade_callback(c: CallbackQuery, db_pool):
    try:
        _, _, currency, raw_amount = c.data.split(":", 3)
        amount = int(raw_amount)
        result = await exchange_currency(db_pool, c.from_user.id, currency, amount)
        text, keyboard = await _shop_category_content(db_pool, c.from_user.id, "resources")
        await c.answer(f"Обмен выполнен: −{result['spent']} { 'монет' if currency == 'coins' else 'гемов' }, +{result['received']} { 'гемов' if currency == 'coins' else 'монет' }.", show_alert=True)
        await _edit_message(c.message, text, reply_markup=keyboard)
    except (ValueError, TypeError, InsufficientFundsError) as e:
        await c.answer(str(e), show_alert=True)

async def _cancel_active_battle(user_id: int, db_pool):
    """Закрывает только незавершённый бой, не затрагивая игровой прогресс."""
    session = await _get_or_restore_session(user_id, db_pool)
    if session is None:
        saved = await load_active_battle(db_pool, user_id)
        if saved is None:
            return "missing"
        data = saved["session_data"]
        if isinstance(data, str):
            import json
            data = json.loads(data)
        if data.get("is_finished") or data.get("completion_result"):
            return "finished"
        level = int(saved["campaign_level"])
    else:
        if session.battle.is_finished or session.completion_result:
            return "finished"
        level = session.level

    sessions.remove(user_id)
    await delete_active_battle(db_pool, user_id)
    if level == 1:
        progress = await get_tutorial_progress(db_pool, user_id)
        if progress and progress.get("completed_at") is None:
            await set_tutorial_step(db_pool, user_id, "await_level1")
    return "cancelled"


@router.message(Command("cancel_battle", "cancelbattle", "cancel"))
async def cancel_battle_command(message: Message, db_pool):
    result = await _cancel_active_battle(message.from_user.id, db_pool)
    if result == "missing":
        return await message.answer("Активного боя нет.", reply_markup=main_menu())
    if result == "finished":
        return await message.answer("Бой уже завершён. Забери результат — отменять его нельзя.")
    await message.answer(
        "🚪 Бой отменён. Награды за него не начислены, а весь игровой прогресс сохранён. Можно начать уровень заново.",
        reply_markup=main_menu(),
    )


@router.callback_query(F.data == "battlecancel")
async def battle_cancel_prompt(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if s is None:
        return await c.answer("Активного боя нет.", show_alert=True)
    if s.battle.is_finished or s.completion_result:
        return await c.answer("Бой уже завершён. Его результат нужно получить.", show_alert=True)
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Да, отменить бой", callback_data="battlecancel:confirm")],
        [InlineKeyboardButton(text="↩️ Вернуться в бой", callback_data="battlecancel:back")],
    ])
    await c.answer()
    await _edit_message(
        c.message,
        "🚪 ОТМЕНИТЬ БОЙ?\n\n"
        "Бой будет закрыт без наград и без штрафов. Пройденные уровни, бойцы, "
        "монеты, экипировка и остальной прогресс сохранятся. Позже можно начать уровень заново.",
        reply_markup=markup,
    )


@router.callback_query(F.data.startswith("battlecancel:"))
async def battle_cancel_confirm(c: CallbackQuery, db_pool):
    action = c.data.split(":", 1)[1]
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if s is None:
        return await c.answer("Активного боя уже нет.", show_alert=True)
    if action == "back":
        await c.answer()
        if not s.placement_complete:
            return await _edit_message(c.message, _placement_text(s), reply_markup=_placement_keyboard(s))
        return await _edit_message(c.message, _battle_text(s) + "\n\nТвой ход:", reply_markup=_fighters_keyboard(s))
    if action != "confirm":
        return await c.answer("Неизвестное действие.", show_alert=True)
    if s.battle.is_finished or s.completion_result:
        return await c.answer("Завершённый бой нельзя отменить.", show_alert=True)

    if getattr(s, "mode", "") == "sandbox":
        sessions.remove(c.from_user.id)
        await c.answer("Песочница закрыта.")
        await _edit_message(c.message, "🧪 Песочница закрыта. Отправь /sandbox, чтобы начать новый тест.")
        return

    cancel_result = await _cancel_active_battle(c.from_user.id, db_pool)
    if cancel_result == "finished":
        return await c.answer("Завершённый бой нельзя отменить.", show_alert=True)
    if cancel_result == "missing":
        return await c.answer("Активного боя уже нет.", show_alert=True)
    await c.answer("Бой отменён. Прогресс сохранён.")
    await _edit_message(c.message, "🚪 Бой отменён. Твой игровой прогресс сохранён.")
    await c.message.answer("Главное меню:", reply_markup=main_menu())


@router.message(F.text=="Режимы")
@router.message(F.text=="Закрыто")  # совместимость со старой клавиатурой Telegram
async def modes_screen(message: Message, db_pool):
    player = await get_player(db_pool, message.from_user.id)
    unlocked = int(player["campaign_level"]) if player else 1
    await message.answer(
        "🎮 <b>РЕЖИМЫ</b>\n\nВыбери режим игры:",
        reply_markup=modes_keyboard(unlocked),
        parse_mode="HTML",
    )


def _pvp_placement_text(battle, user_id):
    own = battle.visible_units(user_id)
    lines = ["⚔️ <b>PvP · РАССТАНОВКА</b>", "", "Позиции соперника скрыты."]
    lines.append("Твоя команда:")
    for unit in own:
        lines.append(f"• {fighter_emoji(unit.fighter_name, '⚔️', unit.skin_name)} {unit.fighter_name} — {unit.current_health}/{unit.max_health} HP · клетка {unit.position}")
    lines.append("\nВыбери бойца, затем свободную клетку на своей половине поля.")
    return "\n".join(lines)


def _pvp_placement_markup(battle, user_id, selected_id=None):
    rows = []
    own_side = battle.side_for(user_id)
    allowed = battle.battle.PLAYER_POSITIONS if own_side == "player" else battle.battle.ENEMY_POSITIONS
    own = {u.position: u for u in battle.visible_units(user_id)}
    for row in range(5):
        buttons = []
        for col in range(5):
            pos = row * 5 + col + 1
            unit = own.get(pos)
            if unit:
                label = "📍" if unit.unit_id == selected_id else _unit_button_emoji(unit, battle.battle)
                callback = f"pvp:select:{unit.unit_id}"
            elif pos in allowed and selected_id is not None:
                label, callback = "＋", f"pvp:place:{selected_id}:{pos}"
            else:
                label, callback = "·", "pvp:noop"
            custom_emoji_id = (
                _unit_button_custom_emoji_id(unit, battle.battle)
                if unit is not None else None
            )
            if custom_emoji_id:
                # Показываем Premium Emoji бойца прямо на клетке поля.
                # Для выбранного бойца сохраняем маркер 📍 рядом с портретом.
                buttons.append(InlineKeyboardButton(
                    text="📍" if unit.unit_id == selected_id else "ㅤ",
                    icon_custom_emoji_id=custom_emoji_id,
                    callback_data=callback,
                ))
            else:
                buttons.append(InlineKeyboardButton(text=label, callback_data=callback))
        rows.append(buttons)
    rows.append([InlineKeyboardButton(text="✅ Подтвердить расстановку", callback_data="pvp:confirm")])
    rows.append([InlineKeyboardButton(text="🚪 Сдаться", callback_data="pvp:forfeit")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _pvp_unit_position(unit):
    positions = sorted(getattr(unit, "occupied_positions", ()) or ())
    if not positions:
        return "—"
    position = int(positions[0])
    return f"{(position - 1) // 5 + 1}.{(position - 1) % 5 + 1}"


def _pvp_battle_text(battle, user_id):
    from game.charge_status import get_charge_statuses
    from game.effect_display import format_effect_status

    own_side = battle.side_for(user_id)
    enemy_side = "enemy" if own_side == "player" else "player"
    own_charge = battle.battle.get_team_super_charge(own_side)
    enemy_charge = battle.battle.get_team_super_charge(enemy_side)
    current_id = battle.player_ids[0] if battle.turns.current_side == "player" else battle.player_ids[1]
    lines = [
        "⚔️ <b>PvP · БОЙ</b>",
        f"⭐ Супер твоей команды: {own_charge}% · Соперника: {enemy_charge}%",
        "Поле и состояние обеих команд обновляются после каждого действия.",
    ]

    enemy_id = battle.player_ids[0] if enemy_side == "player" else battle.player_ids[1]
    enemy_title = "🟥 КОМАНДА БОТА" if enemy_id in pvp_runtime.bot_players else "🟥 КОМАНДА СОПЕРНИКА"
    for side, title in ((own_side, "🟦 ТВОЯ КОМАНДА"), (enemy_side, enemy_title)):
        lines.append("\n" + title)
        units = sorted(
            (u for u in battle.battle.units.values() if u.side == side and not u.is_summon),
            key=lambda u: (u.position, u.unit_id),
        )
        if not units:
            lines.append("— бойцов нет —")
            continue
        for unit in units:
            alive = "☠️ " if not unit.is_alive else ""
            portrait = fighter_emoji(unit.fighter_name, "👤", unit.skin_name)
            position = _pvp_unit_position(unit)
            state = format_unit_state(unit)
            if unit.skin_name != "default" and unit.fighter_name in {"Вайт", "Честер"}:
                state = ""
            statuses = []
            if unit.rage_active:
                statuses.append("Ярость +10%")
            statuses.extend(get_charge_statuses(battle.battle, unit))
            for effect in unit.effects.values():
                label = format_effect_status(effect)
                if label:
                    statuses.append(label)
            for event in battle.battle.delayed_events:
                if event.get("target_id") == unit.unit_id:
                    kind = event.get("kind", "эффект")
                    remaining = max(0, int(event.get("remaining_rounds", 0)))
                    statuses.append(f"⏳ {kind} ({remaining})")
            skin = f" · {unit.skin_name}" if unit.skin_name != "default" else ""
            effect_text = " · Эффекты: " + ", ".join(statuses) if statuses else " · Эффекты: нет"
            lines.append(
                f"{alive}{portrait} <b>{unit.fighter_name}</b>{state}{skin} · "
                f"{emoji('health', '❤️')} {unit.current_health}/{unit.max_health} HP · клетка {position}{effect_text}"
            )

    turn_label = (
        "🟢 ТВОЙ ХОД" if current_id == user_id
        else ("🤖 ХОД БОТА" if current_id in pvp_runtime.bot_players else "⌛ ХОД СОПЕРНИКА")
    )
    lines.append("\n" + turn_label)
    if current_id == user_id:
        lines.append("Выбери своего бойца на поле кнопками ниже.")
    else:
        lines.append("Ожидай действия соперника. Можно просматривать бойцов на поле.")
    return "\n".join(lines)


def _pvp_battle_markup(battle, user_id):
    pending = {
        u.unit_id for u in battle.turns.get_pending_units()
        if battle.owns(user_id, u.unit_id)
    }
    can_act = (
        battle.player_ids[0 if battle.turns.current_side == "player" else 1] == user_id
        and not battle.finished
    )
    cells = {
        position: unit
        for unit in battle.battle.units.values()
        if unit.is_alive
        for position in unit.occupied_positions
    }
    rows = []
    for row in range(5):
        buttons = []
        for column in range(5):
            position = row * 5 + column + 1
            unit = cells.get(position)
            if unit is None:
                label, callback = "ㅤ", "pvp:noop"
            else:
                label = _unit_button_emoji(unit, battle.battle)
                if battle.owns(user_id, unit.unit_id) and can_act and unit.unit_id in pending:
                    callback = f"pvp:act:{unit.unit_id}"
                else:
                    callback = f"pvp:inspect:{unit.unit_id}"
            custom_emoji_id = (
                _unit_button_custom_emoji_id(unit, battle.battle)
                if unit is not None else None
            )
            if custom_emoji_id:
                buttons.append(InlineKeyboardButton(
                    text="ㅤ", icon_custom_emoji_id=custom_emoji_id, callback_data=callback
                ))
            else:
                buttons.append(InlineKeyboardButton(text=label, callback_data=callback))
        rows.append(buttons)
    if not can_act:
        # Ход соперника/бота будет передан автоматически, экран обновляется сам.
        pass
    if can_act:
        rows.append([InlineKeyboardButton(text="⏭ Завершить ход", callback_data="pvp:endturn")])
    rows.append([InlineKeyboardButton(text="🚪 Сдаться", callback_data="pvp:forfeit")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _pvp_publish_match(match, bot):
    battle = pvp_runtime.battles.get(match.match_id)
    if battle is None:
        return
    for uid in match.player_ids:
        if uid in pvp_runtime.bot_players:
            continue
        text = _pvp_placement_text(battle, uid)
        markup = _pvp_placement_markup(battle, uid)
        target = pvp_runtime.messages.get(uid)
        if target:
            try:
                await bot.edit_message_text(text, chat_id=target[0], message_id=target[1], reply_markup=markup, parse_mode="HTML")
                continue
            except Exception:
                pass
        message = await bot.send_message(uid, text, reply_markup=markup, parse_mode="HTML")
        pvp_runtime.attach_message(uid, uid, message.message_id, bot)


async def _pvp_refresh_match(match, bot):
    battle = pvp_runtime.battles.get(match.match_id)
    if battle is None:
        return
    for uid in match.player_ids:
        if uid in pvp_runtime.bot_players:
            continue
        target = pvp_runtime.messages.get(uid)
        if not target:
            continue
        if match.phase == "placement":
            text = _pvp_placement_text(battle, uid)
            markup = _pvp_placement_markup(battle, uid)
        elif match.phase == "battle":
            text = _pvp_battle_text(battle, uid)
            markup = _pvp_battle_markup(battle, uid)
        else:
            continue
        try:
            await bot.edit_message_text(text, chat_id=target[0], message_id=target[1], reply_markup=markup, parse_mode="HTML")
        except Exception:
            logger.debug("Не удалось обновить PvP-экран %s", uid, exc_info=True)


@router.callback_query(F.data == "pvp:search")
async def pvp_search(c: CallbackQuery, db_pool):
    pvp_runtime.db_pool = db_pool
    active_session = await _get_or_restore_session(c.from_user.id, db_pool)
    if active_session is not None:
        return await c.answer("Сначала заверши или отмени текущий бой.", show_alert=True)
    fighters = list(await get_team_battle_stats(db_pool, c.from_user.id))
    if not fighters:
        return await c.answer("Сначала собери команду из бойцов.", show_alert=True)
    if len(fighters) > 3:
        fighters = fighters[:3]
    try:
        result = await pvp_runtime.enqueue(c.from_user.id, fighters)
    except ValueError as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer()
    if result.status == "queued":
        message = await c.message.answer(
            "🔎 <b>ПОИСК СОПЕРНИКА</b>\n\nТы добавлен в очередь PvP. Ожидай второго игрока.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🤖 Тест против бота", callback_data="pvp:bot")],
                [InlineKeyboardButton(text="Отменить поиск", callback_data="pvp:cancelsearch")]
            ]), parse_mode="HTML",
        )
        pvp_runtime.attach_message(c.from_user.id, c.from_user.id, message.message_id, c.bot)
        return
    await _pvp_publish_match(result.match, c.bot)


@router.callback_query(F.data == "pvp:bot")
async def pvp_test_against_bot(c: CallbackQuery, db_pool):
    current_message = pvp_runtime.messages.get(c.from_user.id)
    if current_message is None or c.message is None or current_message[1] != c.message.message_id:
        return await c.answer("Эта кнопка поиска уже неактуальна.", show_alert=True)
    if not await pvp_runtime.cancel_search(c.from_user.id):
        return await c.answer("Поиск уже завершён или отменён.", show_alert=True)
    fighters = list(await get_team_battle_stats(db_pool, c.from_user.id))
    if not fighters:
        return await c.answer("Сначала собери команду из бойцов.", show_alert=True)
    async with db_pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT name, base_health, base_attack FROM fighters ORDER BY random() LIMIT 3"
        )
    bot_fighters = [
        {"name": str(row["name"]), "base_health": int(row["base_health"]),
         "base_attack": int(row["base_attack"]), "active_skin_name": "default",
         "weapon_damage_bonus": 0, "equipment_effects": []}
        for row in rows
    ]
    if not bot_fighters:
        return await c.answer("Не удалось собрать команду бота: каталог бойцов пуст.", show_alert=True)
    try:
        result = await pvp_runtime.enqueue_bot(c.from_user.id, fighters[:3], bot_fighters)
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    pvp_runtime.attach_message(c.from_user.id, c.from_user.id, c.message.message_id, c.bot)
    await c.answer("Соперник найден: бот 🤖")
    await _pvp_publish_match(result.match, c.bot)


@router.callback_query(F.data == "pvp:cancelsearch")
async def pvp_cancel_search(c: CallbackQuery):
    current_message = pvp_runtime.messages.get(c.from_user.id)
    if current_message is None or c.message is None or current_message[1] != c.message.message_id:
        return await c.answer("Эта кнопка поиска уже неактуальна.", show_alert=True)
    if await pvp_runtime.cancel_search(c.from_user.id):
        await c.answer("Поиск отменён.")
        return await _edit_message(c.message, "Поиск соперника отменён.")
    await c.answer("Поиск уже завершён или отменён.", show_alert=True)


@router.callback_query(F.data == "pvp:noop")
async def pvp_noop(c: CallbackQuery):
    await c.answer()


@router.callback_query(F.data.startswith("pvp:select:"))
async def pvp_select_placement_unit(c: CallbackQuery):
    current = pvp_runtime.get(c.from_user.id)
    if current is None:
        return await c.answer("PvP-матч не найден.", show_alert=True)
    match, battle = current
    if match.phase != "placement":
        return await c.answer("Расстановка завершена.", show_alert=True)
    unit_id = int(c.data.rsplit(":", 1)[1])
    if not battle.owns(c.from_user.id, unit_id):
        return await c.answer("Это не твой боец.", show_alert=True)
    target = pvp_runtime.messages.get(c.from_user.id)
    await c.answer()
    if target:
        await c.bot.edit_message_text(
            _pvp_placement_text(battle, c.from_user.id),
            chat_id=target[0], message_id=target[1],
            reply_markup=_pvp_placement_markup(battle, c.from_user.id, unit_id),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("pvp:place:"))
async def pvp_place_unit(c: CallbackQuery):
    try:
        _, _, unit_id, position = c.data.split(":")
        await pvp_runtime.place(c.from_user.id, int(unit_id), int(position))
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Позиция установлена.")
    current = pvp_runtime.get(c.from_user.id)
    if current:
        match, battle = current
        target = pvp_runtime.messages.get(c.from_user.id)
        if target:
            await c.bot.edit_message_text(
                _pvp_placement_text(battle, c.from_user.id),
                chat_id=target[0], message_id=target[1],
                reply_markup=_pvp_placement_markup(battle, c.from_user.id),
                parse_mode="HTML",
            )


@router.callback_query(F.data == "pvp:confirm")
async def pvp_confirm_placement(c: CallbackQuery):
    try:
        accepted, started, match = await pvp_runtime.confirm_placement(c.from_user.id)
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Расстановка подтверждена.")
    if started:
        await _pvp_refresh_match(match, c.bot)
        pvp_runtime.schedule_bot_turn(match)
    else:
        target = pvp_runtime.messages.get(c.from_user.id)
        if target:
            await c.bot.edit_message_text(
                "✅ Расстановка подтверждена. Ожидаем соперника…",
                chat_id=target[0], message_id=target[1],
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🚪 Сдаться", callback_data="pvp:forfeit")]
                ]),
            )


@router.callback_query(F.data.startswith("pvp:inspect:"))
async def pvp_inspect_unit(c: CallbackQuery):
    current = pvp_runtime.get(c.from_user.id)
    if current is None:
        return await c.answer("PvP-матч не найден.", show_alert=True)
    _, battle = current
    unit_id = int(c.data.rsplit(":", 1)[1])
    unit = battle.battle.get_unit(unit_id)
    if unit is None:
        return await c.answer("Боец больше не найден.", show_alert=True)
    side_label = "Твоя команда" if battle.owns(c.from_user.id, unit_id) else "Команда соперника"
    position = _pvp_unit_position(unit)
    status = "жив" if unit.is_alive else "выбыл"
    details = (
        f"{fighter_emoji(unit.fighter_name, '👤', unit.skin_name)} {unit.fighter_name} · {side_label}\n"
        f"❤️ {unit.current_health}/{unit.max_health} HP · клетка {position} · {status}"
    )
    if unit.effects:
        from game.effect_display import format_effect_status
        effects = [format_effect_status(effect) for effect in unit.effects.values()]
        effects = [value for value in effects if value]
        details += "\n" + ("Эффекты: " + ", ".join(effects) if effects else "Эффекты: нет")
    await c.answer(details, show_alert=True)


@router.callback_query(F.data.startswith("pvp:act:"))
async def pvp_choose_action(c: CallbackQuery):
    current = pvp_runtime.get(c.from_user.id)
    if current is None:
        return await c.answer("PvP-матч не найден.", show_alert=True)
    match, battle = current
    unit_id = int(c.data.rsplit(":", 1)[1])
    pending_ids = {u.unit_id for u in battle.turns.get_pending_units()}
    if (match.phase != "battle" or match.current_player_id != c.from_user.id
            or not battle.owns(c.from_user.id, unit_id) or unit_id not in pending_ids):
        return await c.answer("Сейчас этот боец не может действовать.", show_alert=True)
    unit = battle.battle.get_unit(unit_id)
    allies = battle.visible_units(c.from_user.id)
    enemies = battle.visible_units(match.opponent(c.from_user.id))
    rows = [
        [InlineKeyboardButton(text="⚔️ Атака", callback_data=f"pvp:attack:{unit_id}")],
        [InlineKeyboardButton(text="🛡 Защита", callback_data=f"pvp:defend:{unit_id}")],
        [InlineKeyboardButton(text="⭐ Супер", callback_data=f"pvp:super:{unit_id}")],
        [InlineKeyboardButton(text="↩️ Назад", callback_data="pvp:back")],
    ]
    await c.answer()
    target = pvp_runtime.messages.get(c.from_user.id)
    if target:
        await c.bot.edit_message_text(
            f"<b>{unit.fighter_name}</b> · {unit.current_health}/{unit.max_health} HP\nВыбери действие:",
            chat_id=target[0], message_id=target[1],
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML",
        )


async def _pvp_target_menu(c, unit_id, kind):
    current = pvp_runtime.get(c.from_user.id)
    if current is None:
        return await c.answer("PvP-матч не найден.", show_alert=True)
    match, battle = current
    if kind == "attack":
        actor = battle.battle.get_unit(int(unit_id))
        attack_type = battle.attack_type_for(actor) if actor else "normal"
        targets = get_available_targets(battle.battle, actor, attack_type=attack_type) if actor else []
    elif kind == "defend":
        targets = battle.visible_units(c.from_user.id)
    else:
        targets = battle.visible_units(match.opponent(c.from_user.id))
    rows = [[InlineKeyboardButton(
        text=f"{u.fighter_name} · {u.current_health}/{u.max_health} HP",
        callback_data=f"pvp:target:{kind}:{unit_id}:{u.unit_id}",
    )] for u in targets]
    rows.append([InlineKeyboardButton(text="↩️ Назад", callback_data=f"pvp:act:{unit_id}")])
    await c.answer()
    target = pvp_runtime.messages.get(c.from_user.id)
    if target:
        await c.bot.edit_message_text("Выбери цель:", chat_id=target[0], message_id=target[1],
                                      reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("pvp:attack:"))
async def pvp_attack_menu(c: CallbackQuery):
    unit_id = int(c.data.rsplit(":", 1)[1])
    current = pvp_runtime.get(c.from_user.id)
    if current is None:
        return await c.answer("PvP-матч не найден.", show_alert=True)
    match, battle = current
    unit = battle.battle.get_unit(unit_id)
    if unit is not None and unit.fighter_name == "Наджия":
        targets = get_available_targets(battle.battle, unit, attack_type="piercing")
        rows = [[InlineKeyboardButton(
            text=f"{u.fighter_name} · {u.current_health}/{u.max_health} HP",
            callback_data=f"pvp:nadjiya:vase:{unit_id}:{u.unit_id}",
        )] for u in targets]
        rows.append([InlineKeyboardButton(text="↩️ Назад", callback_data=f"pvp:act:{unit_id}")])
        await c.answer()
        target = pvp_runtime.messages.get(c.from_user.id)
        if target:
            await c.bot.edit_message_text("Выбери противника для вазы:", chat_id=target[0], message_id=target[1],
                                          reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        return
    if unit is not None and battle.attack_type_for(unit) == "all":
        try:
            result, shared, status = await pvp_runtime.act(c.from_user.id, unit_id, None)
        except (ValueError, RuntimeError) as exc:
            return await c.answer(str(exc), show_alert=True)
        await c.answer("Массовая атака выполнена.")
        current = pvp_runtime.get(c.from_user.id)
        if current:
            await _pvp_refresh_match(current[0], c.bot)
        return
    await _pvp_target_menu(c, unit_id, "attack")


@router.callback_query(F.data.startswith("pvp:nadjiya:vase:"))
async def pvp_nadjiya_vase(c: CallbackQuery):
    current = pvp_runtime.get(c.from_user.id)
    if current is None:
        return await c.answer("PvP-матч не найден.", show_alert=True)
    match, battle = current
    _, _, _, unit_id, vase_id = c.data.split(":")
    unit_id, vase_id = int(unit_id), int(vase_id)
    actor = battle.battle.get_unit(unit_id)
    vase = battle.battle.get_unit(vase_id)
    if actor is None or vase is None or not vase.is_alive or vase.side == actor.side:
        return await c.answer("Цель больше недоступна.", show_alert=True)
    vase_row, vase_col = divmod(vase.position - 1, 5)
    direction = -1 if actor.side == "player" else 1
    snake_targets = [
        u for u in get_available_targets(battle.battle, actor, attack_type="piercing")
        if not (
            (u.position - 1) % 5 == vase_col
            and ((u.position - 1) // 5 - vase_row) * direction >= 0
        )
    ]
    rows = [[InlineKeyboardButton(
        text=f"{u.fighter_name} · {u.current_health}/{u.max_health} HP",
        callback_data=f"pvp:nadjiya:snake:{unit_id}:{vase_id}:{u.unit_id}",
    )] for u in snake_targets]
    rows.append([InlineKeyboardButton(text="Только ваза", callback_data=f"pvp:nadjiya:snake:{unit_id}:{vase_id}:0")])
    if battle.battle.get_team_super_charge(actor.side) >= 100 and "silence" not in actor.effects:
        rows.append([InlineKeyboardButton(text="Супер вместо змеи", callback_data=f"pvp:nadjiya:super:{unit_id}:{vase_id}")])
    rows.append([InlineKeyboardButton(text="↩️ Назад", callback_data=f"pvp:attack:{unit_id}")])
    await c.answer()
    target = pvp_runtime.messages.get(c.from_user.id)
    if target:
        await c.bot.edit_message_text("Ваза выбрана. Выбери змею или примени супер:", chat_id=target[0], message_id=target[1],
                                      reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("pvp:nadjiya:snake:"))
async def pvp_nadjiya_snake(c: CallbackQuery):
    try:
        _, _, _, unit_id, vase_id, snake_id = c.data.split(":")
        result, battle, status = await pvp_runtime.act(
            c.from_user.id, int(unit_id), int(vase_id),
            secondary_target_id=int(snake_id) or None,
        )
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Ваза и змея применены!" if int(snake_id) else "Ваза применена!")
    current = pvp_runtime.get(c.from_user.id)
    if current:
        await _pvp_refresh_match(current[0], c.bot)


@router.callback_query(F.data.startswith("pvp:nadjiya:super:"))
async def pvp_nadjiya_super(c: CallbackQuery):
    try:
        _, _, _, unit_id, vase_id = c.data.split(":")
        result, battle, status = await pvp_runtime.act(
            c.from_user.id, int(unit_id), int(vase_id),
            followup_super_target_id=0,
        )
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Ваза брошена, супер Наджии применён!")
    current = pvp_runtime.get(c.from_user.id)
    if current:
        await _pvp_refresh_match(current[0], c.bot)


@router.callback_query(F.data.startswith("pvp:defend:"))
async def pvp_defend_menu(c: CallbackQuery):
    await _pvp_target_menu(c, int(c.data.rsplit(":", 1)[1]), "defend")


@router.callback_query(F.data.startswith("pvp:super:"))
async def pvp_super_menu(c: CallbackQuery):
    await _pvp_target_menu(c, int(c.data.rsplit(":", 1)[1]), "super")


@router.callback_query(F.data.startswith("pvp:target:"))
async def pvp_apply_action(c: CallbackQuery):
    try:
        _, _, kind, unit_id, target_id = c.data.split(":")
        unit_id, target_id = int(unit_id), int(target_id)
        if kind == "attack":
            result, battle, status = await pvp_runtime.act(c.from_user.id, unit_id, target_id)
        elif kind == "defend":
            result, battle, status = await pvp_runtime.defend(c.from_user.id, unit_id, target_id)
        elif kind == "super":
            result, battle, status = await pvp_runtime.super(c.from_user.id, unit_id, target_id)
        else:
            raise ValueError("Неизвестное действие.")
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Действие выполнено.")
    current = pvp_runtime.get(c.from_user.id)
    if current:
        match, _ = current
        await _pvp_refresh_match(match, c.bot)
    elif status == "finished":
        # Match cleanup has already happened; report through the retained object
        # handled by the runtime's completion notification.
        pass


@router.callback_query(F.data == "pvp:endturn")
async def pvp_end_turn(c: CallbackQuery):
    try:
        result, battle, status = await pvp_runtime.end_turn(c.from_user.id)
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Ход завершён.")
    current = pvp_runtime.get(c.from_user.id)
    if current:
        await _pvp_refresh_match(current[0], c.bot)


@router.callback_query(F.data == "pvp:back")
async def pvp_back_to_battle(c: CallbackQuery):
    current = pvp_runtime.get(c.from_user.id)
    if current is None:
        return await c.answer("PvP-матч не найден.", show_alert=True)
    match, battle = current
    await c.answer()
    target = pvp_runtime.messages.get(c.from_user.id)
    if target:
        await c.bot.edit_message_text(
            _pvp_battle_text(battle, c.from_user.id),
            chat_id=target[0], message_id=target[1],
            reply_markup=_pvp_battle_markup(battle, c.from_user.id), parse_mode="HTML",
        )


@router.callback_query(F.data == "pvp:forfeit")
async def pvp_forfeit(c: CallbackQuery):
    try:
        match = await pvp_runtime.forfeit(c.from_user.id)
    except ValueError as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Поражение засчитано.")
    await pvp_runtime.notify(match, pvp_runtime._result_text(match))
    await _edit_message(c.message, "🚪 Ты покинул PvP-матч. Тебе засчитано поражение.")


@router.message(F.text=="Команда")
async def team_screen(message:Message,db_pool):
    await _show_team_slots(message, db_pool, message.from_user.id)


async def _show_team_slots(message, db_pool, user_id: int, edit: bool = False):
    team = await get_team(db_pool, user_id)
    by_slot = {int(x["slot"]): x for x in team}
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    rows = []
    for slot in (1, 2, 3):
        item = by_slot.get(slot)
        label = f"Слот {slot}: {item['name']} (ур. {item['level']})" if item else f"Слот {slot}: — пусто"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"teamslot:{slot}")])
    text = f"{emoji('team', '🛡')} <b>ОСНОВНАЯ КОМАНДА</b>\n\nНажми на слот, чтобы выбрать бойца или освободить его."
    markup = InlineKeyboardMarkup(inline_keyboard=rows)
    if edit:
        await _edit_message(message, text, reply_markup=markup)
    else:
        await message.answer(text, reply_markup=markup, parse_mode="HTML")


@router.callback_query(F.data.startswith("teamslot:"))
async def team_slot_open(c: CallbackQuery, db_pool):
    slot = int(c.data.split(":", 1)[1])
    if slot not in (1, 2, 3):
        return await c.answer("Неизвестный слот.", show_alert=True)
    team = await get_team(db_pool, c.from_user.id)
    current = next((x for x in team if int(x["slot"]) == slot), None)
    owned = await get_owned_fighters(db_pool, c.from_user.id)
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    rows = []
    assigned_ids = {int(x["player_fighter_id"]) for x in team}
    for fighter in owned:
        fighter_id = int(fighter["player_fighter_id"])
        # В списке показываем всех бойцов, но занятые в других слотах помечаем и блокируем.
        occupied_elsewhere = fighter_id in assigned_ids and (current is None or fighter_id != int(current["player_fighter_id"]))
        label = (
            f"🔄 {fighter['name']} · поменять слот"
            if occupied_elsewhere else f"⚔️ {fighter['name']} · ур. {fighter['level']}"
        )
        fighter_emoji_id = EMOJI_IDS.get(
            SKIN_EMOJI.get(fighter.get("active_skin_name") or "")
            or FIGHTER_EMOJI.get(fighter["name"])
        )
        rows.append([InlineKeyboardButton(
            text=label,
            icon_custom_emoji_id=fighter_emoji_id,
            callback_data=f"teamchoose:{slot}:{fighter_id}",
        )])
    if current:
        rows.append([InlineKeyboardButton(text="🗑 Освободить слот", callback_data=f"teamclear:{slot}")])
    rows.append([InlineKeyboardButton(text="↩️ К слотам команды", callback_data="teamhome")])
    await c.answer()
    await _edit_message(
        c.message,
        f"{emoji('team', '🛡')} <b>СЛОТ {slot}</b>\nСейчас: {fighter_emoji(current['name'], '👤', current.get('active_skin_name')) if current else 'пусто'} {current['name'] if current else ''}\n\nВыбери бойца:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("teamchoose:"))
async def team_choose_callback(c:CallbackQuery,db_pool):
    try:
        _, slot, fighter_id = c.data.split(":")
        slot, fighter_id = int(slot), int(fighter_id)
        await set_team_slot(db_pool, c.from_user.id, slot, fighter_id)
    except (ValueError, RuntimeError) as e:
        return await c.answer(str(e), show_alert=True)
    await c.answer("Боец назначен в слот!")
    await _show_team_slots(c.message, db_pool, c.from_user.id, edit=True)


@router.callback_query(F.data.startswith("teamclear:"))
async def team_clear_callback(c:CallbackQuery, db_pool):
    try:
        slot = int(c.data.split(":", 1)[1])
        removed = await clear_team_slot(db_pool, c.from_user.id, slot)
    except (ValueError, RuntimeError) as e:
        return await c.answer(str(e), show_alert=True)
    await c.answer("Слот очищен." if removed else "Слот уже пуст.")
    await _show_team_slots(c.message, db_pool, c.from_user.id, edit=True)


@router.callback_query(F.data == "teamhome")
async def team_home_callback(c: CallbackQuery, db_pool):
    await c.answer()
    await _show_team_slots(c.message, db_pool, c.from_user.id, edit=True)


@router.message(F.text == "Продолжить бой")
async def continue_battle_handler(message: Message, db_pool):
    user_id = message.from_user.id
    logger.info("Получена команда продолжения боя от пользователя %s", user_id)
    try:
        session = await _get_or_restore_session(user_id, db_pool)
        if session is None:
            saved = await load_active_battle(db_pool, user_id)
            if saved is not None:
                return await message.answer(
                    "Нашёл сохранённый бой, но не смог восстановить его состояние. "
                    "Бой не удалён. Пришли ошибку из консоли запуска бота — по ней исправлю восстановление.",
                    reply_markup=main_menu(),
                )
            return await message.answer("Активного боя нет.", reply_markup=main_menu())

        if session.battle.is_finished:
            battle_message = await message.answer(_battle_text(session), parse_mode="HTML")
            return await _resolve_finished_battle(battle_message, user_id, db_pool, session)

        if not session.placement_complete:
            return await message.answer(
                _placement_text(session),
                reply_markup=_placement_keyboard(session),
                parse_mode="HTML",
            )

        await message.answer(
            _battle_text(session) + "\n\nТвой ход:",
            reply_markup=_fighters_keyboard(session),
            parse_mode="HTML",
        )
    except Exception:
        logger.exception("Ошибка обработчика 'Продолжить бой' для пользователя %s", user_id)
        await message.answer(
            "Не удалось открыть бой из-за внутренней ошибки. Сохранение не удалено. "
            "Пришли журнал консоли после нажатия кнопки.",
            reply_markup=main_menu(),
        )


@router.message(F.text=="Инвентарь")
async def inventory_screen(message:Message,db_pool):
    equipment=await get_equipment(db_pool,message.from_user.id)
    other_items=await get_inventory(db_pool,message.from_user.id)
    if not equipment and not other_items:
        return await message.answer(f"{emoji('inventory', '🎒')} Инвентарь пока пуст. Экипировку можно получить из Starr Drop и наград кампании.", parse_mode="HTML")
    rows=[]
    lines=[f"{emoji('inventory', '🎒')} <b>ИНВЕНТАРЬ ЭКИПИРОВКИ</b>", "Выбери предмет, чтобы посмотреть характеристики и улучшить его за монеты."]
    rarity={"common":"Обычное","rare":"Редкое","epic":"Эпическое"}
    for index, item in enumerate(equipment, start=1):
        stats=item["base_stats"] or {}
        if isinstance(stats,str):
            import json
            try: stats=json.loads(stats)
            except (TypeError,ValueError): stats={}
        key="attack" if item["equipment_type"]=="weapon" else "health"
        bonus=int(stats.get(key,0) or 0)
        slot="Оружие" if key=="attack" else "Броня"
        stat_text=f"+{bonus} к атаке" if key=="attack" else f"+{bonus} HP"
        equipped=" · надето" if item["is_equipped"] else ""
        rarity_text=rarity.get(item["rarity"],str(item["rarity"]))
        lines.append(f"• <b>{item['name']}</b> — {slot}, {rarity_text}: {stat_text}{equipped}")
        rows.append([InlineKeyboardButton(text=f"{item['name']} · {rarity_text} · #{index}"[:64],callback_data=f"bagitem:{item['player_equipment_id']}")])
    if other_items:
        lines.append("\n📦 Прочие предметы:")
        labels={"weapon":"Оружие","defense":"Броня","campaign":"Предмет кампании"}
        for item in other_items:
            lines.append(f"• {item['name']} ×{item['quantity']} — {labels.get(item['item_type'], 'Предмет')}")
            if item["description"]:
                lines.append(f"  {item['description']}")
    await message.answer("\n".join(lines),reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None,parse_mode="HTML")


async def _equipment_inventory_item_view(db_pool,user_id,item_id):
    items=await get_equipment(db_pool,user_id)
    item=next((x for x in items if int(x["player_equipment_id"])==item_id),None)
    if item is None:
        raise ValueError("Предмет не найден в инвентаре.")
    def as_dict(value):
        if isinstance(value,str):
            import json
            try: value=json.loads(value)
            except (TypeError,ValueError): value={}
        return value if isinstance(value,dict) else {}
    stats=as_dict(item["base_stats"])
    next_stats=as_dict(item["next_base_stats"])
    key="attack" if item["equipment_type"]=="weapon" else "health"
    stat_name="атаки" if key=="attack" else "HP"
    slot="Оружие" if key=="attack" else "Броня"
    rarity={"common":"Обычное","rare":"Редкое","epic":"Эпическое"}
    current=int(stats.get(key,0) or 0)
    item_icon = emoji("weapon" if item.get("equipment_type") == "weapon" else "armor", "⚔️" if item.get("equipment_type") == "weapon" else "🛡")
    lines=[f"{item_icon} {item['name']}",f"{slot} · {rarity.get(item['rarity'],item['rarity'])}",f"Характеристика: +{current} {stat_name}"]
    if item["is_equipped"]:
        owned=await get_owned_fighters(db_pool,user_id)
        fighter=next((f for f in owned if f["player_fighter_id"]==item["fighter_id"]),None)
        lines.append(f"Надето на: {fighter['name']}" if fighter else "Надето на бойце")
    else:
        lines.append("Не надето на бойца")
    effect=as_dict(item["effect"])
    if effect.get("name"):
        lines.append(f"Эффект: {effect['name']} (не меняется при улучшении)")
    keyboard=[]
    if item["has_next"]:
        next_value=int(next_stats.get(key,0) or 0)
        next_rarity=rarity.get(item["next_rarity"],item["next_rarity"])
        cost=250 if item["rarity"]=="common" else 400
        lines.extend(["",f"Следующая редкость: {next_rarity}",f"После улучшения: +{next_value} {stat_name}",f"Стоимость: {cost} {emoji('coins', '🪙')}"])
        keyboard.append([InlineKeyboardButton(text=f"Улучшить за {cost}",icon_custom_emoji_id=EMOJI_IDS.get("coins"),callback_data=f"upgrade:{item_id}")])
    else:
        lines.append("\nМаксимальная редкость достигнута.")
    keyboard.append([InlineKeyboardButton(text="↩️ Назад в инвентарь",callback_data="bagback")])
    return "\n".join(lines),InlineKeyboardMarkup(inline_keyboard=keyboard)


@router.callback_query(F.data.startswith("bagitem:"))
async def inventory_item_callback(c:CallbackQuery,db_pool):
    try:
        item_id=int(c.data.split(":",1)[1])
        text,keyboard=await _equipment_inventory_item_view(db_pool,c.from_user.id,item_id)
        await c.answer()
        await c.message.edit_text(text,reply_markup=keyboard)
    except (ValueError,RuntimeError) as e:
        await c.answer(str(e),show_alert=True)


@router.callback_query(F.data=="bagback")
async def inventory_back_callback(c:CallbackQuery,db_pool):
    equipment=await get_equipment(db_pool,c.from_user.id)
    rows=[]
    rarity={"common":"Обычное","rare":"Редкое","epic":"Эпическое"}
    for item in equipment:
        rows.append([InlineKeyboardButton(text=f"{item['name']} · {rarity.get(item['rarity'],item['rarity'])}"[:64],callback_data=f"bagitem:{item['player_equipment_id']}")])
    await c.answer()
    await _edit_message(c.message,f"{emoji('inventory', '🎒')} <b>ИНВЕНТАРЬ ЭКИПИРОВКИ</b>\nВыбери предмет:",reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None)


@router.message(F.text=="Экипировка")
async def equipment_screen(message:Message,db_pool):
    owned=await get_owned_fighters(db_pool,message.from_user.id)
    if not owned:
        return await message.answer("🥊 У тебя пока нет бойцов, которым можно назначить экипировку.")
    rows=[[InlineKeyboardButton(text=f"{fighter['name']} · выбрать", callback_data=f"gear_fighter:{fighter['player_fighter_id']}")]
          for fighter in owned]
    await message.answer(
        "🎒 ЭКИПИРОВКА\n\nВыбери бойца, которому хочешь назначить оружие или броню:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        parse_mode="HTML",
    )


async def _equipment_fighter_text(db_pool, user_id, fighter_id):
    owned=await get_owned_fighters(db_pool,user_id)
    fighter=next((f for f in owned if f["player_fighter_id"]==fighter_id),None)
    if fighter is None:
        raise ValueError("Боец не найден в твоей коллекции.")
    items=await get_equipment(db_pool,user_id)
    weapon=next((i for i in items if i["fighter_id"]==fighter_id and i["is_equipped"] and i["equipment_type"]=="weapon"),None)
    defense=next((i for i in items if i["fighter_id"]==fighter_id and i["is_equipped"] and i["equipment_type"]=="defense"),None)
    def item_label(item):
        if not item: return "— не надето —"
        rarity={"common":"Обычное","rare":"Редкое","epic":"Эпическое"}.get(item["rarity"],item["rarity"])
        stats=item["base_stats"] or {}
        if isinstance(stats,str):
            import json
            try: stats=json.loads(stats)
            except (TypeError,ValueError): stats={}
        bonus=""
        if stats:
            key="attack" if item["equipment_type"]=="weapon" else "health"
            if stats.get(key): bonus=f" (+{stats[key]} {'атаки' if key=='attack' else 'HP'})"
        return f"{item['name']} · {rarity}{bonus}"
    text=(f"{fighter_emoji(fighter['name'], '👤', fighter.get('active_skin_name'))} <b>ЭКИПИРОВКА: {fighter['name']}</b>\n\n"
          f"{emoji('weapon', '⚔️')} Оружие: {item_label(weapon)}\n"
          f"{emoji('armor', '🛡')} Броня: {item_label(defense)}\n\n"
          "Выбери слот, который хочешь заполнить или заменить.")
    keyboard=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Выбрать оружие", icon_custom_emoji_id=EMOJI_IDS.get("weapon"),callback_data=f"gear_slot:{fighter_id}:weapon")],
        [InlineKeyboardButton(text="Выбрать броню", icon_custom_emoji_id=EMOJI_IDS.get("armor"),callback_data=f"gear_slot:{fighter_id}:defense")],
        [InlineKeyboardButton(text="↩️ К списку бойцов",callback_data="gear_back")],
    ])
    return text,keyboard


@router.callback_query(F.data.startswith("gear_fighter:"))
async def equipment_fighter_callback(c:CallbackQuery,db_pool):
    try:
        fighter_id=int(c.data.split(":",1)[1])
        text,keyboard=await _equipment_fighter_text(db_pool,c.from_user.id,fighter_id)
        await c.answer()
        await _edit_message(c.message,text,reply_markup=keyboard)
    except (ValueError,RuntimeError) as e:
        await c.answer(str(e),show_alert=True)


@router.callback_query(F.data.startswith("gear_slot:"))
async def equipment_slot_callback(c:CallbackQuery,db_pool):
    try:
        _,fighter_id,slot_type=c.data.split(":")
        fighter_id=int(fighter_id)
        if slot_type not in ("weapon","defense"):
            raise ValueError("Неизвестный слот экипировки.")
        owned=await get_owned_fighters(db_pool,c.from_user.id)
        fighter=next((f for f in owned if f["player_fighter_id"]==fighter_id),None)
        if fighter is None:
            raise ValueError("Боец не найден в твоей коллекции.")
        items=await get_equipment(db_pool,c.from_user.id)
        available=[i for i in items if i["equipment_type"]==slot_type]
        slot_name="оружие" if slot_type=="weapon" else "броню"
        if not available:
            await c.answer(f"У тебя пока нет предметов: {slot_name}.",show_alert=True)
            return
        rarity={"common":"Обычное","rare":"Редкое","epic":"Эпическое"}
        stat_key="attack" if slot_type=="weapon" else "health"
        rows=[]
        detail_lines=[]
        for item in available:
            stats=item["base_stats"] or {}
            if isinstance(stats,str):
                import json
                try: stats=json.loads(stats)
                except (TypeError,ValueError): stats={}
            bonus=stats.get(stat_key,0)
            label=f"{item['name']} · {rarity.get(item['rarity'],item['rarity'])} · +{bonus} {'атаки' if stat_key=='attack' else 'HP'}"
            effect=item["effect"]
            if isinstance(effect,str):
                import json
                try: effect=json.loads(effect)
                except (TypeError,ValueError): effect={"name":effect}
            effect_name=effect.get("name") if isinstance(effect,dict) else None
            detail=f"• {item['name']}: +{bonus} {'атаки' if stat_key=='attack' else 'HP'}"
            if effect_name: detail+=f" · эффект: {effect_name}"
            if item["fighter_id"]==fighter_id and item["is_equipped"]:
                label="✅ " + label + " · надето"
                detail+=" · сейчас надето"
            elif item["is_equipped"] and item["fighter_id"] is not None and item["fighter_id"]!=fighter_id:
                current=next((f for f in owned if f["player_fighter_id"]==item["fighter_id"]),None)
                label="Перенести: " + label + (f" · с {current['name']}" if current else "")
                detail+=f" · сейчас у {current['name']}" if current else " · назначено другому бойцу"
            detail_lines.append(detail)
            rows.append([InlineKeyboardButton(text=label[:64],callback_data=f"equip:{item['player_equipment_id']}:{fighter_id}")])
        rows.append([InlineKeyboardButton(text="↩️ Назад к бойцу",callback_data=f"gear_fighter:{fighter_id}")])
        await c.answer()
        await c.message.edit_text(
            f"Выбери {slot_name} для бойца {fighter['name']}.\n\n"+
            "\n".join(detail_lines)+"\n\n"+
            "Если слот уже занят, новый предмет автоматически заменит предыдущий.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )
    except (ValueError,RuntimeError) as e:
        await c.answer(str(e),show_alert=True)


@router.callback_query(F.data=="gear_back")
async def equipment_back_callback(c:CallbackQuery,db_pool):
    owned=await get_owned_fighters(db_pool,c.from_user.id)
    rows=[[InlineKeyboardButton(text=f"{fighter['name']} · выбрать",callback_data=f"gear_fighter:{fighter['player_fighter_id']}")]
          for fighter in owned]
    await c.answer()
    await c.message.edit_text(
        "🎒 ЭКИПИРОВКА\n\nВыбери бойца, которому хочешь назначить оружие или броню:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None,
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("equip:"))
async def equip_callback(c:CallbackQuery,db_pool):
    try:
        _,item_id,fighter_id=c.data.split(":")
        fighter_id=int(fighter_id)
        await equip_item(db_pool,c.from_user.id,int(item_id),fighter_id)
        text,keyboard=await _equipment_fighter_text(db_pool,c.from_user.id,fighter_id)
        await c.answer("Экипировка надета!")
        await _edit_message(c.message,text,reply_markup=keyboard)
    except (ValueError,RuntimeError) as e:
        await c.answer(str(e),show_alert=True)

@router.callback_query(F.data.startswith("upgrade:"))
async def upgrade_callback(c:CallbackQuery,db_pool):
    try:
        item_id=int(c.data.split(":",1)[1])
        rarity,balance=await upgrade_equipment(db_pool,c.from_user.id,item_id)
        text,keyboard=await _equipment_inventory_item_view(db_pool,c.from_user.id,item_id)
        await c.answer(f"Улучшено до {rarity}! Остаток: {balance} 🪙",show_alert=True)
        await c.message.edit_text(text,reply_markup=keyboard)
    except (ValueError,InsufficientFundsError) as e:
        await c.answer(str(e),show_alert=True)

@router.message(F.text=="Награды")
async def rewards_screen(message:Message,db_pool):
    stats=await get_daily_stats(db_pool,message.from_user.id)
    wins=stats["wins"] if stats else 0
    daily_pending=await get_pending_daily_starr_drops(db_pool,message.from_user.id)
    campaign_pending=await get_pending_campaign_starr_drops(db_pool,message.from_user.id)
    from aiogram.types import InlineKeyboardMarkup,InlineKeyboardButton
    rows=[]
    for drop in daily_pending[:3]:
        data=drop["reward_data"] or {}
        win_number=data.get("win") if isinstance(data,dict) else None
        label=f"Открыть ежедневный Starr Drop · победа {win_number}" if win_number else "Открыть ежедневный Starr Drop"
        rows.append([InlineKeyboardButton(text=label,callback_data=f"daily_drop:{drop['drop_id']}")])
    for drop in campaign_pending[:50]:
        data=drop["reward_data"] or {}
        level=data.get("level") if isinstance(data,dict) else None
        if drop.get("reward_type") == "shop":
            label = "Открыть купленный Starr Drop"
        elif drop.get("reward_type") == "trophy_road":
            milestone = data.get("milestone") if isinstance(data, dict) else None
            label = f"Открыть Starr Drop · дорожка трофеев {milestone}" if milestone else "Открыть Starr Drop · дорожка трофеев"
        else:
            label=f"Открыть Starr Drop · уровень {level}" if level else "Открыть Starr Drop кампании"
        rows.append([InlineKeyboardButton(text=label,callback_data=f"campaign_drop:{drop['drop_id']}")])
    text=(f"{emoji('starr_drop', '🎁')} <b>НАГРАДЫ</b>\nПобеды сегодня: {wins}\n"
          f"Победы с ежедневным Starr Drop: {min(wins, 3)}/3\n"
          f"Неоткрытые ежедневные Starr Drop: {len(daily_pending)}\n"
          f"Неоткрытые Starr Drop кампании, боя и магазина: {len(campaign_pending)}")
    await message.answer(text,reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None,parse_mode="HTML")


def _starr_drop_reward_text(reward):
    if reward["type"]=="fighter":
        return f"🎉 Новый боец: {escape(str(reward['name']))}!"
    if reward["type"]=="equipment":
        rarity_names={"common":"обычная","rare":"редкая","epic":"эпическая"}
        rarity=escape(str(rarity_names.get(reward["rarity"],reward["rarity"])))
        effect = reward.get("effect")
        effect_text = f"\nЭффект: {escape(str(effect['name']))}" if isinstance(effect, dict) and effect.get("name") else ""
        equipment_icon = emoji(
            "weapon" if reward.get("equipment_type") == "weapon" else "armor",
            "⚔️" if reward.get("equipment_type") == "weapon" else "🛡",
        )
        return f"{equipment_icon} <b>Новая экипировка: {escape(str(reward['name']))} — {rarity}!</b>{effect_text}\nОткрой раздел «Экипировка», чтобы назначить предмет бойцу."
    if reward["type"] == "coins":
        return f"🎉 Ты получил {reward['amount']} монет!"
    if reward["type"] == "gems":
        return f"🎉 Ты получил {reward['amount']} гемов!"
    if reward["type"] == "skin":
        return f"🎉 Новый скин: {escape(str(reward['name']))} для бойца {escape(str(reward['fighter_name']))}!"
    return "🎉 Награда получена!"


@router.callback_query(F.data.startswith("daily_drop:"))
async def daily_drop_callback(c:CallbackQuery,db_pool):
    import logging
    logger = logging.getLogger(__name__)
    try:
        drop_id=int(c.data.split(":",1)[1])
    except (ValueError, TypeError):
        return await c.answer("Не удалось определить Starr Drop.",show_alert=True)
    # Подтверждаем нажатие до обращения к БД, чтобы Telegram не оставлял кнопку в ожидании.
    await c.answer("Открываю Starr Drop…")
    try:
        reward=await open_campaign_starr_drop(db_pool,c.from_user.id,drop_id)
        await c.message.answer(_starr_drop_reward_text(reward),reply_markup=main_menu(),parse_mode="HTML")
    except Exception:
        logger.exception("Не удалось открыть ежедневный Starr Drop: user_id=%s drop_id=%s", c.from_user.id, drop_id)
        if c.message:
            await c.message.answer("Не удалось открыть Starr Drop из-за ошибки. Награда не должна быть потеряна. Попробуй ещё раз через раздел «Награды».")


@router.callback_query(F.data.startswith("campaign_drop:"))
async def campaign_drop_callback(c:CallbackQuery,db_pool):
    import logging
    logger = logging.getLogger(__name__)
    try:
        drop_id=int(c.data.split(":",1)[1])
    except (ValueError, TypeError):
        return await c.answer("Не удалось определить Starr Drop.",show_alert=True)
    # Подтверждаем нажатие до обращения к БД, чтобы Telegram не оставлял кнопку в ожидании.
    await c.answer("Открываю Starr Drop…")
    try:
        reward=await open_campaign_starr_drop(db_pool,c.from_user.id,drop_id)
        await c.message.answer(_starr_drop_reward_text(reward),reply_markup=main_menu(),parse_mode="HTML")
    except Exception:
        logger.exception("Не удалось открыть кампанийный Starr Drop: user_id=%s drop_id=%s", c.from_user.id, drop_id)
        if c.message:
            await c.message.answer("Не удалось открыть Starr Drop из-за ошибки. Награда не должна быть потеряна. Попробуй ещё раз через раздел «Награды».")
