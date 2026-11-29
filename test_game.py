"""Автоматичні перевірки. Запуск: pytest"""
import os
import tempfile

import pytest

# База тестів — у тимчасовій папці, щоб не створювати файл у проєкті.
os.environ.setdefault("DATABASE_PATH", os.path.join(tempfile.mkdtemp(), "import.db"))

from game import MODES, QUICK, STANDARD, generate_room_code, is_valid_room_code, round_limit  # noqa: E402


# ---------- Правила ----------

def test_round_limits():
    assert round_limit(STANDARD, 4) == 45
    assert round_limit(STANDARD, 2) == 60
    assert round_limit(QUICK, 3) == 25
    assert round_limit(QUICK, 2) == 35


def test_only_2_to_4_players():
    with pytest.raises(ValueError):
        round_limit(STANDARD, 5)


def test_licenses_only_in_standard():
    assert MODES[STANDARD]["licenses"] == {"expansion": 16, "corporation": 12}
    assert MODES[QUICK]["licenses"] is None


def test_room_code():
    for _ in range(200):
        assert is_valid_room_code(generate_room_code())
    assert not is_valid_room_code("ABC10O")


# ---------- Сервер ----------

@pytest.fixture
def app(tmp_path):
    from app import Config, create_app

    class TestConfig(Config):
        TESTING = True
        SECRET_KEY = "test-secret"
        DATABASE_PATH = str(tmp_path / "test.db")

    return create_app(TestConfig)


@pytest.fixture
def client(app):
    return app.test_client()


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}


def test_pages_open(client):
    assert client.get("/").status_code == 200
    assert client.get("/lobby").status_code == 200
    assert client.get("/game/ABC234").status_code == 200


def test_bad_room_code_is_404(client):
    assert client.get("/game/bad").status_code == 404


def test_socket_hello_and_ping(app):
    from app import socketio

    sio = socketio.test_client(app)
    assert sio.is_connected()
    assert any(m["name"] == "server_hello" for m in sio.get_received())
    assert sio.emit("ping_server", {}, callback=True) == {"ok": True}
    sio.disconnect()
