"""BUSINESS EMPIRE — сервер: налаштування, сторінки, зв'язок із гравцями, база.

Локально:   python app.py
На Render:  gunicorn -w 1 --threads 100 app:app

Правило архітектури: телефон лише надсилає прохання, а сервер перевіряє
гравця, чергу ходу, гроші й правила. Самі правила гри живуть у game.py.
"""
import functools
import os
import sqlite3
import threading
import time
from contextlib import closing

from flask import Flask, abort, current_app, g, jsonify, render_template, request
from flask_socketio import SocketIO, emit
from flask_socketio import join_room as sio_join_room
from flask_socketio import leave_room as sio_leave_room

from game import MODES, LobbyError, RoomManager, board_data, is_valid_room_code

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


# ---------- Налаштування (секрети — зі змінних середовища) ----------

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
    DEBUG = os.environ.get("FLASK_DEBUG") == "1"
    # SQLite — для розробки. На безкоштовному Render файл зникає після
    # перезапуску, тому до етапу 9 обираємо постійну базу.
    DATABASE_PATH = os.environ.get(
        "DATABASE_PATH", os.path.join(BASE_DIR, "business_empire.db")
    )
    # None = дозволено лише той самий сайт. Кілька адрес — через кому.
    CORS_ORIGINS = (
        os.environ["CORS_ORIGINS"].split(",")
        if os.environ.get("CORS_ORIGINS")
        else None
    )
    TESTING = False


# ---------- База ----------

SCHEMA = """
CREATE TABLE IF NOT EXISTS rooms (
    code        TEXT PRIMARY KEY,
    mode        TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'lobby',
    state_json  TEXT NOT NULL DEFAULT '{}',
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE_PATH"])
        g.db.row_factory = sqlite3.Row
    return g.db


def init_db(app):
    with closing(sqlite3.connect(app.config["DATABASE_PATH"])) as conn:
        conn.executescript(SCHEMA)
        conn.commit()

    @app.teardown_appcontext
    def _close_db(_exc=None):
        db = g.pop("db", None)
        if db is not None:
            db.close()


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
        for room in rooms.tick(time.time()):
            _broadcast(room)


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

    @app.get("/health")
    def health():
        """Перевірка для Render: сервер живий."""
        return jsonify(status="ok")


# ---------- Збирання застосунку ----------

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    register_routes(app)
    socketio.init_app(
        app,
        async_mode="threading",
        cors_allowed_origins=app.config["CORS_ORIGINS"],
    )
    init_db(app)
    if not app.config.get("TESTING"):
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
