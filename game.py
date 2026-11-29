"""BUSINESS EMPIRE — правила гри.

Тут немає мережі й браузера, тому правила можна перевіряти тестами окремо.
Зараз: параметри режимів (етап 1), кімнати та лобі (етап 3), поля (етап 4),
хід гравця (етап 5), розширення, ліцензії й застава (етап 6), аукціони та
обмін (етап 7), картки, борги й банкрутство (етап 8), збереження в базі (етап 9).
У грі немає будинків і готелів — лише розширення, Corporation і ліцензії.
"""
import dataclasses
import json
import math
import secrets
import threading
import logging
import time
from dataclasses import dataclass, field

# ---------- Режими ----------

STANDARD = "standard"
QUICK = "quick"

MIN_PLAYERS = 2
MAX_PLAYERS = 4

# Таймери, секунди
TURN_SECONDS = 90           # лише в режимі «З таймером»
AUCTION_BID_SECONDS = 20    # в обох режимах
TRADE_REPLY_SECONDS = 30    # в обох режимах
DEBT_SECONDS = 90           # лише в режимі «З таймером»

MODES = {
    STANDARD: {
        "label": "Стандартний",
        "board_size": 40,
        "start_capital_options": (1500, 1200),
        "pass_start": 150,
        "round_limit": {2: 60, 3: 45, 4: 45},
        "levels": ("expansion_1", "expansion_2", "corporation"),
        "licenses": {"expansion": 16, "corporation": 12},
    },
    QUICK: {
        "label": "Швидкий",
        "board_size": 32,
        "start_capital_options": (1200, 800),
        "pass_start": 150,
        "round_limit": {2: 35, 3: 25, 4: 25},
        "levels": ("expansion_1", "corporation"),
        "licenses": None,  # у швидкому режимі ліміту немає
    },
}


def round_limit(mode, players):
    if not MIN_PLAYERS <= players <= MAX_PLAYERS:
        raise ValueError(f"Гра розрахована на {MIN_PLAYERS}–{MAX_PLAYERS} гравців")
    return MODES[mode]["round_limit"][players]


# ---------- Поля (затверджено на етапі 1) ----------

GROUPS = {
    "brown":     {"label": "Коричнева",   "color": "#8b5a2b", "symbol": "●"},
    "lightblue": {"label": "Блакитна",    "color": "#38bdf8", "symbol": "▲"},
    "turquoise": {"label": "Бірюзова",    "color": "#14b8a6", "symbol": "▲"},
    "pink":      {"label": "Рожева",      "color": "#ec4899", "symbol": "■"},
    "orange":    {"label": "Помаранчева", "color": "#f97316", "symbol": "◆"},
    "red":       {"label": "Червона",     "color": "#dc2626", "symbol": "★"},
    "yellow":    {"label": "Жовта",       "color": "#eab308", "symbol": "✚"},
    "green":     {"label": "Зелена",      "color": "#16a34a", "symbol": "♣"},
    "darkblue":  {"label": "Темно-синя",  "color": "#1e40af", "symbol": "♠"},
}

# Типи клітинок
START, CHANCE, EVENT, TAX, FINE = "start", "chance", "event", "tax", "fine"
CHECK, FORUM, GO_TO_CHECK = "check", "forum", "go_to_check"
BUSINESS, TRANSPORT, UTILITY = "business", "transport", "utility"


def _biz(name, group, price, step, *rents):
    """Підприємство. rents: стандартний режим — база, розш. 1, розш. 2, Corporation;
    швидкий — база, розш. 1, Corporation. Повна група без розширень = база × 2."""
    return {"type": BUSINESS, "name": name, "group": group, "price": price,
            "step": step, "rents": list(rents)}


def _cell(type_, name, **extra):
    return {"type": type_, "name": name, **extra}


_STANDARD_CELLS = [
    _cell(START, "Старт"),
    _biz("Продуктова крамниця", "brown", 70, 40, 20, 70, 175, 315),
    _cell(CHANCE, "Можливість"),
    _biz("Мінімаркет", "brown", 80, 40, 20, 80, 200, 360),
    _cell(TAX, "Податок на прибуток", amount=150),
    _cell(TRANSPORT, "Автоперевізник", price=200),
    _biz("Супермаркет", "lightblue", 110, 60, 30, 110, 275, 495),
    _cell(EVENT, "Економічна подія"),
    _biz("Гіпермаркет", "lightblue", 120, 60, 30, 120, 300, 540),
    _biz("Торговий центр", "lightblue", 130, 70, 35, 130, 325, 585),
    _cell(CHECK, "Податкова перевірка"),
    _biz("Складський комплекс", "pink", 150, 80, 40, 150, 375, 675),
    _cell(UTILITY, "Водоканал", price=150),
    _biz("Сортувальний центр", "pink", 160, 80, 40, 160, 400, 720),
    _biz("Логістична компанія", "pink", 170, 90, 45, 170, 425, 765),
    _cell(TRANSPORT, "Залізничний оператор", price=200),
    _biz("Деревообробний комбінат", "orange", 190, 100, 50, 190, 475, 855),
    _cell(CHANCE, "Можливість"),
    _biz("Меблева фабрика", "orange", 200, 100, 50, 200, 500, 900),
    _biz("Будівельна компанія", "orange", 210, 110, 55, 210, 525, 945),
    _cell(FORUM, "Бізнес-форум"),
    _biz("Металургійний завод", "red", 230, 120, 60, 230, 575, 1035),
    _cell(EVENT, "Економічна подія"),
    _biz("Машинобудівний завод", "red", 240, 120, 60, 240, 600, 1080),
    _biz("Автомобільний завод", "red", 250, 130, 65, 250, 625, 1125),
    _cell(TRANSPORT, "Морський порт", price=200),
    _biz("Сонячна електростанція", "yellow", 270, 140, 70, 270, 675, 1215),
    _biz("Вітропарк", "yellow", 280, 140, 70, 280, 700, 1260),
    _cell(UTILITY, "Інтернет-провайдер", price=150),
    _biz("Енергетичний холдинг", "yellow", 290, 150, 75, 290, 725, 1305),
    _cell(GO_TO_CHECK, "Виклик на перевірку"),
    _biz("IT-компанія", "green", 310, 160, 80, 310, 775, 1395),
    _biz("Дата-центр", "green", 320, 160, 80, 320, 800, 1440),
    _cell(CHANCE, "Можливість"),
    _biz("Завод електроніки", "green", 340, 170, 85, 340, 850, 1530),
    _cell(TRANSPORT, "Вантажний аеропорт", price=200),
    _cell(EVENT, "Економічна подія"),
    _biz("Комерційний банк", "darkblue", 370, 190, 95, 370, 925, 1665),
    _cell(FINE, "Штраф регулятора", amount=100),
    _biz("Інвестиційна компанія", "darkblue", 400, 200, 100, 400, 1000, 1800),
]

_QUICK_CELLS = [
    _cell(START, "Старт"),
    _biz("Супермаркет", "turquoise", 80, 40, 30, 160, 400),
    _cell(CHANCE, "Можливість"),
    _biz("Торговий центр", "turquoise", 100, 50, 40, 200, 500),
    _cell(TAX, "Податок на прибуток", amount=150),
    _biz("Склад", "pink", 120, 60, 50, 240, 600),
    _biz("Служба доставки", "pink", 130, 70, 50, 260, 650),
    _biz("Логістичний центр", "pink", 140, 70, 55, 280, 700),
    _cell(CHECK, "Податкова перевірка"),
    _biz("Меблева фабрика", "orange", 170, 90, 70, 340, 850),
    _cell(TRANSPORT, "Автобусний перевізник", price=180),
    _biz("Будівельна компанія", "orange", 180, 90, 70, 360, 900),
    _cell(EVENT, "Економічна подія"),
    _biz("Автомобільний завод", "orange", 200, 100, 80, 400, 1000),
    _cell(UTILITY, "Водоканал", price=140),
    _cell(CHANCE, "Можливість"),
    _cell(FORUM, "Бізнес-форум"),
    _biz("Сонячна електростанція", "yellow", 220, 110, 90, 440, 1100),
    _cell(EVENT, "Економічна подія"),
    _biz("Гідроелектростанція", "yellow", 230, 120, 90, 460, 1150),
    _biz("Енергетична компанія", "yellow", 250, 130, 100, 500, 1250),
    _cell(TRANSPORT, "Авіакомпанія", price=180),
    _cell(CHANCE, "Можливість"),
    _cell(UTILITY, "Теплова мережа", price=140),
    _cell(GO_TO_CHECK, "Виклик на перевірку"),
    _biz("IT-студія", "green", 270, 140, 110, 540, 1350),
    _biz("Дата-центр", "green", 280, 140, 110, 560, 1400),
    _cell(EVENT, "Економічна подія"),
    _biz("Завод електроніки", "green", 300, 150, 120, 600, 1500),
    _biz("Страхова компанія", "darkblue", 330, 170, 130, 660, 1650),
    _cell(FINE, "Штраф регулятора", amount=100),
    _biz("Фондова біржа", "darkblue", 360, 180, 145, 720, 1800),
]

TRANSPORT_RENT = {STANDARD: [60, 120, 240, 440], QUICK: [80, 240]}   # за 1, 2, … компанії
UTILITY_MULT = {STANDARD: [10, 24], QUICK: [14, 30]}                 # сума кубиків × …

BOARDS = {STANDARD: _STANDARD_CELLS, QUICK: _QUICK_CELLS}

# Значок кожної клітинки за назвою (однакові назви в обох полях мають однаковий значок)
ICONS = {
    "Старт": "🏁", "Можливість": "🍀", "Економічна подія": "📰",
    "Податок на прибуток": "💸", "Штраф регулятора": "🧾",
    "Податкова перевірка": "🔍", "Бізнес-форум": "☕", "Виклик на перевірку": "🚨",
    "Продуктова крамниця": "🥖", "Мінімаркет": "🛒", "Супермаркет": "🏪",
    "Гіпермаркет": "🛍️", "Торговий центр": "🏬",
    "Складський комплекс": "📦", "Склад": "📦", "Сортувальний центр": "🏷️",
    "Логістична компанія": "🚛", "Логістичний центр": "🚛", "Служба доставки": "🛵",
    "Деревообробний комбінат": "🪵", "Меблева фабрика": "🛋️", "Будівельна компанія": "🏗️",
    "Металургійний завод": "🏭", "Машинобудівний завод": "⚙️", "Автомобільний завод": "🚗",
    "Сонячна електростанція": "☀️", "Вітропарк": "🌬️", "Гідроелектростанція": "🌊",
    "Енергетичний холдинг": "⚡", "Енергетична компанія": "⚡",
    "IT-компанія": "💻", "IT-студія": "💻", "Дата-центр": "🗄️", "Завод електроніки": "📱",
    "Комерційний банк": "🏦", "Інвестиційна компанія": "💼",
    "Страхова компанія": "☂️", "Фондова біржа": "📈",
    "Автоперевізник": "🚚", "Залізничний оператор": "🚆", "Морський порт": "⚓",
    "Вантажний аеропорт": "✈️", "Автобусний перевізник": "🚌", "Авіакомпанія": "✈️",
    "Водоканал": "💧", "Інтернет-провайдер": "📶", "Теплова мережа": "🔥",
}


MORTGAGE_RATE = 0.55   # застава: банк дає 55% від ціни + вкладеного в розширення
MORTGAGE_ROUNDS = 1    # за скільки кіл треба викупити, інакше фірма йде банку
SELL_RATE = 0.50       # продаж розширення банку: половина кроку


def mortgage_value(price, invested=0):
    """Скільки дає банк під заставу (і скільки коштує викуп)."""
    return math.ceil((price + invested) * MORTGAGE_RATE - 1e-9)


def board_data(mode):
    """Поле для браузера: клітинки з номерами 1…N, групи й правила оренди."""
    cells = []
    for i, c in enumerate(BOARDS[mode]):
        cell = {"pos": i + 1, "icon": ICONS.get(c["name"], ""), **c}
        if "price" in c:
            cell["mortgage"] = mortgage_value(c["price"])
        if "step" in c:
            cell["sell"] = int(c["step"] * SELL_RATE)
        cells.append(cell)
    return {
        "mode": mode,
        "size": len(cells),
        "cells": cells,
        "groups": GROUPS,
        "transport_rent": TRANSPORT_RENT[mode],
        "utility_mult": UTILITY_MULT[mode],
        "levels": list(MODES[mode]["levels"]),
        "licenses": MODES[mode]["licenses"],
        "pass_start": MODES[mode]["pass_start"],
        "mortgage_rate": MORTGAGE_RATE,
        "mortgage_rounds": MORTGAGE_ROUNDS,
        "cards": {deck: [c["text"] for c in cards] for deck, cards in CARDS.items()},
    }


# ---------- Картки (етап 1, «Картки») ----------

CARDS = {
    CHANCE: [
        {"id": "c_invest", "text": "Інвестиції: отримайте 100 $"},
        {"id": "c_contract", "text": "Вигідний контракт: отримайте 80 $"},
        {"id": "c_subsidy", "text": "Субсидія: отримайте 60 $"},
        {"id": "c_profit", "text": "Несподіваний прибуток: отримайте 40 $"},
        {"id": "c_partner", "text": "Партнерство: кожен суперник платить вам 20 $"},
        {"id": "c_discount", "text": "Знижка 50% на один крок розширення (зберігається до використання)"},
        {"id": "c_ads", "text": "Реклама: перейдіть на Старт і отримайте виплату за коло"},
        {"id": "c_pass", "text": "Пропуск перевірки: зберігається до використання"},
        {"id": "c_refund", "text": "Повернення податку: отримайте 50 $"},
        {"id": "c_grant", "text": "Грант: отримайте 70 $"},
        {"id": "c_equipment", "text": "Продаж обладнання: отримайте 30 $"},
        {"id": "c_dividends", "text": "Дивіденди: отримайте 10 $ за кожну свою клітинку"},
        {"id": "c_logistics", "text": "Логістика: перейдіть на найближчу транспортну компанію. Вільну можна купити, за чужу — подвійна оренда"},
        {"id": "c_service", "text": "Сервіс: перейдіть на найближчу комунальну компанію. Вільну можна купити, за чужу — оренда як за 2 компанії"},
        {"id": "c_trip", "text": "Ділова поїздка: перейдіть на Бізнес-форум. Якщо проходите Старт — отримайте виплату"},
        {"id": "c_fast", "text": "Швидкий старт: перейдіть на 3 клітинки вперед"},
    ],
    EVENT: [
        {"id": "e_repair", "text": "Ремонт: заплатіть 20 $ за кожне своє розширення (Corporation рахує всі кроки)"},
        {"id": "e_breakdown", "text": "Поломка обладнання: заплатіть 60 $"},
        {"id": "e_costs", "text": "Подорожчання витрат: заплатіть 40 $"},
        {"id": "e_fine", "text": "Штраф: заплатіть 50 $"},
        {"id": "e_charity", "text": "Благодійний внесок: заплатіть кожному супернику 20 $"},
        {"id": "e_taxes", "text": "Підвищення податків: кожен гравець платить банку 30 $"},
        {"id": "e_check", "text": "Перевірка: перейдіть на податкову перевірку без виплати за Старт"},
        {"id": "e_demand_up", "text": "Попит зріс: до твого наступного ходу суперники платять тобі оренду на 25% більше"},
        {"id": "e_upgrade", "text": "Модернізація: заплатіть 30 $ за кожне розширення і 80 $ за кожну Corporation"},
        {"id": "e_insurance", "text": "Страховий внесок: заплатіть 30 $"},
        {"id": "e_audit", "text": "Податковий аудит: заплатіть 10% своїх грошей (з округленням до 10)"},
        {"id": "e_border", "text": "Затор на кордоні: поверніться на 3 клітинки назад"},
        {"id": "e_demand_down", "text": "Падіння попиту: до твого наступного ходу суперники платять тобі оренду на 25% менше"},
        {"id": "e_license", "text": "Оновлення ліцензії: заплатіть 70 $"},
        {"id": "e_overpay", "text": "Повернення переплати: отримайте 50 $"},
        {"id": "e_state", "text": "Державне замовлення: отримайте 100 $"},
    ],
}
CARD_BY_ID = {c["id"]: c for deck in CARDS.values() for c in deck}
CARD_GAIN = {"c_invest": 100, "c_contract": 80, "c_subsidy": 60, "c_profit": 40, "c_refund": 50,
             "c_grant": 70, "c_equipment": 30, "e_overpay": 50, "e_state": 100}
CARD_PAY = {"e_breakdown": 60, "e_costs": 40, "e_fine": 50, "e_insurance": 30, "e_license": 70}
DECK_TITLES = {CHANCE: "🍀 Можливість", EVENT: "📰 Економічна подія"}
HELD_CARDS = ("c_pass", "c_discount")   # картки, які лишаються в гравця до використання


# Надбавка до стартового капіталу за місце в черзі (етап 1, «Баланс»)
TURN_BONUS = {
    (STANDARD, 1500): {2: (0, 0), 3: (0, 60, 60), 4: (0, 70, 160, 230)},
    (STANDARD, 1200): {2: (10, 0), 3: (0, 50, 60), 4: (0, 50, 90, 150)},
    (QUICK, 1200):    {2: (0, 40), 3: (0, 60, 140), 4: (0, 90, 190, 290)},
    (QUICK, 800):     {2: (0, 0), 3: (0, 50, 80), 4: (0, 70, 110, 170)},
}


# ---------- Коди кімнат ----------

# Без символів, які легко сплутати: 0/O, 1/I/L.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 6


def generate_room_code():
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def is_valid_room_code(code):
    return (
        isinstance(code, str)
        and len(code) == CODE_LENGTH
        and all(ch in CODE_ALPHABET for ch in code)
    )


# ---------- Лобі ----------

PLAYER_COLORS = ("#e11d48", "#2563eb", "#16a34a", "#d97706")  # червоний, синій, зелений, помаранчевий
NAME_MAX = 16
MAX_ROOMS = 500

LOBBY = "lobby"
PLAYING = "playing"
FINISHED = "finished"

# Фази ходу
PH_ROLL = "roll"    # треба кинути кубики (або заплатити за вихід з перевірки)
PH_BUY = "buy"      # стоїть на вільній клітинці: купити чи ні
PH_END = "end"      # усе зроблено, можна завершити хід
PH_AUCTION = "auction"  # клітинка йде з молотка

BID_STEPS = (10, 50, 100)      # на скільки можна підняти ставку
AUCTION_START_RATE = 0.50      # аукціон починається з половини ціни
MAX_TRADES_PER_TURN = 3        # пропозицій обміну за один хід
TRADE_FEE_RATE = 0.10          # 10% від застави за кожну отриману клітинку в заставі
MONEY_MAX = 100000

CHECK_EXIT_FEE = 50
CHECK_MAX_ATTEMPTS = 3

_rng = secrets.SystemRandom()


class LobbyError(Exception):
    """Помилка, текст якої можна показати гравцеві."""


class GameError(LobbyError):
    """Недозволена дія під час партії."""


def clean_name(name):
    if not isinstance(name, str):
        raise LobbyError("Введи ім'я")
    name = " ".join(name.split())
    if not name:
        raise LobbyError("Введи ім'я")
    if len(name) > NAME_MAX:
        raise LobbyError(f"Ім'я — до {NAME_MAX} символів")
    if not all(ch.isprintable() for ch in name):
        raise LobbyError("Ім'я містить недопустимі символи")
    return name


def clean_settings(mode, capital, timer):
    if mode not in MODES:
        raise LobbyError("Невідомий режим гри")
    if isinstance(capital, bool):
        raise LobbyError("Невірний стартовий капітал")
    try:
        capital = int(capital)
    except (TypeError, ValueError):
        raise LobbyError("Невірний стартовий капітал") from None
    if capital not in MODES[mode]["start_capital_options"]:
        raise LobbyError("Невірний стартовий капітал")
    if not isinstance(timer, bool):
        raise LobbyError("Невірне налаштування таймера")
    return mode, capital, timer


def normalize_code(code):
    return code.strip().upper() if isinstance(code, str) else ""


@dataclass
class Player:
    id: str
    name: str
    color: str
    token: str          # секретний ключ для повернення в кімнату; нікому не показується
    connected: bool = True

    def public(self):
        return {
            "id": self.id,
            "name": self.name,
            "color": self.color,
            "connected": self.connected,
        }


@dataclass
class Room:
    code: str
    mode: str
    start_capital: int
    timer: bool
    host_id: str
    players: list = field(default_factory=list)
    status: str = LOBBY
    turn_order: list = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    # Стан партії (після старту)
    money: dict = field(default_factory=dict)      # id гравця -> гроші
    bonus: dict = field(default_factory=dict)      # id гравця -> надбавка за чергу
    position: dict = field(default_factory=dict)   # id гравця -> номер клітинки 1…N
    turn_index: int = 0                            # чий хід: індекс у turn_order
    round: int = 1
    owner: dict = field(default_factory=dict)      # номер клітинки -> id власника
    phase: str = PH_ROLL
    dice: list = field(default_factory=list)       # останній кидок [d1, d2]
    doubles_in_row: int = 0
    extra_roll: bool = False                       # після дубля можна кинути ще раз
    in_check: dict = field(default_factory=dict)   # id гравця -> використані спроби
    pending: int = 0                               # клітинка, яку можна купити
    log: list = field(default_factory=list)        # останні події для екрана
    deadline: float = 0.0                          # коли закінчиться час на хід
    result: dict = field(default_factory=dict)     # підсумок гри
    level: dict = field(default_factory=dict)      # номер клітинки -> рівень (1 = розш. 1, … останній = Corporation)
    mortgaged: dict = field(default_factory=dict)  # клітинка -> {"amount": сума, "until": коло, до кінця якого викупити}
    licenses: dict = None                          # залишок ліцензій у банку (лише стандартний режим)
    auction: dict = None                           # аукціон, що йде зараз
    trade: dict = None                             # пропозиція обміну, що чекає відповіді
    trades_this_turn: int = 0
    # Етап 8: картки, борги, банкрутство
    decks: dict = field(default_factory=dict)      # колода -> список id карток (верх — перший)
    held: dict = field(default_factory=dict)       # id гравця -> {"c_pass": n, "c_discount": n}
    last_card: dict = None                         # остання витягнута картка (для показу всім)
    cards_drawn: int = 0
    rent_mod: dict = field(default_factory=dict)   # id власника -> множник оренди (1.25 / 0.75)
    debts: dict = field(default_factory=dict)      # id боржника -> {"creditor": id або None, "deadline": час}
    creditor_of: dict = field(default_factory=dict)  # кому гравець заборгував останнім
    out: list = field(default_factory=list)        # банкрути
    # Підсумки партії
    stats: dict = field(default_factory=dict)      # id гравця -> {"rent_got", "rent_paid", "paid_bank", "bought"}
    cell_income: dict = field(default_factory=dict)  # клітинка -> скільки оренди принесла
    history: list = field(default_factory=list)    # капітал гравців на початку кожного кола
    game_no: int = 1                               # номер партії в цій кімнаті (для «Зіграти ще раз»)

    def setup_game(self):
        """Стартові гроші з надбавкою за чергу й усі фішки на «Старті»."""
        bonuses = TURN_BONUS[(self.mode, self.start_capital)][len(self.turn_order)]
        for pid, extra in zip(self.turn_order, bonuses):
            self.bonus[pid] = extra
            self.money[pid] = self.start_capital + extra
            self.position[pid] = 1
        lic = MODES[self.mode]["licenses"]
        self.licenses = dict(lic) if lic else None
        for deck, cards in CARDS.items():
            ids = [c["id"] for c in cards]
            _rng.shuffle(ids)
            self.decks[deck] = ids
        self.held = {pid: {} for pid in self.turn_order}
        self.stats = {pid: {"rent_got": 0, "rent_paid": 0, "paid_bank": 0, "bought": 0} for pid in self.turn_order}
        self._snapshot()
        self.turn_index = 0
        self.round = 1
        self.phase = PH_ROLL
        self._say("Гра почалася! Перший ходить " + self._name(self.turn_order[0]) + ".")
        self._touch()

    # ---------- збереження в базі (етап 9) ----------

    _INT_KEYS = ("owner", "level", "mortgaged", "cell_income")   # словники з номерами клітинок

    def to_json(self):
        data = dataclasses.asdict(self)
        for key in self._INT_KEYS:
            data[key] = {str(k): v for k, v in data[key].items()}
        return json.dumps(data, ensure_ascii=False)

    @classmethod
    def from_json(cls, text):
        data = json.loads(text)
        data["players"] = [Player(**p) for p in data.get("players", [])]
        for key in cls._INT_KEYS:
            data[key] = {int(k): v for k, v in (data.get(key) or {}).items()}
        known = {f.name for f in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})

    def after_restart(self, now=None):
        """Сервер перезапустився: усі вважаються не в мережі, таймери стартують заново."""
        now = now or time.time()
        for p in self.players:
            p.connected = False
        if self.status != PLAYING:
            return
        if self.deadline:
            self.deadline = now + TURN_SECONDS
        if self.auction:
            self.auction["deadline"] = now + AUCTION_BID_SECONDS
        if self.trade:
            self.trade["deadline"] = now + TRADE_REPLY_SECONDS
        for d in self.debts.values():
            if d["deadline"]:
                d["deadline"] = now + DEBT_SECONDS

    # ---------- службове ----------

    def _name(self, pid):
        p = self.find_player(pid)
        return p.name if p else "?"

    def _say(self, text):
        self.log.append(text)
        del self.log[:-12]

    def _touch(self):
        """Новий відлік часу на хід (лише в режимі «З таймером»)."""
        self.deadline = time.time() + TURN_SECONDS if self.timer else 0.0

    def current_id(self):
        return self.turn_order[self.turn_index] if self.turn_order else None

    def _cells(self):
        return BOARDS[self.mode]

    def _cell(self, pos):
        return BOARDS[self.mode][pos - 1]

    def _check_pos(self):
        return next(i + 1 for i, c in enumerate(self._cells()) if c["type"] == CHECK)

    def _require_turn(self, pid, phase=None):
        if self.status != PLAYING:
            raise GameError("Гра зараз не йде")
        if pid != self.current_id():
            raise GameError("Зараз не твій хід")
        if phase and self.phase != phase:
            raise GameError("Ця дія зараз недоступна")

    def _after_resolution(self):
        self.phase = PH_ROLL if self.extra_roll else PH_END
        self._touch()

    # ---------- рух і клітинки ----------

    def _move(self, pid, steps):
        size = len(self._cells())
        old = self.position[pid]
        new = (old - 1 + steps) % size + 1
        if old + steps > size:
            bonus = MODES[self.mode]["pass_start"]
            self.money[pid] += bonus
            self._say(f"{self._name(pid)} проходить Старт: +{bonus} $")
        self.position[pid] = new

    def _send_to_check(self, pid):
        self.position[pid] = self._check_pos()
        self.in_check[pid] = 0
        self.doubles_in_row = 0
        self.extra_roll = False

    def _group(self, group):
        return [i + 1 for i, c in enumerate(self._cells()) if c.get("group") == group]

    def _owns_group(self, owner_id, group):
        return all(self.owner.get(g) == owner_id for g in self._group(group))

    def _count_owned(self, owner_id, cell_type):
        return sum(1 for pos, o in self.owner.items()
                   if o == owner_id and self._cell(pos)["type"] == cell_type)

    def rent_for(self, pos, dice_total):
        cell = self._cell(pos)
        owner_id = self.owner.get(pos)
        if owner_id is None:
            return 0
        rent = self._base_rent(pos, cell, owner_id, dice_total)
        mod = self.rent_mod.get(owner_id)
        if mod:
            rent = int(round(rent * mod / 5.0)) * 5   # картки «Попит»: округлення до 5
        return rent

    def _base_rent(self, pos, cell, owner_id, dice_total):
        if cell["type"] == BUSINESS:
            lvl = self.level.get(pos, 0)
            if lvl:
                return cell["rents"][lvl]
            rent = cell["rents"][0]
            if self._owns_group(owner_id, cell["group"]):
                rent *= 2  # повна група без розширень
            return rent
        if cell["type"] == TRANSPORT:
            return TRANSPORT_RENT[self.mode][self._count_owned(owner_id, TRANSPORT) - 1]
        if cell["type"] == UTILITY:
            return dice_total * UTILITY_MULT[self.mode][self._count_owned(owner_id, UTILITY) - 1]
        return 0

    _special_rent = None   # оренда, яку задає картка (подвійна за транспорт тощо)

    def _land(self, pid, dice_total):
        pos = self.position[pid]
        cell = self._cell(pos)
        name = self._name(pid)
        icon = ICONS.get(cell["name"], "")
        place = f"{icon} {cell['name']}".strip()
        t = cell["type"]

        if t in (BUSINESS, TRANSPORT, UTILITY):
            owner_id = self.owner.get(pos)
            if owner_id is None:
                self.pending = pos
                self.phase = PH_BUY
                self._touch()
                self._say(f"{name} стає на {place}. Вільна, ціна {cell['price']} $.")
                return
            if owner_id == pid:
                self._say(f"{name} стає на свою клітинку {place}.")
            else:
                rent = self._special_rent if self._special_rent is not None else self.rent_for(pos, dice_total)
                self._pay(pid, rent, owner_id)
                self._stat(pid, "rent_paid", rent)
                self._stat(owner_id, "rent_got", rent)
                self.cell_income[pos] = self.cell_income.get(pos, 0) + rent
                self._say(f"{name} стає на {place} і платить {self._name(owner_id)} оренду {rent} $.")
        elif t in (TAX, FINE):
            self._pay(pid, cell["amount"])
            self._say(f"{name} стає на {place} і платить банку {cell['amount']} $.")
        elif t == GO_TO_CHECK:
            self._send_to_check(pid)
            self._say(f"{name} стає на {place} і йде на податкову перевірку.")
        elif t in (CHANCE, EVENT):
            self._say(f"{name} стає на {place} і бере картку.")
            if self._draw(pid, t, dice_total):
                return   # картка перемістила фішку — нова клітинка вже оброблена
        else:
            self._say(f"{name} стає на {place}.")
        self._after_resolution()

    # ---------- дії гравця ----------

    def _no_trade(self):
        if self.trade:
            raise GameError("Зачекай відповіді на обмін або скасуй його")

    def roll(self, pid, dice=None):
        self._require_turn(pid, PH_ROLL)
        self._no_trade()
        self._no_debts()
        d1, d2 = dice if dice else (_rng.randint(1, 6), _rng.randint(1, 6))
        self.dice = [d1, d2]
        total, double = d1 + d2, d1 == d2
        name = self._name(pid)

        if pid in self.in_check:
            attempts = self.in_check[pid] + 1
            self.extra_roll = False
            if double:
                del self.in_check[pid]
                self._say(f"{name} кидає {d1}+{d2} — дубль! Виходить з перевірки.")
            elif attempts < CHECK_MAX_ATTEMPTS:
                self.in_check[pid] = attempts
                self._say(f"{name} кидає {d1}+{d2} — не дубль (спроба {attempts} з {CHECK_MAX_ATTEMPTS}).")
                self.phase = PH_END
                self._touch()
                return
            else:
                del self.in_check[pid]
                self._pay(pid, CHECK_EXIT_FEE)
                self._say(f"{name} кидає {d1}+{d2} — третя спроба невдала, платить {CHECK_EXIT_FEE} $ і йде далі.")
            self._move(pid, total)
            self._land(pid, total)
            return

        self.doubles_in_row = self.doubles_in_row + 1 if double else 0
        if self.doubles_in_row >= 3:
            self._send_to_check(pid)
            self._say(f"{name} кидає {d1}+{d2} — третій дубль поспіль! Відправляється на перевірку.")
            self.phase = PH_END
            self._touch()
            return
        self.extra_roll = double
        self._say(f"{name} кидає {d1}+{d2} = {total}" + (" — дубль!" if double else "."))
        self._move(pid, total)
        self._land(pid, total)

    def pay_check(self, pid):
        self._require_turn(pid, PH_ROLL)
        if pid not in self.in_check:
            raise GameError("Ти не на перевірці")
        if self.money[pid] < CHECK_EXIT_FEE:
            raise GameError(f"Не вистачає грошей: потрібно {CHECK_EXIT_FEE} $")
        del self.in_check[pid]
        self._pay(pid, CHECK_EXIT_FEE)
        self._say(f"{self._name(pid)} платить {CHECK_EXIT_FEE} $ і виходить з перевірки.")
        self._touch()

    def use_pass(self, pid):
        """Картка «Пропуск перевірки»: вийти безкоштовно."""
        self._require_turn(pid, PH_ROLL)
        if pid not in self.in_check:
            raise GameError("Ти не на перевірці")
        if not self.held.get(pid, {}).get("c_pass"):
            raise GameError("У тебе немає картки «Пропуск перевірки»")
        del self.in_check[pid]
        self._release_card(pid, "c_pass")
        self._say(f"{self._name(pid)} використовує картку «Пропуск перевірки» і виходить.")
        self._touch()

    def buy(self, pid):
        self._require_turn(pid, PH_BUY)
        cell = self._cell(self.pending)
        if self.money[pid] < cell["price"]:
            raise GameError("Не вистачає грошей на купівлю")
        self.money[pid] -= cell["price"]
        self.owner[self.pending] = pid
        self._stat(pid, "bought", 1)
        self._say(f"{self._name(pid)} купує {ICONS.get(cell['name'], '')} {cell['name']} за {cell['price']} $.")
        self.pending = 0
        self._after_resolution()

    def decline(self, pid):
        """Не купує — клітинка йде на аукціон для інших гравців."""
        self._require_turn(pid, PH_BUY)
        pos = self.pending
        cell = self._cell(pos)
        self.pending = 0
        start = int(cell["price"] * AUCTION_START_RATE)
        self.auction = {
            "pos": pos, "price": start, "start": start, "leader": None,
            "passed": [pid],          # хто відмовився купувати, той не робить ставок
            "decliner": pid,
            "deadline": time.time() + AUCTION_BID_SECONDS,
        }
        self.phase = PH_AUCTION
        self.deadline = 0.0   # час на хід стоїть, поки йде аукціон
        self._say(f"{self._name(pid)} не купує {cell['name']}. 🔨 Аукціон для інших гравців: "
                  f"старт {start} $, на ставку {AUCTION_BID_SECONDS} с.")

    def skip(self, pid):
        """Не купує й не виставляє на аукціон — клітинка лишається в банку."""
        self._require_turn(pid, PH_BUY)
        cell = self._cell(self.pending)
        self._say(f"{self._name(pid)} не купує {cell['name']} — клітинка лишається в банку.")
        self.pending = 0
        self._after_resolution()

    # ---------- аукціон (етап 7) ----------

    def _auction_left(self):
        """Хто ще може перебити ставку."""
        a = self.auction
        return [p for p in self.active() if p not in a["passed"] and p != a["leader"]]

    def bid(self, pid, step):
        a = self.auction
        if self.status != PLAYING or not a:
            raise GameError("Аукціону зараз немає")
        if pid not in self.active():
            raise GameError("Ти не граєш у цій кімнаті")
        # Перша ставка може бути рівно стартовою ціною (step = 0)
        steps = (0,) + BID_STEPS if a["leader"] is None else BID_STEPS
        if isinstance(step, bool) or step not in steps:
            raise GameError("Невірна ставка")
        if pid == a.get("decliner"):
            raise GameError("Ти відмовився купувати — ставки роблять інші гравці")
        if pid in a["passed"]:
            raise GameError("Ти вже сказав «пас»")
        if pid == a["leader"]:
            raise GameError("Твоя ставка вже найвища")
        price = a["price"] + step
        if self.money[pid] < price:
            raise GameError(f"Не вистачає грошей на ставку {price} $")
        a["price"] = price
        a["leader"] = pid
        a["deadline"] = time.time() + AUCTION_BID_SECONDS
        self._say(f"🔨 {self._name(pid)} ставить {price} $.")
        if not self._auction_left():
            self._finish_auction()

    def pass_bid(self, pid):
        a = self.auction
        if self.status != PLAYING or not a:
            raise GameError("Аукціону зараз немає")
        if pid not in self.turn_order:
            raise GameError("Ти не граєш у цій кімнаті")
        if pid in a["passed"]:
            raise GameError("Ти не береш участі в цьому аукціоні")
        if pid == a["leader"]:
            raise GameError("Твоя ставка найвища — чекай, поки інші вирішать")
        a["passed"].append(pid)
        self._say(f"🔨 {self._name(pid)}: пас.")
        if not self._auction_left():
            self._finish_auction()

    def _finish_auction(self):
        a = self.auction
        cell = self._cell(a["pos"])
        place = f"{ICONS.get(cell['name'], '')} {cell['name']}".strip()
        if a["leader"]:
            self._pay(a["leader"], a["price"])
            self.owner[a["pos"]] = a["leader"]
            self._stat(a["leader"], "bought", 1)
            self._say(f"🔨 Продано! {self._name(a['leader'])} купує {place} за {a['price']} $.")
        else:
            self._say(f"🔨 Ставок немає: {place} лишається в банку.")
        self.auction = None
        self._after_resolution()

    # ---------- обмін (етап 7) ----------

    def tradeable_error(self, pos):
        cell = self._cell(pos)
        if cell["type"] not in (BUSINESS, TRANSPORT, UTILITY):
            return "Цю клітинку не можна обміняти"
        if cell["type"] == BUSINESS and any(self.level.get(g, 0) for g in self._group(cell["group"])):
            return f"{cell['name']}: спершу продай розширення в цій групі"
        return None

    def _trade_fee(self, pos):
        """10% від суми застави — платить новий власник заставленої клітинки."""
        return math.ceil(self.mortgaged[pos]["amount"] * TRADE_FEE_RATE - 1e-9)

    def _clean_cells(self, cells, owner_id):
        if not isinstance(cells, list) or len(cells) > 40:
            raise GameError("Невірний список клітинок")
        out = []
        for pos in cells:
            if isinstance(pos, bool) or not isinstance(pos, int) or not 1 <= pos <= len(self._cells()):
                raise GameError("Невідома клітинка")
            if pos in out:
                continue
            if self.owner.get(pos) != owner_id:
                raise GameError(f"{self._cell(pos)['name']} не належить {self._name(owner_id)}")
            err = self.tradeable_error(pos)
            if err:
                raise GameError(err)
            out.append(pos)
        return sorted(out)

    @staticmethod
    def _clean_money(value):
        if value in (None, ""):
            return 0
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MONEY_MAX:
            raise GameError("Невірна сума")
        return value

    def _check_trade(self, t):
        """Перевіряє, що обмін ще можливий. Повертає збори за клітинки в заставі."""
        a, b = t["from"], t["to"]
        self._clean_cells(t["give"], a)
        self._clean_cells(t["get"], b)
        fee_a = sum(self._trade_fee(p) for p in t["get"] if p in self.mortgaged)
        fee_b = sum(self._trade_fee(p) for p in t["give"] if p in self.mortgaged)
        if self.money[a] < t["give_money"] + fee_a:
            raise GameError(f"У {self._name(a)} не вистачає грошей на обмін")
        if self.money[b] < t["get_money"] + fee_b:
            raise GameError(f"У {self._name(b)} не вистачає грошей на обмін")
        return fee_a, fee_b

    def propose_trade(self, pid, offer):
        self._require_turn(pid)
        if self.phase not in (PH_ROLL, PH_END):
            raise GameError("Спершу заверши купівлю чи аукціон")
        if self.trade:
            raise GameError("Вже є пропозиція обміну — дочекайся відповіді")
        if self.trades_this_turn >= MAX_TRADES_PER_TURN:
            raise GameError(f"За один хід — не більше {MAX_TRADES_PER_TURN} пропозицій обміну")
        if not isinstance(offer, dict):
            raise GameError("Невірна пропозиція")
        self._no_debts()
        to = offer.get("to")
        if to not in self.active() or to == pid:
            raise GameError("Обери гравця для обміну")
        t = {
            "from": pid, "to": to,
            "give": self._clean_cells(offer.get("give", []), pid),
            "get": self._clean_cells(offer.get("get", []), to),
            "give_money": self._clean_money(offer.get("give_money")),
            "get_money": self._clean_money(offer.get("get_money")),
        }
        if not (t["give"] or t["get"]):
            raise GameError("Додай у обмін хоча б одну клітинку")
        self._check_trade(t)
        t["deadline"] = time.time() + TRADE_REPLY_SECONDS
        self.trade = t
        self.trades_this_turn += 1
        self.deadline = 0.0   # час на хід стоїть, поки чекаємо відповідь
        self._say(f"🤝 {self._name(pid)} пропонує обмін гравцю {self._name(to)}.")

    def accept_trade(self, pid):
        t = self.trade
        if not t or pid != t["to"]:
            raise GameError("Немає пропозиції обміну для тебе")
        fee_a, fee_b = self._check_trade(t)
        a, b = t["from"], t["to"]
        for pos in t["give"]:
            self.owner[pos] = b
        for pos in t["get"]:
            self.owner[pos] = a
        self.money[a] += t["get_money"] - t["give_money"] - fee_a
        self.money[b] += t["give_money"] - t["get_money"] - fee_b
        self._say(f"🤝 {self._name(b)} приймає обмін з {self._name(a)}.")
        if fee_a or fee_b:
            parts = [f"{self._name(x)} {f} $" for x, f in ((a, fee_a), (b, fee_b)) if f]
            self._say("Збір банку за клітинки в заставі: " + ", ".join(parts) + ".")
        self.trade = None
        self._touch()

    def decline_trade(self, pid):
        t = self.trade
        if not t or pid != t["to"]:
            raise GameError("Немає пропозиції обміну для тебе")
        self._say(f"🤝 {self._name(pid)} відхиляє обмін.")
        self.trade = None
        self._touch()

    def cancel_trade(self, pid):
        t = self.trade
        if not t or pid != t["from"]:
            raise GameError("Немає твоєї пропозиції обміну")
        self._say(f"🤝 {self._name(pid)} скасовує пропозицію обміну.")
        self.trade = None
        self._touch()

    def tick_timers(self, now):
        """Аукціон, обмін і борги мають власний час. Повертає True, якщо щось змінилося."""
        expired = [pid for pid, d in self.debts.items() if d["deadline"] and d["deadline"] <= now]
        if expired:
            for pid in expired:
                if pid in self.debts:
                    self._liquidate(pid)
            self._settle()
            return True
        if self.auction and self.auction["deadline"] <= now:
            self._finish_auction()
            return True
        if self.trade and self.trade["deadline"] <= now:
            self._say(f"🤝 {self._name(self.trade['to'])} не відповів — обмін скасовано.")
            self.trade = None
            self._touch()
            return True
        if self.deadline and self.deadline <= now:
            self.timeout()
            return True
        return False

    # ---------- розширення, ліцензії, застава (етап 6) ----------

    def _my_cell(self, pid, pos, types=(BUSINESS, TRANSPORT, UTILITY)):
        if pid in self.debts and self.status == PLAYING:
            pass   # боржник може продавати й закладати не у свій хід
        else:
            self._require_turn(pid)
        if isinstance(pos, bool) or not isinstance(pos, int) or not 1 <= pos <= len(self._cells()):
            raise GameError("Невідома клітинка")
        cell = self._cell(pos)
        if cell["type"] not in types:
            raise GameError("Цю клітинку не можна змінити")
        if self.owner.get(pos) != pid:
            raise GameError("Це не твоя клітинка")
        return cell

    def _max_level(self):
        return len(MODES[self.mode]["levels"])

    def _level_name(self, lvl):
        return {"expansion_1": "Розширення 1", "expansion_2": "Розширення 2",
                "corporation": "Corporation"}[MODES[self.mode]["levels"][lvl - 1]]

    def build_error(self, pid, pos):
        """Чому не можна розширити (None — можна)."""
        cell = self._cell(pos)
        if cell["type"] != BUSINESS:
            return "Транспорт і комунальні компанії не розширюються"
        if not self._owns_group(pid, cell["group"]):
            return "Спершу збери всю групу"
        group = self._group(cell["group"])
        if any(g in self.mortgaged for g in group):
            return "У групі є клітинка в заставі — спершу викупи її"
        lvl = self.level.get(pos, 0)
        if lvl >= self._max_level():
            return "Тут уже Corporation"
        if lvl > min(self.level.get(g, 0) for g in group):
            return "Розширюй групу рівномірно: спершу інші клітинки"
        step = cell["step"] // 2 if self.held.get(pid, {}).get("c_discount") else cell["step"]
        if self.money[pid] < step:
            return f"Не вистачає грошей: потрібно {step} $"
        if self.licenses is not None:
            kind = "corporation" if lvl + 1 == self._max_level() else "expansion"
            if self.licenses[kind] < 1:
                return ("Ліцензії Corporation закінчилися" if kind == "corporation"
                        else "Ліцензії на розширення закінчилися")
        return None

    def sell_error(self, pid, pos):
        cell = self._cell(pos)
        lvl = self.level.get(pos, 0)
        if cell["type"] != BUSINESS or not lvl:
            return "Тут немає розширень"
        if pos in self.mortgaged:
            return "Фірма в заставі — спершу викупи її"
        group = self._group(cell["group"])
        if lvl < max(self.level.get(g, 0) for g in group):
            return "Продавай рівномірно: спершу з інших клітинок групи"
        if self.licenses is not None and lvl == self._max_level():
            need = self._max_level() - 1
            if self.licenses["expansion"] < need:
                return f"Щоб продати Corporation, у банку мають бути {need} ліцензії на розширення"
        return None

    def mortgage_error(self, pid, pos):
        if pos in self.mortgaged:
            return "Клітинка вже в заставі"
        return None

    def mortgage_amount(self, pos):
        cell = self._cell(pos)
        return mortgage_value(cell["price"], cell.get("step", 0) * self.level.get(pos, 0))

    def build(self, pid, pos):
        cell = self._my_cell(pid, pos, (BUSINESS,))
        err = self.build_error(pid, pos)
        if err:
            raise GameError(err)
        lvl = self.level.get(pos, 0) + 1
        cost = cell["step"]
        discount = bool(self.held.get(pid, {}).get("c_discount"))
        if discount:
            cost = cell["step"] // 2
            self._release_card(pid, "c_discount")
        self.money[pid] -= cost
        self.level[pos] = lvl
        if self.licenses is not None:
            if lvl == self._max_level():
                self.licenses["corporation"] -= 1
                self.licenses["expansion"] += lvl - 1  # розширення стають Corporation
            else:
                self.licenses["expansion"] -= 1
        self._say(f"{self._name(pid)} будує {self._level_name(lvl)}: "
                  f"{ICONS.get(cell['name'], '')} {cell['name']} (−{cost} $"
                  + (", картка знижки 50%" if discount else "") + ").")

    def sell(self, pid, pos):
        cell = self._my_cell(pid, pos, (BUSINESS,))
        err = self.sell_error(pid, pos)
        if err:
            raise GameError(err)
        lvl = self.level[pos]
        money = int(cell["step"] * SELL_RATE)
        if self.licenses is not None:
            if lvl == self._max_level():
                self.licenses["corporation"] += 1
                self.licenses["expansion"] -= lvl - 1
            else:
                self.licenses["expansion"] += 1
        if lvl == 1:
            del self.level[pos]
        else:
            self.level[pos] = lvl - 1
        self.money[pid] += money
        self._say(f"{self._name(pid)} продає {self._level_name(lvl)} на {cell['name']} (+{money} $).")

    def mortgage(self, pid, pos):
        cell = self._my_cell(pid, pos)
        err = self.mortgage_error(pid, pos)
        if err:
            raise GameError(err)
        money = self.mortgage_amount(pos)
        self.mortgaged[pos] = {"amount": money, "until": self.round + MORTGAGE_ROUNDS}
        self.money[pid] += money
        self._say(f"{self._name(pid)} закладає {cell['name']} (+{money} $). "
                  f"Викупити до кінця свого ходу в колі {self.round + MORTGAGE_ROUNDS}.")

    def redeem(self, pid, pos):
        cell = self._my_cell(pid, pos)
        if pos not in self.mortgaged:
            raise GameError("Клітинка не в заставі")
        cost = self.mortgaged[pos]["amount"]
        if self.money[pid] < cost:
            raise GameError(f"Не вистачає грошей: потрібно {cost} $")
        del self.mortgaged[pos]
        self.money[pid] -= cost
        self._say(f"{self._name(pid)} викуповує {cell['name']} (−{cost} $).")

    def end_turn(self, pid):
        self._require_turn(pid, PH_END)
        self._no_trade()
        self._no_debts()
        self._next_turn()

    def _next_turn(self):
        self.doubles_in_row = 0
        self.extra_roll = False
        self.pending = 0
        self.trade = None
        self.trades_this_turn = 0
        self._expire_mortgages(self.current_id())
        if self.status != PLAYING:
            return
        for _ in range(len(self.turn_order)):
            self.turn_index = (self.turn_index + 1) % len(self.turn_order)
            if self.turn_index == 0:
                self.round += 1
                if self.round > round_limit(self.mode, len(self.turn_order)):
                    self._finish()
                    return
                self._snapshot()
            if self.current_id() not in self.out:
                break
        self.rent_mod.pop(self.current_id(), None)   # «Попит» діє до початку свого ходу
        self.phase = PH_ROLL
        self._touch()

    def _expire_mortgages(self, pid):
        """Застава не викуплена за коло — фірма переходить банку."""
        for pos in [p for p, m in self.mortgaged.items() if self.owner.get(p) == pid and m["until"] <= self.round]:
            cell = self._cell(pos)
            self._to_bank(pos)
            self._say(f"🏦 {self._name(pid)} не викупив {cell['name']} — фірма переходить банку.")

    def timeout(self):
        """Час на хід вийшов: хід переходить до наступного гравця."""
        pid = self.current_id()
        if self.phase == PH_BUY:
            cell = self._cell(self.pending)
            self._say(f"Час вийшов: {cell['name']} лишається в банку.")
        self._say(f"Час {self._name(pid)} вийшов, хід переходить далі.")
        self._next_turn()

    # ---------- картки, борги, банкрутство (етап 8) ----------

    def active(self):
        """Гравці, які ще в грі (не банкрути)."""
        return [p for p in self.turn_order if p not in self.out]

    def _stat(self, pid, key, amount):
        if pid in self.stats:
            self.stats[pid][key] = self.stats[pid].get(key, 0) + amount

    def _snapshot(self):
        """Капітал усіх гравців — для графіка в підсумках."""
        self.history.append({pid: (0 if pid in self.out else self.capital(pid)) for pid in self.turn_order})

    def _pay(self, pid, amount, to=None):
        """Платіж. Якщо грошей не вистачає, баланс стає мінусовим — це борг."""
        if amount <= 0:
            return
        self.money[pid] -= amount
        if to is None:
            self._stat(pid, "paid_bank", amount)
        if to is not None:
            self.money[to] += amount
        if self.money[pid] < 0:
            self.creditor_of[pid] = to

    def _no_debts(self):
        if self.debts:
            names = ", ".join(self._name(p) for p in self.debts)
            raise GameError(f"Зачекай: {names} розраховується з боргом")

    def _release_card(self, pid, card_id):
        """Збережена картка використана — повертається вниз своєї колоди."""
        self.held[pid][card_id] -= 1
        self.decks[CHANCE if card_id.startswith("c_") else EVENT].append(card_id)

    def _nearest(self, pid, cell_type):
        size = len(self._cells())
        pos = self.position[pid]
        for step in range(1, size + 1):
            if self._cell((pos - 1 + step) % size + 1)["type"] == cell_type:
                return step
        return 0

    def _go(self, pid, steps, dice_total, special_rent=None):
        """Картка рухає фішку вперед і обробляє нову клітинку."""
        self._move(pid, steps)
        target = self.position[pid]
        owner_id = self.owner.get(target)
        if special_rent and owner_id not in (None, pid):
            self._special_rent = special_rent(target, owner_id)
        try:
            self._land(pid, dice_total)
        finally:
            self._special_rent = None
        return True

    def _draw(self, pid, deck, dice_total):
        """Тягне картку. Повертає True, якщо фішка перемістилася і нова клітинка вже оброблена."""
        cards = self.decks[deck]
        card_id = cards.pop(0)
        if card_id not in HELD_CARDS:
            cards.append(card_id)
        card = CARD_BY_ID[card_id]
        self.cards_drawn += 1
        self.last_card = {"deck": deck, "title": DECK_TITLES[deck], "text": card["text"],
                          "pid": pid, "n": self.cards_drawn}
        name = self._name(pid)
        self._say(f"{DECK_TITLES[deck]} для {name}: {card['text']}")
        others = [p for p in self.active() if p != pid]
        size = len(self._cells())

        if card_id in CARD_GAIN:
            self.money[pid] += CARD_GAIN[card_id]
        elif card_id in CARD_PAY:
            self._pay(pid, CARD_PAY[card_id])
        elif card_id in HELD_CARDS:
            self.held.setdefault(pid, {})
            self.held[pid][card_id] = self.held[pid].get(card_id, 0) + 1
        elif card_id == "c_partner":
            for p in others:
                self._pay(p, 20, pid)
        elif card_id == "e_charity":
            for p in others:
                self._pay(pid, 20, p)
        elif card_id == "e_taxes":
            for p in self.active():
                self._pay(p, 30)
        elif card_id == "c_dividends":
            self.money[pid] += 10 * sum(1 for o in self.owner.values() if o == pid)
        elif card_id == "e_repair":
            steps = sum(self.level.get(pos, 0) for pos, o in self.owner.items() if o == pid)
            self._pay(pid, 20 * steps)
        elif card_id == "e_upgrade":
            total = 0
            for pos, o in self.owner.items():
                lvl = self.level.get(pos, 0)
                if o == pid and lvl:
                    total += 80 if lvl == self._max_level() else 30 * lvl
            self._pay(pid, total)
        elif card_id == "e_audit":
            if self.money[pid] > 0:
                self._pay(pid, int(round(self.money[pid] * 0.1 / 10.0)) * 10)
        elif card_id in ("e_demand_up", "e_demand_down"):
            self.rent_mod[pid] = 1.25 if card_id == "e_demand_up" else 0.75
        elif card_id == "e_check":
            self._send_to_check(pid)
        elif card_id == "c_ads":
            self.position[pid] = 1
            self.money[pid] += MODES[self.mode]["pass_start"]
        elif card_id == "c_trip":
            forum = next(i + 1 for i, c in enumerate(self._cells()) if c["type"] == FORUM)
            return self._go(pid, (forum - self.position[pid]) % size or size, dice_total)
        elif card_id == "c_fast":
            return self._go(pid, 3, dice_total)
        elif card_id == "e_border":
            self.position[pid] = (self.position[pid] - 1 - 3) % size + 1   # назад — без виплати за Старт
            self._land(pid, dice_total)
            return True
        elif card_id == "c_logistics":
            return self._go(pid, self._nearest(pid, TRANSPORT), dice_total,
                            lambda pos, o: 2 * self.rent_for(pos, dice_total))
        elif card_id == "c_service":
            mult = UTILITY_MULT[self.mode][min(1, len(UTILITY_MULT[self.mode]) - 1)]
            return self._go(pid, self._nearest(pid, UTILITY), dice_total,
                            lambda pos, o: dice_total * mult)
        return False

    def _settle(self):
        """Хто пішов у мінус — боржник; хто вийшов у плюс — розрахувався."""
        had = bool(self.debts)
        for pid in self.active():
            if self.money[pid] < 0 and pid not in self.debts:
                self.debts[pid] = {
                    "creditor": self.creditor_of.get(pid),
                    "deadline": time.time() + DEBT_SECONDS if self.timer else 0.0,
                }
                self._say(f"💸 {self._name(pid)}: борг {-self.money[pid]} $. "
                          f"Продай розширення або заклади фірми, щоб розрахуватися.")
            elif self.money[pid] >= 0 and pid in self.debts:
                del self.debts[pid]
                self.creditor_of.pop(pid, None)
                self._say(f"✅ {self._name(pid)} розрахувався з боргом.")
        if self.debts:
            self.deadline = 0.0          # поки є борги, час на хід стоїть
        elif had and self.status == PLAYING and not self.auction and not self.trade:
            self._touch()

    def _clear_levels(self, pos):
        """Розширення клітинки зникають, ліцензії повертаються в банк."""
        lvl = self.level.pop(pos, 0)
        if lvl and self.licenses is not None:
            if lvl == self._max_level():
                self.licenses["corporation"] += 1
            else:
                self.licenses["expansion"] += lvl

    def _to_bank(self, pos):
        self._clear_levels(pos)
        self.owner.pop(pos, None)
        self.mortgaged.pop(pos, None)

    def _liquidate(self, pid):
        """Час на борг вийшов: сервер сам закладає фірми, а якщо мало — банкрутство."""
        cells = sorted((pos for pos, o in self.owner.items() if o == pid and pos not in self.mortgaged),
                       key=self.mortgage_amount, reverse=True)
        for pos in cells:
            if self.money[pid] >= 0:
                break
            amount = self.mortgage_amount(pos)
            self.mortgaged[pos] = {"amount": amount, "until": self.round + MORTGAGE_ROUNDS}
            self.money[pid] += amount
            self._say(f"⏱ Час на борг вийшов: {self._cell(pos)['name']} закладено (+{amount} $).")
        if self.money[pid] < 0:
            self._bankrupt(pid, self.debts.get(pid, {}).get("creditor"))

    def resign(self, pid):
        """«Вийти з гри» або «Оголосити банкрутство»."""
        if self.status != PLAYING or pid not in self.active():
            raise GameError("Ти вже не в грі")
        creditor = self.debts[pid]["creditor"] if pid in self.debts else None
        self._bankrupt(pid, creditor)

    def _bankrupt(self, pid, creditor):
        name = self._name(pid)
        was_current = pid == self.current_id()
        cells = [pos for pos, o in self.owner.items() if o == pid]
        for pos in cells:   # розширення продаються банку за половину кроку
            lvl = self.level.get(pos, 0)
            if lvl and pos not in self.mortgaged:
                self.money[pid] += int(self._cell(pos)["step"] * SELL_RATE) * lvl
            self._clear_levels(pos)
        held = self.held.get(pid, {})
        if creditor is not None and creditor in self.active() and creditor != pid:
            self.money[creditor] += self.money[pid]   # мінус боржника — збиток кредитора
            for pos in cells:
                self.owner[pos] = creditor
                if pos in self.mortgaged:
                    self._pay(creditor, self._trade_fee(pos))
            for card_id, n in held.items():
                if n:
                    self.held.setdefault(creditor, {})
                    self.held[creditor][card_id] = self.held[creditor].get(card_id, 0) + n
            self._say(f"💀 {name} — банкрут. Усе майно переходить до {self._name(creditor)}.")
        else:
            for pos in cells:
                self._to_bank(pos)
            for card_id, n in held.items():
                for _ in range(n):
                    self.decks[CHANCE if card_id.startswith("c_") else EVENT].append(card_id)
            self._say(f"💀 {name} — банкрут. Фірми повертаються в банк і знову вільні.")
        self.held[pid] = {}
        self.money[pid] = 0
        self.out.append(pid)
        for d in (self.debts, self.creditor_of, self.in_check, self.rent_mod):
            d.pop(pid, None)
        if self.trade and pid in (self.trade["from"], self.trade["to"]):
            self.trade = None
        if self.auction and pid not in self.auction["passed"]:
            self.auction["passed"].append(pid)
            if not self._auction_left():
                self._finish_auction()
        if len(self.active()) <= 1:
            self._finish()
            return
        if was_current:
            self.phase = PH_END
            self._next_turn()

    # ---------- кінець гри ----------

    def capital(self, pid):
        """Гроші + вартість майна. Клітинка в заставі — за ціною мінус борг банку."""
        total = self.money[pid]
        for pos, o in self.owner.items():
            if o != pid:
                continue
            cell = self._cell(pos)
            total += cell["price"] + cell.get("step", 0) * self.level.get(pos, 0)
            if pos in self.mortgaged:
                total -= self.mortgaged[pos]["amount"]   # борг банку за заставу
        return total

    def _finish(self):
        self.status = FINISHED
        self.round = min(self.round, round_limit(self.mode, len(self.turn_order)))
        self.deadline = 0.0
        self.debts = {}
        self.auction = None
        self.trade = None
        ranking = sorted(
            ({"id": pid, "capital": self.capital(pid), "money": self.money[pid]} for pid in self.active()),
            key=lambda r: (r["capital"], r["money"]), reverse=True,
        )
        ranking += [{"id": pid, "capital": 0, "money": 0, "bankrupt": True} for pid in reversed(self.out)]
        best = (ranking[0]["capital"], ranking[0]["money"])
        winners = [r["id"] for r in ranking if (r["capital"], r["money"]) == best]
        self._snapshot()
        self.result = {"ranking": ranking, "winners": winners, "summary": self._summary()}
        names = ", ".join(self._name(w) for w in winners)
        self._say(("Нічия: " if len(winners) > 1 else "Переможець: ") + names + "!")

    def _summary(self):
        """Цікаві факти партії для екрана підсумків."""
        def best(key):
            if not self.stats:
                return None
            pid = max(self.stats, key=lambda p: self.stats[p].get(key, 0))
            value = self.stats[pid].get(key, 0)
            return {"id": pid, "value": value} if value else None
        top_cell = None
        if self.cell_income:
            pos = max(self.cell_income, key=self.cell_income.get)
            top_cell = {"pos": pos, "name": self._cell(pos)["name"], "icon": ICONS.get(self._cell(pos)["name"], ""),
                        "value": self.cell_income[pos], "owner": self.owner.get(pos)}
        return {
            "rent_got": best("rent_got"),
            "rent_paid": best("rent_paid"),
            "paid_bank": best("paid_bank"),
            "bought": best("bought"),
            "top_cell": top_cell,
            "rounds": self.round,
            "history": [dict(h) for h in self.history],
            "stats": {pid: dict(v) for pid, v in self.stats.items()},
        }

    def find_player(self, player_id):
        return next((p for p in self.players if p.id == player_id), None)

    def public(self):
        n = len(self.players)
        return {
            "code": self.code,
            "mode": self.mode,
            "mode_label": MODES[self.mode]["label"],
            "board_size": MODES[self.mode]["board_size"],
            "start_capital": self.start_capital,
            "timer": self.timer,
            "host_id": self.host_id,
            "status": self.status,
            "players": [p.public() for p in self.players],
            "turn_order": list(self.turn_order),
            "min_players": MIN_PLAYERS,
            "max_players": MAX_PLAYERS,
            "round_limit": round_limit(self.mode, n) if MIN_PLAYERS <= n <= MAX_PLAYERS else None,
            "game": self._game_public() if self.status in (PLAYING, FINISHED) else None,
        }

    def _game_public(self):
        return {
            "money": dict(self.money),
            "bonus": dict(self.bonus),
            "position": dict(self.position),
            "owner": {str(pos): pid for pos, pid in self.owner.items()},
            "current": self.current_id(),
            "round": self.round,
            "phase": self.phase,
            "dice": list(self.dice),
            "extra_roll": self.extra_roll,
            "in_check": dict(self.in_check),
            "pending": self.pending or None,
            "log": list(self.log),
            "seconds_left": max(0, round(self.deadline - time.time())) if self.deadline else None,
            "check_fee": CHECK_EXIT_FEE,
            "check_attempts": CHECK_MAX_ATTEMPTS,
            "result": self.result or None,
            "level": {str(pos): lvl for pos, lvl in self.level.items()},
            "mortgaged": {str(pos): dict(m) for pos, m in self.mortgaged.items()},
            "held": {pid: {k: v for k, v in h.items() if v} for pid, h in self.held.items()},
            "last_card": dict(self.last_card) if self.last_card else None,
            "rent_mod": dict(self.rent_mod),
            "debts": {pid: {"creditor": d["creditor"],
                            "seconds_left": max(0, round(d["deadline"] - time.time())) if d["deadline"] else None}
                      for pid, d in self.debts.items()},
            "out": list(self.out),
            "game_no": self.game_no,
            "licenses": dict(self.licenses) if self.licenses is not None else None,
            "auction": self._timed(self.auction),
            "trade": self._timed(self.trade),
            "bid_steps": list(BID_STEPS),
            "trades_left": MAX_TRADES_PER_TURN - self.trades_this_turn,
            "trade_fee_rate": TRADE_FEE_RATE,
        }

    @staticmethod
    def _timed(data):
        if not data:
            return None
        out = {k: (list(v) if isinstance(v, list) else v) for k, v in data.items() if k != "deadline"}
        out["seconds_left"] = max(0, round(data["deadline"] - time.time()))
        return out


class RoomManager:
    """Усі кімнати сервера. Зберігаються в пам'яті; постійна база — на етапі 9."""

    def __init__(self, max_rooms=MAX_ROOMS, store=None):
        self._rooms = {}
        self._lock = threading.RLock()
        self.max_rooms = max_rooms
        self.store = store          # база (етап 9); без неї кімнати живуть лише в пам'яті

    def _save(self, room):
        if self.store is not None:
            self.store.save(room)

    def load(self, rooms):
        """Кімнати з бази після перезапуску сервера."""
        with self._lock:
            for room in rooms:
                room.after_restart()
                self._rooms[room.code] = room
            return len(self._rooms)

    # --- службове ---

    def _get(self, code):
        room = self._rooms.get(normalize_code(code))
        if room is None:
            raise LobbyError("Кімнату не знайдено. Перевір код.")
        return room

    def _new_code(self):
        for _ in range(100):
            code = generate_room_code()
            if code not in self._rooms:
                return code
        raise LobbyError("Не вдалося створити кімнату, спробуй ще раз")

    @staticmethod
    def _new_player(name, existing):
        used = {p.color for p in existing}
        color = next(c for c in PLAYER_COLORS if c not in used)
        return Player(
            id=secrets.token_hex(4),
            name=name,
            color=color,
            token=secrets.token_urlsafe(16),
        )

    # --- дії ---

    def public(self, code):
        with self._lock:
            return self._get(code).public()

    def create_room(self, name, mode, capital, timer):
        name = clean_name(name)
        mode, capital, timer = clean_settings(mode, capital, timer)
        with self._lock:
            if len(self._rooms) >= self.max_rooms:
                raise LobbyError("Сервер переповнений, спробуй трохи пізніше")
            player = self._new_player(name, [])
            room = Room(
                code=self._new_code(),
                mode=mode,
                start_capital=capital,
                timer=timer,
                host_id=player.id,
                players=[player],
            )
            self._rooms[room.code] = room
            self._save(room)
            return room, player

    def join(self, code, name):
        name = clean_name(name)
        with self._lock:
            room = self._get(code)
            if room.status != LOBBY:
                raise LobbyError("Гра в цій кімнаті вже почалася")
            if len(room.players) >= MAX_PLAYERS:
                raise LobbyError(f"Кімната заповнена: максимум {MAX_PLAYERS} гравці")
            if any(p.name.casefold() == name.casefold() for p in room.players):
                raise LobbyError("Це ім'я вже зайняте в кімнаті")
            player = self._new_player(name, room.players)
            room.players.append(player)
            self._save(room)
            return room, player

    def resume(self, code, token):
        """Повернення гравця за секретним ключем (перезавантаження, обрив зв'язку)."""
        with self._lock:
            room = self._get(code)
            if isinstance(token, str) and token:
                for p in room.players:
                    if secrets.compare_digest(p.token.encode(), token.encode()):
                        p.connected = True
                        return room, p
            raise LobbyError("Не вдалося повернутися в кімнату. Увійди знову.")

    def set_connected(self, code, player_id, value):
        with self._lock:
            room = self._rooms.get(normalize_code(code))
            if room is None:
                return None
            player = room.find_player(player_id)
            if player is None:
                return None
            player.connected = value
            return room

    SIMPLE_ACTIONS = {"roll", "pay_check", "use_pass", "buy", "decline", "skip", "end_turn",
                      "pass_bid", "accept_trade", "decline_trade", "cancel_trade", "resign"}
    CELL_ACTIONS = {"build", "sell", "mortgage", "redeem"}   # потрібен номер клітинки

    def act(self, code, player_id, action, pos=None, data=None):
        """Дія гравця під час партії."""
        data = data if isinstance(data, dict) else {}
        with self._lock:
            room = self._get(code)
            if action in self.SIMPLE_ACTIONS:
                getattr(room, action)(player_id)
            elif action in self.CELL_ACTIONS:
                getattr(room, action)(player_id, pos)
            elif action == "bid":
                room.bid(player_id, data.get("step"))
            elif action == "propose_trade":
                room.propose_trade(player_id, data.get("offer"))
            else:
                raise GameError("Невідома дія")
            if room.status == PLAYING:
                room._settle()
            self._save(room)
            return room

    def rematch(self, code, player_id):
        """«Зіграти ще раз»: нова партія з тими самими гравцями й налаштуваннями."""
        with self._lock:
            old = self._get(code)
            if old.status != FINISHED:
                raise LobbyError("Нову партію можна почати після завершення цієї")
            if old.find_player(player_id) is None:
                raise LobbyError("Ти не граєш у цій кімнаті")
            room = Room(code=old.code, mode=old.mode, start_capital=old.start_capital, timer=old.timer,
                        host_id=old.host_id, players=old.players, game_no=old.game_no + 1)
            order = [p.id for p in room.players]
            _rng.shuffle(order)
            room.turn_order = order
            room.status = PLAYING
            room.setup_game()
            room._say(f"🔁 Партія №{room.game_no}! Почав {old._name(player_id)}.")
            self._rooms[room.code] = room
            self._save(room)
            return room

    def tick(self, now=None):
        """Перевіряє таймери. Повертає кімнати, де хід перейшов через час."""
        now = now or time.time()
        changed = []
        with self._lock:
            for room in self._rooms.values():
                try:
                    if room.status == PLAYING and room.tick_timers(now):
                        changed.append(room)
                except Exception:  # одна зламана кімната не зупиняє таймери інших
                    logging.getLogger("business_empire").exception("Таймер кімнати %s", room.code)
                    room.deadline = now + 30
            for room in changed:
                self._save(room)
        return changed

    def leave(self, code, player_id):
        """Вихід із лобі. Повертає кімнату або None, якщо вона спорожніла й видалена."""
        with self._lock:
            room = self._get(code)
            if room.status != LOBBY:
                raise LobbyError("Вийти під час гри можна буде, коли з'являться правила банкрутства")
            room.players = [p for p in room.players if p.id != player_id]
            if not room.players:
                del self._rooms[room.code]
                if self.store is not None:
                    self.store.delete(room.code)
                return None
            if room.host_id == player_id:
                room.host_id = room.players[0].id
            self._save(room)
            return room

    def start(self, code, player_id):
        with self._lock:
            room = self._get(code)
            if room.host_id != player_id:
                raise LobbyError("Почати гру може лише той, хто створив кімнату")
            if room.status != LOBBY:
                raise LobbyError("Гра вже почалася")
            if len(room.players) < MIN_PLAYERS:
                raise LobbyError(f"Потрібно щонайменше {MIN_PLAYERS} гравці")
            order = [p.id for p in room.players]
            _rng.shuffle(order)  # порядок ходів — випадковий
            room.turn_order = order
            room.status = PLAYING
            room.setup_game()
            self._save(room)
            return room
