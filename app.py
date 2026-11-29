"""BUSINESS EMPIRE — сервер: налаштування, сторінки, зв'язок із гравцями, база.

Локально:   python app.py
На Render:  gunicorn -w 1 --threads 100 app:app

Правило архітектури: телефон лише надсилає прохання, а сервер перевіряє
гравця, чергу ходу, гроші й правила. Самі правила гри живуть у game.py.
"""
import os
import sqlite3
from contextlib import closing

from flask import Flask, abort, current_app, g, jsonify, render_template
from flask_socketio import SocketIO, emit

from game import is_valid_room_code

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
