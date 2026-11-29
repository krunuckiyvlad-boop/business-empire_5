"""BUSINESS EMPIRE — правила гри.

Тут немає мережі й браузера, тому правила можна перевіряти тестами окремо.
Зараз: параметри режимів (етап 1), кімнати та лобі (етап 3), поля (етап 4). Далі
сюди додаються кубики, оренда, розширення, картки, аукціони, обмін і
банкрутство. У грі немає будинків і готелів — лише розширення,
Corporation і ліцензії.
"""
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
AUCTION_BID_SECONDS = 15    # в обох режимах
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


def board_data(mode):
    """Поле для браузера: клітинки з номерами 1…N, групи й правила оренди."""
    cells = [{"pos": i + 1, "icon": ICONS.get(c["name"], ""), **c} for i, c in enumerate(BOARDS[mode])]
    return {
        "mode": mode,
        "size": len(cells),
        "cells": cells,
        "groups": GROUPS,
        "transport_rent": TRANSPORT_RENT[mode],
        "utility_mult": UTILITY_MULT[mode],
        "levels": list(MODES[mode]["levels"]),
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

_rng = secrets.SystemRandom()


class LobbyError(Exception):
    """Помилка, текст якої можна показати гравцеві."""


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

    def setup_game(self):
        """Стартові гроші з надбавкою за чергу й усі фішки на «Старті»."""
        bonuses = TURN_BONUS[(self.mode, self.start_capital)][len(self.turn_order)]
        for pid, extra in zip(self.turn_order, bonuses):
            self.bonus[pid] = extra
            self.money[pid] = self.start_capital + extra
            self.position[pid] = 1
        self.turn_index = 0
        self.round = 1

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
            "game": self._game_public() if self.status == PLAYING else None,
        }

    def _game_public(self):
        return {
            "money": dict(self.money),
            "bonus": dict(self.bonus),
            "position": dict(self.position),
            "current": self.turn_order[self.turn_index] if self.turn_order else None,
            "round": self.round,
        }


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
