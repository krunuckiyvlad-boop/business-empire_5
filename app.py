"""BUSINESS EMPIRE — сервер: налаштування, сторінки, зв'язок із гравцями, база.

База (етап 9): якщо в Render задано DATABASE_URL (Neon Postgres), кімнати
зберігаються там і переживають сон і перезапуск сервера. Без DATABASE_URL —
локальний файл SQLite (для перевірки на своєму комп'ютері).

Локально:   python app.py
На Render:  gunicorn -w 1 --threads 100 app:app

Правило архітектури: телефон лише надсилає прохання, а сервер перевіряє
гравця, чергу ходу, гроші й правила. Самі правила гри живуть у game.py.
"""
import functools
import logging
import os
import sqlite3
import threading
import time

from flask import Flask, Response, abort, jsonify, render_template, request, send_from_directory
from flask_socketio import SocketIO, emit
from flask_socketio import join_room as sio_join_room
from flask_socketio import leave_room as sio_leave_room
from werkzeug.middleware.proxy_fix import ProxyFix

from game import MODES, LobbyError, Room, RoomManager, board_data, is_valid_room_code

log = logging.getLogger("business_empire")

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


# ---------- Налаштування (секрети — зі змінних середовища) ----------

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
    DEBUG = os.environ.get("FLASK_DEBUG") == "1"
    # Постійна база Neon: посилання postgresql://… задається в Render як DATABASE_URL.
    DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
    # Без DATABASE_URL — файл SQLite (на Render він зникає після перезапуску).
    DATABASE_PATH = os.environ.get(
        "DATABASE_PATH", os.path.join(BASE_DIR, "business_empire.db")
    )
    # None = дозволено лише той самий сайт. Кілька адрес — через кому.
    CORS_ORIGINS = (
        os.environ["CORS_ORIGINS"].split(",")
        if os.environ.get("CORS_ORIGINS")
        else None
    )
    # Код підтвердження сайту з Google Search Console (необов'язково)
    GOOGLE_SITE_VERIFICATION = os.environ.get("GOOGLE_SITE_VERIFICATION", "").strip()
    TESTING = False


# ---------- База ----------

SCHEMA = """
CREATE TABLE IF NOT EXISTS rooms (
    code        TEXT PRIMARY KEY,
    mode        TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'lobby',
    state_json  TEXT NOT NULL DEFAULT '{}',
    created_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""
KEEP_DAYS = 7   # кімнати без змін довше тижня видаляються


class Storage:
    """Збереження кімнат: Postgres (Neon), якщо є посилання, інакше файл SQLite."""

    def __init__(self, url="", path=""):
        self.url = url
        self.path = path
        self.pg = bool(url)
        self.ph = "%s" if self.pg else "?"
        self._conn = None
        self._lock = threading.Lock()

    def _connect(self):
        if self.pg:
            import psycopg   # лише коли є Neon
            return psycopg.connect(self.url, autocommit=True, connect_timeout=10)
        return sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)

    def _run(self, sql, params=(), fetch=False):
        """Виконує запит. Neon закриває неактивні з'єднання, тому при помилці — нове з'єднання і ще спроба."""
        with self._lock:
            for attempt in (1, 2):
                try:
                    if self._conn is None:
                        self._conn = self._connect()
                    cur = self._conn.cursor()
                    cur.execute(sql, params)
                    rows = cur.fetchall() if fetch else None
                    cur.close()
                    return rows
                except Exception:
                    try:
                        if self._conn is not None:
                            self._conn.close()
                    except Exception:
                        pass
                    self._conn = None
                    if attempt == 2:
                        raise

    def init(self):
        self._run(SCHEMA)
        old = ("NOW() - INTERVAL '%d days'" % KEEP_DAYS) if self.pg else ("datetime('now', '-%d days')" % KEEP_DAYS)
        self._run("DELETE FROM rooms WHERE updated_at < " + old)

    def save(self, room):
        p = self.ph
        try:
            self._run(
                f"INSERT INTO rooms (code, mode, status, state_json, updated_at) "
                f"VALUES ({p}, {p}, {p}, {p}, CURRENT_TIMESTAMP) "
                f"ON CONFLICT (code) DO UPDATE SET status = EXCLUDED.status, "
                f"state_json = EXCLUDED.state_json, updated_at = CURRENT_TIMESTAMP",
                (room.code, room.mode, room.status, room.to_json()),
            )
        except Exception:
            log.exception("Не вдалося зберегти кімнату %s", room.code)

    def delete(self, code):
        try:
            self._run(f"DELETE FROM rooms WHERE code = {self.ph}", (code,))
        except Exception:
            log.exception("Не вдалося видалити кімнату %s", code)

    def load_all(self):
        rooms = []
        for (text,) in self._run("SELECT state_json FROM rooms", fetch=True) or []:
            try:
                rooms.append(Room.from_json(text))
            except Exception:
                log.exception("Пошкоджена кімната в базі — пропускаю")
        return rooms


# ---------- Зв'язок із гравцями ----------

socketio = SocketIO()


@socketio.on("connect")
def on_connect(auth=None):
    emit("server_hello", {"ok": True})


@socketio.on("ping_server")
def on_ping(data=None):
    return {"ok": True}


# ---------- Лобі ----------
# Кожна дія відповідає телефону через callback: {"ok": True, ...} або
# {"ok": False, "error": "текст для гравця"}. Зміни в кімнаті отримують
# усі її гравці подією "room_state".

rooms = RoomManager()
sessions = {}                 # sid з'єднання -> (код кімнати, id гравця)
sessions_lock = threading.Lock()


def _ok(**data):
    return {"ok": True, **data}


def _fail(message):
    return {"ok": False, "error": message}


def lobby_action(fn):
    """Перетворює помилки правил на відповідь {"ok": False, ...}."""
    @functools.wraps(fn)
    def wrapper(data=None, *args):
        if not isinstance(data, dict):
            data = {}
        try:
            return fn(data)
        except LobbyError as exc:
            return _fail(str(exc))
        except Exception:  # несподівана помилка не повинна «вішати» гру
            log.exception("Помилка в обробнику %s", fn.__name__)
            return _fail("Сервер не відповідає. Спробуй ще раз.")
    return wrapper


def _bind(room, player):
    """Прив'язує це з'єднання до гравця й додає його в канал кімнати."""
    with sessions_lock:
        sessions[request.sid] = (room.code, player.id)
    sio_join_room(room.code)


def _current():
    with sessions_lock:
        found = sessions.get(request.sid)
    if found is None:
        raise LobbyError("Ти не в кімнаті. Онови сторінку.")
    return found


def _broadcast(room):
    socketio.emit("room_state", room.public(), to=room.code)


@socketio.on("room_info")
@lobby_action
def on_room_info(data):
    return _ok(room=rooms.public(data.get("code")))


@socketio.on("create_room")
@lobby_action
def on_create_room(data):
    room, player = rooms.create_room(
        data.get("name"), data.get("mode"), data.get("capital"), data.get("timer")
    )
    _bind(room, player)
    return _ok(code=room.code, player_id=player.id, token=player.token, room=room.public())


@socketio.on("join_room")
@lobby_action
def on_join_room(data):
    room, player = rooms.join(data.get("code"), data.get("name"))
    _bind(room, player)
    _broadcast(room)
    return _ok(code=room.code, player_id=player.id, token=player.token, room=room.public())


@socketio.on("resume")
@lobby_action
def on_resume(data):
    room, player = rooms.resume(data.get("code"), data.get("token"))
    _bind(room, player)
    _broadcast(room)
    return _ok(code=room.code, player_id=player.id, room=room.public())


@socketio.on("leave_room")
@lobby_action
def on_leave_room(data):
    code, player_id = _current()
    room = rooms.leave(code, player_id)
    with sessions_lock:
        for sid, value in list(sessions.items()):
            if value == (code, player_id):
                del sessions[sid]
    sio_leave_room(code)
    if room is not None:
        _broadcast(room)
    return _ok()


@socketio.on("start_game")
@lobby_action
def on_start_game(data):
    code, player_id = _current()
    room = rooms.start(code, player_id)
    _broadcast(room)
    return _ok()


@socketio.on("rematch")
@lobby_action
def on_rematch(data):
    """«Зіграти ще раз» після фіналу."""
    code, player_id = _current()
    room = rooms.rematch(code, player_id)
    _broadcast(room)
    return _ok()


@socketio.on("game_action")
@lobby_action
def on_game_action(data):
    """Хід гравця: roll, pay_check, buy, decline, end_turn,
    build, sell, mortgage, redeem (з номером клітинки pos),
    bid (step), pass_bid, propose_trade (offer), accept_trade, decline_trade, cancel_trade."""
    code, player_id = _current()
    room = rooms.act(code, player_id, data.get("action"), data.get("pos"), data)
    _broadcast(room)
    return _ok()


# Таймер ходу: раз на секунду перевіряє, чи не вийшов у когось час.
_timer_started = False
_timer_lock = threading.Lock()


def _timer_loop():
    while True:
        socketio.sleep(1)
        try:
            for room in rooms.tick(time.time()):
                _broadcast(room)
        except Exception:  # таймер не має зупинятися через одну помилку
            log.exception("Помилка таймера")


def start_timer():
    global _timer_started
    with _timer_lock:
        if not _timer_started:
            _timer_started = True
            socketio.start_background_task(_timer_loop)


@socketio.on("disconnect")
def on_disconnect(*args):
    with sessions_lock:
        found = sessions.pop(request.sid, None)
        still_here = found is not None and found in sessions.values()
    if found is None or still_here:
        return
    room = rooms.set_connected(found[0], found[1], False)
    if room is not None:
        _broadcast(room)


# ---------- Сторінки ----------

def register_routes(app):
    @app.get("/")
    def index():
        return render_template("index.html", page="home")

    @app.get("/lobby")
    def lobby():
        return render_template("index.html", page="lobby")

    @app.get("/game/<code>")
    def game_page(code):
        code = code.upper()
        if not is_valid_room_code(code):
            abort(404)
        return render_template("index.html", page="game", room_code=code)

    @app.get("/api/board/<mode>")
    def board(mode):
        """Клітинки поля для браузера (однакові для всіх кімнат цього режиму)."""
        if mode not in MODES:
            abort(404)
        return jsonify(board_data(mode))

    # ---------- Застосунок на телефоні і пошук у Google ----------

    @app.context_processor
    def seo_settings():
        return {"google_verification": app.config.get("GOOGLE_SITE_VERIFICATION", "")}

    @app.get("/sw.js")
    def service_worker():
        """Службовий файл застосунку має лежати в корені сайту."""
        resp = send_from_directory(app.static_folder, "sw.js", mimetype="application/javascript")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.get("/robots.txt")
    def robots():
        base = request.url_root.rstrip("/")
        text = f"User-agent: *\nAllow: /\nDisallow: /game/\nDisallow: /api/\nSitemap: {base}/sitemap.xml\n"
        return Response(text, mimetype="text/plain")

    @app.get("/sitemap.xml")
    def sitemap():
        base = request.url_root.rstrip("/")
        urls = "".join(f"<url><loc>{base}{path}</loc></url>" for path in ("/", "/lobby"))
        xml = ('<?xml version="1.0" encoding="UTF-8"?>'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + urls + "</urlset>")
        return Response(xml, mimetype="application/xml")

    @app.get("/health")
    def health():
        """Перевірка для Render: сервер живий."""
        return jsonify(status="ok")


# ---------- Збирання застосунку ----------

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    # Render стоїть перед сервером як проксі: беремо від нього https і адресу сайту
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
    register_routes(app)
    socketio.init_app(
        app,
        async_mode="threading",
        cors_allowed_origins=app.config["CORS_ORIGINS"],
    )
    if not app.config.get("TESTING"):
        storage = Storage(app.config["DATABASE_URL"], app.config["DATABASE_PATH"])
        try:
            storage.init()
            rooms.store = storage
            count = rooms.load(storage.load_all())
            log.warning("База: %s, відновлено кімнат: %d", "Neon Postgres" if storage.pg else "SQLite", count)
        except Exception:
            log.exception("База недоступна — кімнати житимуть лише в пам'яті")
        start_timer()
    return app


app = create_app()


if __name__ == "__main__":
    socketio.run(
        app,
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=app.config["DEBUG"],
        allow_unsafe_werkzeug=True,
    )
