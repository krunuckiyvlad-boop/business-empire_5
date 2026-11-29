"""BUSINESS EMPIRE — правила гри.

Тут немає мережі й браузера, тому правила можна перевіряти тестами окремо.
Зараз: параметри режимів (етап 1), кімнати та лобі (етап 3). Далі сюди
додаються поле, кубики, оренда, розширення, картки, аукціони, обмін і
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
            return room
