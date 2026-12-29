"""Единый каталог Telegram Premium Emoji для BrawlFights."""
from html import escape

EMOJI_IDS = {
    # Интерфейс и ресурсы
    "health": "5235699626429951745",
    "trophy": "5271932881072039461",
    "claimed": "5271599754818627796",
    "league_bronze": "5427309258649676444",
    "league_silver": "5427050272121727404",
    "league_gold": "5427396278982064848",
    "league_diamond": "5427217921875159266",
    "attack": "5233318900287977547",
    "defense_ability": "5235715663837833499",
    "super": "5233269929070865522",
    "heal": "5235524396059240969",
    "defeat": "5233292061037341778",
    "charge": "5235854313972084723",
    "coins": "5233300397568864998",
    "gems": "5235980800758952969",
    "empty_cell": "5235910861511503953",
    "starr_drop": "5233306127055238901",
    "victory": "5233502243851905715",
    "inventory": "5235870548948463727",
    "shop": "5233572140149683747",
    "campaign": "5233269598358383172",
    "team": "5233436127125349445",
    "weapon": "5235706412478275465",
    "armor": "5235610402779346468",
    # Роботы
    "robot_boxer": "5235951865564276042",
    "robot_boxer2": "5235951865564276042",
    "robot_shooter": "5235482129286083865",
    "robot_shooter2": "5235482129286083865",
    "robot_dog": "5235530524977570986",
    "robot_boss": "5235502856798251142",
    "kaiju": "5235841098357711929",
    "robot_pie": "5235595250134725961",
    "robot_past": "5235751844642333496",
    # Статусы и эффекты
    "poison": "5235871678524862328",
    "stun": "5235677185225831962",
    "damage_reduction": "5235748241164772784",
    "damage_boost": "5233345176897892050",
    "dodge": "5235520268595669102",
    "vulnerability": "5235482507243202920",
    "shield": "5235607134309229190",
    "damage_intercept": "5235693098079659304",
    "vampirism": "5235938319237425660",
    "venom_shield": "5235611004074762650",
    "reflect": "5235783936637971148",
    "negative_immunity": "5235880105250696843",
    "silence": "5235963264407482335",
    "freeze": "5294292807232565799",
    "vince_mark": "5296775663401875050",
    "volt_level": "5294425646276062725",
    # Бойцы и скины
    "shelly": "5235686707168326327",
    "shelly_bandit": "5233598232076004762",
    "poco": "5235904526434741430",
    "poco_phantom": "5235942609909756887",
    "piper": "5235769307979362972",
    "piper_pink": "5235512529064600174",
    "mortis": "5235586350962485537",
    "mortis_theatre": "5235442881874929724",
    "eve": "5235460461176073805",
    "eve_egg": "5235657084778882405",
    "eve_apple": "5235591917240102089",
    "frank": "5235659713298870621",
    "frank_beach": "5235704234929859899",
    "dynamike": "5235895326614793501",
    "dynamike_wizard": "5235950985095982421",
    "tick": "5235989017031390742",
    "tick_headless": "5235501216120746147",
    "tick_egg": "5235764166903506085",
    "el_primo": "5235895940795115102",
    "el_primo_vamp": "5233242875071870063",
    # Новые бойцы
    "nadjiya_snake": "5296280410722972630",
    "byron": "5296429347303893524",
    "lou": "5296320156350328837",
    "nadjiya": "5296540032906080126",
    "vince": "5294486192430035740",
    "spike": "5296329450659558681",
    "volt": "5294366521756264714",
    "chester": "5296636631015535664",
    # Авторские бойцы
    "white": "5294034374755398759",
    "icy": "5296757371136159543",
    "sky": "5296663358597016300",
    "frank_holiday": "5291840196222931487",
    "santamike": "5299013800924564511",
    "tick_snowman": "5296546720170137722",
    "byron_beach": "5296737343703660186",
    "lou_bandit": "5298947134442219632",
    "nadjiya_cold_blooded": "5296569195734024571",
    "lou_cactus": "5240320165131855523",
    "shelly_star": "5289676434648880161",
    "el_primo_rudo": "5341733877817845074",
    "poco_starr": "5312246758372310545",
    "spike_logmas": "5294467964588807795",
    "volt_secret_agent": "5298608953012299069",
    "chester_dark": "5296243418169655099",
    "white_coffee": "5298994357607640362",
    "icy_penguin": "5298830444475753921",
    "sky_roller": "5298556236583711827",
}

FIGHTER_EMOJI = {
    "Шелли": "shelly", "Пайпер": "piper", "Поко": "poco",
    "Мортис": "mortis", "Ева": "eve", "Фрэнк": "frank",
    "Динамайк": "dynamike", "Тик": "tick", "Эль Примо": "el_primo",
    "Робот-боксёр": "robot_boxer", "Робот-боксёр 2": "robot_boxer2",
    "Робот в мусорке": "robot_boxer",
    "Робот-стрелок": "robot_shooter", "Робот-стрелок 2": "robot_shooter2",
    "Робот-собачка": "robot_dog", "Робот-босс": "robot_boss",
    "Кайдзю": "kaiju", "Робот-пирог": "robot_pie",
    "Робот из прошлого": "robot_past",
    "Старр Дроп": "starr_drop", "Змея Наджии":"nadjiya_snake",
    "Байрон": "byron", "Лу": "lou", "Наджия": "nadjiya",
    "Винс": "vince", "Спайк": "spike", "Вольт": "volt",
    "Честер": "chester", "Вайт": "white", "Айси": "icy", "Скай": "sky",
}

SKIN_EMOJI = {
    "Бандитка Шелли": "shelly_bandit", "Бандитка": "shelly_bandit",
    "Фантом Поко": "poco_phantom", "Фантом": "poco_phantom",
    "Розовая Пайпер": "piper_pink", "Розовая пайпер": "piper_pink",
    "Театральный Мортис": "mortis_theatre", "Театральный мортис": "mortis_theatre",
    "Яблочная Ева": "eve_apple", "Яблочная ева": "eve_apple",
    "Пляжный Фрэнк": "frank_beach", "Пляжный фрэнк": "frank_beach",
    "Волшебник Динамайк": "dynamike_wizard", "Волшебник динамайк": "dynamike_wizard",
    "Взрывной волшебник Диномайк": "dynamike_wizard", "Взрывной волшебник диномайк": "dynamike_wizard",
    "Яичный Тик": "tick_egg", "Яичный тик": "tick_egg",
    "ВампРимо": "el_primo_vamp", "Вампримо": "el_primo_vamp",
    "Праздничный Фрэнк": "frank_holiday",
    "Сантамайк": "santamike",
    "Снеговик Тик": "tick_snowman",
    "Пляжный Байрон": "byron_beach",
    "Бандит Лу": "lou_bandit",
    "Хладнокровная Наджия": "nadjiya_cold_blooded",
    "Звёздная Шелли": "shelly_star",
    "Звездная Шелли": "shelly_star",
    "Эль Рудо Примо": "el_primo_rudo",
    "Поко Старр": "poco_starr",
    "Бревновогодний Спайк": "spike_logmas",
    "Секретный Агент Вольт": "volt_secret_agent",
    "Темный Честер": "chester_dark",
    "Кофейный Вайт": "white_coffee",
    "Пингвиненок Айси": "icy_penguin",
    "Роликовая Скай": "sky_roller",
}

def emoji(name: str, fallback: str = "⭐") -> str:
    value = EMOJI_IDS.get(name)
    return f'<tg-emoji emoji-id="{value}">{escape(fallback)}</tg-emoji>' if value else escape(fallback)

def fighter_emoji(name: str, fallback: str = "👤", skin_name: str | None = None) -> str:
    # Турель Айси использует обычный Telegram emoji, не Premium Emoji.
    if name == "Снежная турель":
        return "⛄"
    key = SKIN_EMOJI.get(skin_name or "") or FIGHTER_EMOJI.get(name, "")
    if name == "Тик" and skin_name and "без головы" in skin_name.lower():
        key = "tick_headless"
    return emoji(key, fallback)

def has_custom_emoji(text: str) -> bool:
    return "<tg-emoji " in text
