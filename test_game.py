"""Автоматичні перевірки. Запуск: pytest"""
import os
import tempfile

import pytest

# База тестів — у тимчасовій папці, щоб не створювати файл у проєкті.
os.environ.setdefault("DATABASE_PATH", os.path.join(tempfile.mkdtemp(), "import.db"))

from game import (  # noqa: E402
    MODES, PLAYING, QUICK, STANDARD, LobbyError, RoomManager,
    generate_room_code, is_valid_room_code, round_limit,
)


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


# ---------- Лобі ----------

def make_room(mgr=None, name="Оля", mode=STANDARD, capital=1500, timer=True):
    mgr = mgr or RoomManager()
    room, host = mgr.create_room(name, mode, capital, timer)
    return mgr, room, host


def test_create_room():
    mgr, room, host = make_room()
    assert is_valid_room_code(room.code)
    assert room.host_id == host.id
    assert room.public()["players"][0]["name"] == "Оля"
    assert "token" not in room.public()["players"][0]


@pytest.mark.parametrize("mode,capital,timer", [
    ("chess", 1500, True),
    (STANDARD, 800, True),      # 800 є лише у швидкому режимі
    (QUICK, 1500, True),
    (STANDARD, "abc", True),
    (STANDARD, True, True),
    (STANDARD, 1500, "yes"),
])
def test_bad_settings(mode, capital, timer):
    with pytest.raises(LobbyError):
        RoomManager().create_room("Оля", mode, capital, timer)


@pytest.mark.parametrize("name", ["", "   ", None, "x" * 17, "a\x07b"])
def test_bad_names(name):
    with pytest.raises(LobbyError):
        RoomManager().create_room(name, STANDARD, 1500, True)


def test_join_and_colors_unique():
    mgr, room, _ = make_room()
    for n in ["Ліза", "Макс", "Іра"]:
        mgr.join(room.code.lower(), n)  # код можна ввести малими літерами
    colors = [p.color for p in room.players]
    assert len(set(colors)) == 4


def test_room_full():
    mgr, room, _ = make_room()
    for n in ["Б", "В", "Г"]:
        mgr.join(room.code, n)
    with pytest.raises(LobbyError):
        mgr.join(room.code, "Д")


def test_duplicate_name():
    mgr, room, _ = make_room()
    with pytest.raises(LobbyError):
        mgr.join(room.code, "оля")


def test_unknown_room():
    with pytest.raises(LobbyError):
        RoomManager().join("ABCDEF", "Оля")


def test_resume_with_token():
    mgr, room, host = make_room()
    mgr.set_connected(room.code, host.id, False)
    _, again = mgr.resume(room.code, host.token)
    assert again.id == host.id and again.connected
    with pytest.raises(LobbyError):
        mgr.resume(room.code, "wrong-token")


def test_host_passes_on_leave_and_empty_room_deleted():
    mgr, room, host = make_room()
    _, guest = mgr.join(room.code, "Ліза")
    room = mgr.leave(room.code, host.id)
    assert room.host_id == guest.id
    assert mgr.leave(room.code, guest.id) is None
    with pytest.raises(LobbyError):
        mgr.public(room.code)


def test_start_rules():
    mgr, room, host = make_room()
    with pytest.raises(LobbyError):
        mgr.start(room.code, host.id)          # замало гравців
    _, guest = mgr.join(room.code, "Ліза")
    with pytest.raises(LobbyError):
        mgr.start(room.code, guest.id)         # почати може лише хост
    room = mgr.start(room.code, host.id)
    assert room.status == PLAYING
    assert sorted(room.turn_order) == sorted([host.id, guest.id])
    assert room.public()["round_limit"] == 60
    with pytest.raises(LobbyError):
        mgr.join(room.code, "Макс")            # після старту увійти не можна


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


def test_socket_lobby_flow(app):
    from app import socketio

    host = socketio.test_client(app)
    guest = socketio.test_client(app)

    created = host.emit("create_room", {"name": "Оля", "mode": "quick", "capital": 800, "timer": False}, callback=True)
    assert created["ok"], created
    code = created["code"]

    assert guest.emit("room_info", {"code": code}, callback=True)["ok"]
    joined = guest.emit("join_room", {"code": code, "name": "Ліза"}, callback=True)
    assert joined["ok"], joined

    bad = guest.emit("start_game", {}, callback=True)
    assert bad["ok"] is False and bad["error"]

    host.get_received()
    assert host.emit("start_game", {}, callback=True)["ok"]
    states = [m for m in host.get_received() if m["name"] == "room_state"]
    assert states and states[-1]["args"][0]["status"] == "playing"

    host.disconnect()
    guest.disconnect()


# ---------- Поля ----------

from game import BOARDS, BUSINESS, TRANSPORT, UTILITY, TURN_BONUS, board_data  # noqa: E402


@pytest.mark.parametrize("mode,size,biz,transport,utility,total", [
    (STANDARD, 40, 22, 4, 2, 5990),
    (QUICK, 32, 16, 2, 2, 4000),
])
def test_board_matches_stage1(mode, size, biz, transport, utility, total):
    cells = BOARDS[mode]
    assert len(cells) == size
    assert sum(c["type"] == BUSINESS for c in cells) == biz
    assert sum(c["type"] == TRANSPORT for c in cells) == transport
    assert sum(c["type"] == UTILITY for c in cells) == utility
    assert sum(c.get("price", 0) for c in cells) == total
    side = size // 4
    corners = [cells[i * side]["type"] for i in range(4)]
    assert corners == ["start", "check", "forum", "go_to_check"]
    levels = len(MODES[mode]["levels"])
    for c in cells:
        if c["type"] == BUSINESS:
            assert len(c["rents"]) == levels + 1


def test_board_data_numbers_cells():
    data = board_data(QUICK)
    assert [c["pos"] for c in data["cells"]] == list(range(1, 33))
    assert data["cells"][31]["name"] == "Фондова біржа"


def test_start_money_with_bonus():
    mgr = RoomManager()
    room, host = mgr.create_room("Оля", QUICK, 1200, True)
    for n in ["Б", "В", "Г"]:
        mgr.join(room.code, n)
    room = mgr.start(room.code, host.id)
    bonuses = TURN_BONUS[(QUICK, 1200)][4]
    for pid, extra in zip(room.turn_order, bonuses):
        assert room.money[pid] == 1200 + extra
        assert room.position[pid] == 1
    game = room.public()["game"]
    assert game["current"] == room.turn_order[0]
    assert game["round"] == 1


# ---------- Хід (етап 5) ----------

from game import PH_BUY, PH_END, PH_ROLL, FINISHED, GameError  # noqa: E402


def started(mode=STANDARD, capital=1500, players=2, timer=False):
    mgr = RoomManager()
    room, host = mgr.create_room("Оля", mode, capital, timer)
    for n in ["Ліза", "Макс", "Іра"][: players - 1]:
        mgr.join(room.code, n)
    room = mgr.start(room.code, host.id)
    return mgr, room, room.turn_order


def skip_buy(room, pid):
    """Не купувати й усім сказати «пас» на аукціоні."""
    room.decline(pid)
    for p in room.turn_order:
        if room.auction and p not in room.auction["passed"]:
            room.pass_bid(p)


def test_roll_move_buy_and_rent():
    mgr, room, (a, b) = started()
    start_a = room.money[a]
    room.roll(a, dice=(1, 3))              # 1 + 4 = клітинка 5 — податок 150
    assert room.position[a] == 5 and room.money[a] == start_a - 150
    assert room.phase == PH_END
    with pytest.raises(GameError):
        room.roll(a, dice=(1, 1))          # вже кинула
    room.end_turn(a)
    room.roll(b, dice=(2, 4))              # 1 + 6 = 7, Супермаркет 110
    assert room.phase == PH_BUY and room.pending == 7
    room.buy(b)
    assert room.owner[7] == b and room.money[b] == 1500 - 110
    room.end_turn(b)
    room.roll(a, dice=(1, 1))              # 5 + 2 = 7 — оренда 30, дубль
    assert room.money[b] == 1500 - 110 + 30
    assert room.phase == PH_ROLL and room.extra_roll


def test_group_doubles_rent_and_transport_count():
    mgr, room, (a, b) = started()
    for pos in (7, 9, 10):
        room.owner[pos] = b
    assert room.rent_for(7, 7) == 60
    room.owner[6] = b
    room.owner[16] = b
    assert room.rent_for(6, 7) == 120
    room.owner[13] = b
    assert room.rent_for(13, 8) == 80


def test_pass_start_and_three_doubles():
    mgr, room, (a, b) = started()
    room.position[a] = 38
    room.roll(a, dice=(1, 3))              # 38 + 4 → 2, проходить старт
    assert room.position[a] == 2 and room.money[a] == 1500 + 150
    skip_buy(room, a)
    room.end_turn(a)
    room.roll(b, dice=(1, 1))
    if room.phase == PH_BUY:
        skip_buy(room, b)
    room.roll(b, dice=(2, 2))
    if room.phase == PH_BUY:
        skip_buy(room, b)
    room.roll(b, dice=(3, 3))              # третій дубль
    assert b in room.in_check and room.position[b] == 11 and room.phase == PH_END


def test_check_exit_rules():
    mgr, room, (a, b) = started()
    room._send_to_check(a)
    room.roll(a, dice=(1, 2))
    assert room.in_check[a] == 1 and room.phase == PH_END
    room.end_turn(a); room.roll(b, dice=(1, 3)); room.end_turn(b)
    room.pay_check(a)
    assert a not in room.in_check and room.money[a] == 1500 - 50
    room.roll(a, dice=(1, 2))
    assert room.position[a] == 14


def test_round_limit_finishes_game():
    mgr, room, (a, b) = started()
    room.round = 60
    room.turn_index = 1
    room.phase = PH_END
    room.owner[40] = a
    room.end_turn(b)
    assert room.status == FINISHED
    assert room.result["winners"] == [a]


def test_timer_passes_turn():
    mgr, room, (a, b) = started(timer=True)
    room.deadline = 1
    changed = mgr.tick(now=10)
    assert changed == [room] and room.current_id() == b


# ---------- Етап 6: розширення, ліцензії, застава ----------

def own_brown(room, pid):
    room.owner[2] = pid      # Продуктова крамниця 70, крок 40
    room.owner[4] = pid      # Мінімаркет 80, крок 40


def test_build_needs_full_group_and_even():
    mgr, room, (a, b) = started()
    room.owner[2] = a
    with pytest.raises(GameError, match="всю групу"):
        room.build(a, 2)
    room.owner[4] = a
    room.build(a, 2)
    assert room.level[2] == 1 and room.money[a] == 1500 - 40
    with pytest.raises(GameError, match="рівномірно"):
        room.build(a, 2)
    room.build(a, 4)
    room.build(a, 2)
    assert room.rent_for(2, 7) == 175      # Розширення 2
    assert room.licenses == {"expansion": 13, "corporation": 12}


def test_corporation_returns_expansion_licenses():
    mgr, room, (a, b) = started()
    own_brown(room, a)
    for pos in (2, 4, 2, 4):
        room.build(a, pos)
    assert room.licenses["expansion"] == 12
    room.build(a, 2)                        # Corporation
    assert room.level[2] == 3 and room.rent_for(2, 7) == 315
    assert room.licenses == {"expansion": 14, "corporation": 11}
    with pytest.raises(GameError, match="Corporation"):
        room.build(a, 2)
    room.sell(a, 2)                         # назад до Розширення 2
    assert room.level[2] == 2 and room.money[a] == 1500 - 200 + 20
    assert room.licenses == {"expansion": 12, "corporation": 12}


def test_licenses_run_out():
    mgr, room, (a, b) = started()
    own_brown(room, a)
    room.licenses["expansion"] = 0
    with pytest.raises(GameError, match="Ліцензії"):
        room.build(a, 2)


def test_quick_mode_no_license_limit():
    mgr, room, (a, b) = started(mode=QUICK, capital=1200)
    assert room.licenses is None
    room.owner[2] = a; room.owner[4] = a
    room.build(a, 2); room.build(a, 4); room.build(a, 2)   # 2 рівні: розш. 1 і Corporation
    assert room.level[2] == 2 and room.rent_for(2, 7) == 400


def test_mortgage_and_redeem():
    mgr, room, (a, b) = started()
    own_brown(room, a)
    room.build(a, 2)                        # Продуктова крамниця 70 + розширення 40
    room.mortgage(a, 2)                     # 55% від 110 = 61 (з розширеннями)
    assert room.mortgaged[2]["amount"] == 61 and room.money[a] == 1500 - 40 + 61
    assert room.rent_for(2, 7) == 70        # оренда за фірму в заставі йде
    with pytest.raises(GameError, match="застав"):
        room.build(a, 4)
    with pytest.raises(GameError, match="застав"):
        room.sell(a, 2)
    room.redeem(a, 2)                       # викуп — та сама сума
    assert 2 not in room.mortgaged and room.money[a] == 1500 - 40


def test_cell_actions_only_own_cells_and_turn():
    mgr, room, (a, b) = started()
    own_brown(room, a)
    with pytest.raises(GameError, match="не твій хід"):
        room.build(b, 2)
    room.owner[6] = b
    with pytest.raises(GameError, match="не твоя"):
        room.mortgage(a, 6)
    with pytest.raises(GameError):
        mgr.act(room.code, a, "build", "2")     # номер має бути числом
    with pytest.raises(GameError, match="Невідома"):
        mgr.act(room.code, a, "explode", 2)
    mgr.act(room.code, a, "build", 2)
    assert room.level[2] == 1


def test_mortgage_expires_after_one_round():
    mgr, room, (a, b) = started()
    room.owner[6] = a                       # Автоперевізник
    room.mortgage(a, 6)
    room.phase = PH_END; room.end_turn(a)   # кінець мого ходу в колі 1 — ще моя
    assert room.owner[6] == a
    room.phase = PH_END; room.end_turn(b)
    assert room.round == 2 and room.current_id() == a and room.owner[6] == a
    room.phase = PH_END; room.end_turn(a)   # кінець мого ходу в колі 2 — фірма йде банку
    assert 6 not in room.owner and 6 not in room.mortgaged


def test_capital_counts_levels_and_mortgage():
    mgr, room, (a, b) = started()
    own_brown(room, a)
    room.build(a, 2)
    room.mortgage_error(a, 4)
    base = room.money[a]
    assert room.capital(a) == base + 70 + 80 + 40
    room.mortgage(a, 4)                     # 55% від 80 = 44
    assert room.capital(a) == room.money[a] + 70 + 40 + 80 - 44


# ---------- Етап 7: аукціон і обмін ----------

def test_auction_highest_bid_wins():
    mgr, room, (a, b, c) = started(players=3)
    room.roll(a, dice=(2, 4))               # 7, Супермаркет 110 → старт 55
    room.decline(a)
    assert room.phase == "auction" and room.deadline == 0 and room.auction["price"] == 55
    with pytest.raises(GameError, match="відмовився"):
        room.bid(a, 10)                      # хто відмовився — не ставить
    room.bid(b, 0)                           # 55
    with pytest.raises(GameError, match="найвища"):
        room.bid(b, 10)
    with pytest.raises(GameError, match="ставка"):
        room.bid(c, 0)                       # 0 — лише для першої ставки
    room.bid(c, 50)                          # 105
    room.bid(b, 10)                          # 115
    room.pass_bid(c)                         # лишився тільки лідер → продано
    assert room.owner[7] == b and room.money[b] == 1500 + room.bonus[b] - 115
    assert room.auction is None and room.phase == PH_END


def test_auction_two_players_and_timer():
    mgr, room, (a, b) = started(timer=True)
    room.roll(a, dice=(2, 4))
    room.decline(a)
    room.pass_bid(b)                         # єдиний учасник сказав «пас»
    assert 7 not in room.owner and room.phase == PH_END and room.deadline > 0
    room.end_turn(a)
    room.roll(b, dice=(2, 4))
    mgr.act(room.code, b, "decline")
    mgr.act(room.code, a, "bid", data={"step": 0})   # перша ставка одразу виграє: інших учасників немає
    assert room.owner[7] == a and room.money[a] == 1500 - 55
    room.end_turn(b)
    room.roll(a, dice=(1, 1))                # 7 → 9, Гіпермаркет 120
    room.decline(a)
    room.auction["deadline"] = 1
    assert mgr.tick(now=10) == [room]
    assert 9 not in room.owner


def test_auction_needs_money():
    mgr, room, (a, b) = started()
    room.roll(a, dice=(2, 4))
    room.decline(a)
    room.money[b] = 50
    with pytest.raises(GameError, match="грошей"):
        room.bid(b, 0)


def test_trade_swap_cells_and_money():
    mgr, room, (a, b) = started()
    room.owner[2] = a
    room.owner[4] = b
    mgr.act(room.code, a, "propose_trade", data={"offer": {"to": b, "give": [2], "get": [4], "give_money": 30}})
    assert room.trade and room.deadline == 0
    with pytest.raises(GameError, match="обмін"):
        room.roll(a, dice=(1, 2))
    with pytest.raises(GameError):
        room.accept_trade(a)                 # приймає лише той, кому запропонували
    room.accept_trade(b)
    assert room.owner[2] == b and room.owner[4] == a
    assert room.money[a] == 1470 and room.money[b] == 1530 and room.trade is None


def test_trade_mortgaged_fee_and_levels_blocked():
    mgr, room, (a, b) = started()
    room.owner[2] = a; room.owner[4] = a; room.owner[6] = b
    room.build(a, 2)
    with pytest.raises(GameError, match="розширення"):
        room.propose_trade(a, {"to": b, "give": [4], "get": []})
    room.sell(a, 2)
    room.mortgaged[6] = {"amount": 110, "until": 2}   # Автоперевізник 200, застава 110 → збір 11
    room.propose_trade(a, {"to": b, "give": [], "get": [6], "give_money": 50})
    money_a = room.money[a]
    room.accept_trade(b)
    assert room.owner[6] == a and 6 in room.mortgaged
    assert room.money[a] == money_a - 50 - 11


def test_trade_decline_cancel_expire_and_limit():
    mgr, room, (a, b) = started(timer=True)
    room.owner[2] = a
    offer = {"to": b, "give": [2]}
    room.propose_trade(a, offer); room.decline_trade(b)
    assert room.trade is None and room.deadline > 0
    room.propose_trade(a, offer); room.cancel_trade(a)
    room.propose_trade(a, offer)
    room.trade["deadline"] = 1
    mgr.tick(now=10)
    assert room.trade is None and room.owner[2] == a
    with pytest.raises(GameError, match="не більше"):
        room.propose_trade(a, offer)
    with pytest.raises(GameError, match="гравця"):
        room.trades_this_turn = 0; room.propose_trade(a, {"to": a, "give": [2]})
    with pytest.raises(GameError, match="хоча б"):
        room.propose_trade(a, {"to": b, "give_money": 10})
    with pytest.raises(GameError, match="сума"):
        room.propose_trade(a, {"to": b, "give": [2], "give_money": -5})


def test_skip_leaves_cell_in_bank():
    mgr, room, (a, b) = started()
    room.roll(a, dice=(2, 4))
    mgr.act(room.code, a, "skip")
    assert 7 not in room.owner and room.auction is None and room.phase == PH_END


# ---------- Етап 8: картки, борги, банкрутство ----------

def force_card(room, deck, card_id):
    room.decks[deck].remove(card_id)
    room.decks[deck].insert(0, card_id)


def test_card_gain_and_held_pass():
    mgr, room, (a, b) = started()
    force_card(room, "chance", "c_invest")
    room.roll(a, dice=(1, 1))               # 1 + 2 = 3, Можливість
    assert room.money[a] == 1600 and room.last_card["text"].startswith("Інвестиції")
    assert room.decks["chance"][-1] == "c_invest"
    force_card(room, "chance", "c_pass")
    room.position[a] = 1
    room.roll(a, dice=(1, 1))               # дубль → ще раз, знову на 3
    assert room.held[a]["c_pass"] == 1 and "c_pass" not in room.decks["chance"]
    room._send_to_check(a); room.phase = PH_ROLL
    room.use_pass(a)
    assert a not in room.in_check and room.decks["chance"][-1] == "c_pass"


def test_card_moves_and_partner():
    mgr, room, (a, b) = started()
    force_card(room, "chance", "c_logistics")
    room.owner[6] = b
    room.roll(a, dice=(1, 1))               # 3 → найближчий транспорт 6, подвійна оренда 120
    assert room.position[a] == 6 and room.money[a] == 1500 - 120 and room.money[b] == 1500 + 120
    room.phase = PH_END; room.end_turn(a)
    force_card(room, "chance", "c_partner")
    room.position[b] = 1
    room.roll(b, dice=(1, 1))
    assert room.money[a] == 1500 - 120 - 20


def test_event_back_and_demand():
    mgr, room, (a, b) = started()
    force_card(room, "event", "e_demand_up")
    room.owner[2] = a
    room.roll(a, dice=(3, 4))               # 1 + 7 = 8, Економічна подія
    assert room.rent_mod.get(a) == 1.25 and room.rent_for(2, 7) == 25
    room.phase = PH_END; room.end_turn(a); room.phase = PH_END; room.end_turn(b)
    assert a not in room.rent_mod           # діє до початку мого наступного ходу


def test_debt_then_mortgage_clears_it():
    mgr, room, (a, b) = started(timer=True)
    room.owner[2] = a
    room.money[a] = 30
    room.roll(a, dice=(2, 2))               # 1 + 4 = 5, податок 150 → −120
    room._settle()
    assert a in room.debts and room.deadline == 0 and room.money[a] == -120
    with pytest.raises(GameError, match="борг"):
        room.roll(a, dice=(1, 2))
    mgr.act(room.code, a, "mortgage", 2)   # +39
    assert a in room.debts
    room.owner[4] = a
    room.money[a] = 0
    room._settle()
    assert a not in room.debts and room.deadline > 0


def test_debt_timer_liquidates_then_bankrupt_to_player():
    mgr, room, (a, b) = started(timer=True)
    room.owner[2] = a; room.owner[4] = a
    room.owner[40] = b; room.level[40] = 3
    room.money[a] = 10
    room.position[a] = 37
    room.roll(a, dice=(1, 2))               # 37 + 3 = 40, оренда 1800
    room._settle()
    assert a in room.debts and room.debts[a]["creditor"] == b
    money_b = room.money[b]
    room.debts[a]["deadline"] = 1
    mgr.tick(now=10)
    assert a in room.out and room.status == "finished"   # двоє — гра завершена
    assert room.owner[2] == b and room.owner[4] == b
    assert room.result["winners"] == [b]


def test_resign_to_bank_three_players():
    mgr, room, (a, b, c) = started(players=3)
    room.owner[2] = a; room.level[2] = 1; room.owner[4] = a; room.level[4] = 1
    room.licenses["expansion"] -= 2
    mgr.act(room.code, a, "resign")
    assert a in room.out and 2 not in room.owner and room.licenses["expansion"] == 16
    assert room.current_id() == b and room.status == "playing"
    room.phase = PH_END; room.end_turn(b); room.phase = PH_END; room.end_turn(c)
    assert room.current_id() == b and room.round == 2   # банкрут пропускається


# ---------- Етап 9: збереження в базі ----------

def test_room_saved_and_restored(tmp_path):
    from app import Storage
    store = Storage("", str(tmp_path / "rooms.db"))
    store.init()
    mgr = RoomManager(store=store)
    room, host = mgr.create_room("Оля", STANDARD, 1500, True)
    mgr.join(room.code, "Ліза")
    room = mgr.start(room.code, host.id)
    a = room.current_id()
    room.owner[2] = a
    room.mortgage(a, 2)
    mgr.act(room.code, a, "roll")
    restored = RoomManager()
    assert restored.load(store.load_all()) == 1
    r2 = restored._get(room.code)
    assert r2.owner == room.owner and r2.mortgaged == room.mortgaged and r2.money == room.money
    assert r2.decks == room.decks and r2.position == room.position
    assert all(not p.connected for p in r2.players) and r2.deadline > 0
    _, again = restored.resume(room.code, host.token)
    assert again.id == host.id and again.connected
    m3 = RoomManager(store=store)
    lobby, h3 = m3.create_room("Іра", QUICK, 800, False)
    m3.leave(lobby.code, h3.id)
    assert {r.code for r in store.load_all()} == {room.code}
