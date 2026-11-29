"""BUSINESS EMPIRE — правила гри.

Тут немає мережі й браузера, тому правила можна перевіряти тестами окремо.
Зараз: параметри режимів (етап 1), кімнати та лобі (етап 3), поля (етап 4),
хід гравця (етап 5), розширення, ліцензії й застава (етап 6), аукціони та
обмін (етап 7). Далі сюди додаються картки, борги й банкрутство.
У грі немає будинків і готелів — лише розширення, Corporation і ліцензії.
"""
import math
import secrets
import threading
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


MORTGAGE_RATE = 0.50   # застава: банк дає 50% ціни
REDEEM_RATE = 0.55     # викуп: 55% ціни (50% + 10% від суми застави)
SELL_RATE = 0.50       # продаж розширення банку: половина кроку


def mortgage_value(price):
    return int(price * MORTGAGE_RATE)


def redeem_cost(price):
    return math.ceil(price * REDEEM_RATE - 1e-9)


def board_data(mode):
    """Поле для браузера: клітинки з номерами 1…N, групи й правила оренди."""
    cells = []
    for i, c in enumerate(BOARDS[mode]):
        cell = {"pos": i + 1, "icon": ICONS.get(c["name"], ""), **c}
        if "price" in c:
            cell["mortgage"] = mortgage_value(c["price"])
            cell["redeem"] = redeem_cost(c["price"])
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
    }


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
    mortgaged: set = field(default_factory=set)    # клітинки в заставі
    licenses: dict = None                          # залишок ліцензій у банку (лише стандартний режим)
    auction: dict = None                           # аукціон, що йде зараз
    trade: dict = None                             # пропозиція обміну, що чекає відповіді
    trades_this_turn: int = 0

    def setup_game(self):
        """Стартові гроші з надбавкою за чергу й усі фішки на «Старті»."""
        bonuses = TURN_BONUS[(self.mode, self.start_capital)][len(self.turn_order)]
        for pid, extra in zip(self.turn_order, bonuses):
            self.bonus[pid] = extra
            self.money[pid] = self.start_capital + extra
            self.position[pid] = 1
        lic = MODES[self.mode]["licenses"]
        self.licenses = dict(lic) if lic else None
        self.turn_index = 0
        self.round = 1
        self.phase = PH_ROLL
        self._say("Гра почалася! Перший ходить " + self._name(self.turn_order[0]) + ".")
        self._touch()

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
        if owner_id is None or pos in self.mortgaged:
            return 0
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
            elif pos in self.mortgaged:
                self._say(f"{name} стає на {place}. Вона в заставі — оренди немає.")
            else:
                rent = self.rent_for(pos, dice_total)
                self.money[pid] -= rent
                self.money[owner_id] += rent
                self._say(f"{name} стає на {place} і платить {self._name(owner_id)} оренду {rent} $.")
        elif t in (TAX, FINE):
            self.money[pid] -= cell["amount"]
            self._say(f"{name} стає на {place} і платить банку {cell['amount']} $.")
        elif t == GO_TO_CHECK:
            self._send_to_check(pid)
            self._say(f"{name} стає на {place} і йде на податкову перевірку.")
        elif t in (CHANCE, EVENT):
            self._say(f"{name} стає на {place}. Картки з'являться на наступних етапах.")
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
                self.money[pid] -= CHECK_EXIT_FEE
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
        del self.in_check[pid]
        self.money[pid] -= CHECK_EXIT_FEE
        self._say(f"{self._name(pid)} платить {CHECK_EXIT_FEE} $ і виходить з перевірки.")
        self._touch()

    def buy(self, pid):
        self._require_turn(pid, PH_BUY)
        cell = self._cell(self.pending)
        if self.money[pid] < cell["price"]:
            raise GameError("Не вистачає грошей на купівлю")
        self.money[pid] -= cell["price"]
        self.owner[self.pending] = pid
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
        return [p for p in self.turn_order if p not in a["passed"] and p != a["leader"]]

    def bid(self, pid, step):
        a = self.auction
        if self.status != PLAYING or not a:
            raise GameError("Аукціону зараз немає")
        if pid not in self.turn_order:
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
            self.money[a["leader"]] -= a["price"]
            self.owner[a["pos"]] = a["leader"]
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

    @staticmethod
    def _trade_fee(cell):
        return math.ceil(mortgage_value(cell["price"]) * TRADE_FEE_RATE - 1e-9)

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
        fee_a = sum(self._trade_fee(self._cell(p)) for p in t["get"] if p in self.mortgaged)
        fee_b = sum(self._trade_fee(self._cell(p)) for p in t["give"] if p in self.mortgaged)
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
        to = offer.get("to")
        if to not in self.turn_order or to == pid:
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
        """Аукціон і обмін мають власний час. Повертає True, якщо щось змінилося."""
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
        if self.money[pid] < cell["step"]:
            return f"Не вистачає грошей: потрібно {cell['step']} $"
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
        group = self._group(cell["group"])
        if lvl < max(self.level.get(g, 0) for g in group):
            return "Продавай рівномірно: спершу з інших клітинок групи"
        if self.licenses is not None and lvl == self._max_level():
            need = self._max_level() - 1
            if self.licenses["expansion"] < need:
                return f"Щоб продати Corporation, у банку мають бути {need} ліцензії на розширення"
        return None

    def mortgage_error(self, pid, pos):
        cell = self._cell(pos)
        if pos in self.mortgaged:
            return "Клітинка вже в заставі"
        if cell["type"] == BUSINESS and any(self.level.get(g, 0) for g in self._group(cell["group"])):
            return "Спершу продай розширення в цій групі"
        return None

    def build(self, pid, pos):
        cell = self._my_cell(pid, pos, (BUSINESS,))
        err = self.build_error(pid, pos)
        if err:
            raise GameError(err)
        lvl = self.level.get(pos, 0) + 1
        self.money[pid] -= cell["step"]
        self.level[pos] = lvl
        if self.licenses is not None:
            if lvl == self._max_level():
                self.licenses["corporation"] -= 1
                self.licenses["expansion"] += lvl - 1  # розширення стають Corporation
            else:
                self.licenses["expansion"] -= 1
        self._say(f"{self._name(pid)} будує {self._level_name(lvl)}: "
                  f"{ICONS.get(cell['name'], '')} {cell['name']} (−{cell['step']} $).")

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
        money = mortgage_value(cell["price"])
        self.mortgaged.add(pos)
        self.money[pid] += money
        self._say(f"{self._name(pid)} закладає {cell['name']} (+{money} $).")

    def redeem(self, pid, pos):
        cell = self._my_cell(pid, pos)
        if pos not in self.mortgaged:
            raise GameError("Клітинка не в заставі")
        cost = redeem_cost(cell["price"])
        if self.money[pid] < cost:
            raise GameError(f"Не вистачає грошей: потрібно {cost} $")
        self.mortgaged.discard(pos)
        self.money[pid] -= cost
        self._say(f"{self._name(pid)} викуповує {cell['name']} (−{cost} $).")

    def end_turn(self, pid):
        self._require_turn(pid, PH_END)
        self._no_trade()
        self._next_turn()

    def _next_turn(self):
        self.doubles_in_row = 0
        self.extra_roll = False
        self.pending = 0
        self.trade = None
        self.trades_this_turn = 0
        self.turn_index = (self.turn_index + 1) % len(self.turn_order)
        if self.turn_index == 0:
            self.round += 1
            if self.round > round_limit(self.mode, len(self.turn_order)):
                self._finish()
                return
        self.phase = PH_ROLL
        self._touch()

    def timeout(self):
        """Час на хід вийшов: хід переходить до наступного гравця."""
        pid = self.current_id()
        if self.phase == PH_BUY:
            cell = self._cell(self.pending)
            self._say(f"Час вийшов: {cell['name']} лишається в банку.")
        self._say(f"Час {self._name(pid)} вийшов, хід переходить далі.")
        self._next_turn()

    # ---------- кінець гри ----------

    def capital(self, pid):
        """Гроші + вартість майна. Клітинка в заставі — за ціною мінус борг банку."""
        total = self.money[pid]
        for pos, o in self.owner.items():
            if o != pid:
                continue
            cell = self._cell(pos)
            total += cell["price"] - (mortgage_value(cell["price"]) if pos in self.mortgaged else 0)
            total += cell.get("step", 0) * self.level.get(pos, 0)
        return total

    def _finish(self):
        self.status = FINISHED
        self.round = round_limit(self.mode, len(self.turn_order))
        self.deadline = 0.0
        ranking = sorted(
            ({"id": pid, "capital": self.capital(pid), "money": self.money[pid]} for pid in self.turn_order),
            key=lambda r: (r["capital"], r["money"]), reverse=True,
        )
        best = (ranking[0]["capital"], ranking[0]["money"])
        winners = [r["id"] for r in ranking if (r["capital"], r["money"]) == best]
        self.result = {"ranking": ranking, "winners": winners}
        names = ", ".join(self._name(w) for w in winners)
        self._say(("Нічия: " if len(winners) > 1 else "Переможець: ") + names + "!")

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
            "mortgaged": sorted(self.mortgaged),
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

    def __init__(self, max_rooms=MAX_ROOMS):
        self._rooms = {}
        self._lock = threading.RLock()
        self.max_rooms = max_rooms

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

    SIMPLE_ACTIONS = {"roll", "pay_check", "buy", "decline", "skip", "end_turn",
                      "pass_bid", "accept_trade", "decline_trade", "cancel_trade"}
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
            return room

    def tick(self, now=None):
        """Перевіряє таймери. Повертає кімнати, де хід перейшов через час."""
        now = now or time.time()
        changed = []
        with self._lock:
            for room in self._rooms.values():
                if room.status == PLAYING and room.tick_timers(now):
                    changed.append(room)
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
                return None
            if room.host_id == player_id:
                room.host_id = room.players[0].id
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
            return room
