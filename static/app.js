// BUSINESS EMPIRE — код для браузера.
// Телефон лише показує гру й надсилає прохання; рішення приймає сервер.
(function () {
  const page = document.body.dataset.page;       // home | lobby | game
  const roomCode = document.body.dataset.room;   // код кімнати на сторінці гри
  const $ = (id) => document.getElementById(id);

  const CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
  const CODE_RE = new RegExp("^[" + CODE_ALPHABET + "]{6}$");
  const CAPITALS = {
    standard: [[1500, "стандартний"], [1200, "малий"]],
    quick: [[1200, "стандартний"], [800, "малий"]],
  };

  // ---------- Збереження в браузері (ім'я та ключ повернення в кімнату) ----------
  const store = {
    get(key) { try { return JSON.parse(localStorage.getItem(key)); } catch (e) { return null; } },
    set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) {} },
    del(key) { try { localStorage.removeItem(key); } catch (e) {} },
  };
  const sessionKey = (code) => "be-session-" + code;

  function rememberName(name) { store.set("be-name", name); }
  function savedName() { return store.get("be-name") || ""; }

  // ---------- Зв'язок із сервером ----------
  const statusEl = $("connection-status");
  function setStatus(text, cls) {
    if (!statusEl) return;
    statusEl.textContent = text;
    statusEl.className = "status " + (cls || "");
  }

  const socket = io({ transports: ["websocket", "polling"] });
  socket.on("server_hello", () => setStatus("Онлайн", "online"));
  socket.on("disconnect", () => setStatus("Немає зв'язку, підключаюся знову…", "offline"));
  socket.on("connect_error", () => setStatus("Сервер прокидається, зачекай…", "offline"));

  // Запит до сервера з відповіддю. Завжди повертає {ok, error?, ...}.
  function ask(event, data) {
    return new Promise((resolve) => {
      socket.timeout(10000).emit(event, data || {}, (err, resp) => {
        if (err) resolve({ ok: false, error: "Сервер не відповідає. Спробуй ще раз." });
        else resolve(resp || { ok: false, error: "Невідома помилка" });
      });
    });
  }

  function busy(btn, on) {
    if (!btn) return;
    btn.disabled = on;
    btn.classList.toggle("loading", on);
  }

  function show(el, visible) { if (el) el.hidden = !visible; }

  // ---------- Сторінка лобі ----------
  if (page === "lobby") {
    const nameInput = $("create-name");
    nameInput.value = savedName();

    function selectedMode() {
      const checked = document.querySelector('input[name="mode"]:checked');
      return checked ? checked.value : "standard";
    }

    function renderCapitals() {
      const box = $("capital-options");
      box.textContent = "";
      CAPITALS[selectedMode()].forEach(([value, label], i) => {
        const wrap = document.createElement("label");
        const input = document.createElement("input");
        input.type = "radio";
        input.name = "capital";
        input.value = String(value);
        input.checked = i === 0;
        const span = document.createElement("span");
        span.textContent = String(value);
        const small = document.createElement("small");
        small.textContent = label;
        span.appendChild(small);
        wrap.append(input, span);
        box.appendChild(wrap);
      });
    }

    document.querySelectorAll('input[name="mode"]').forEach((r) =>
      r.addEventListener("change", renderCapitals)
    );
    renderCapitals();

    $("create-btn").addEventListener("click", async () => {
      const btn = $("create-btn");
      const errorEl = $("create-error");
      errorEl.textContent = "";
      const name = nameInput.value.trim();
      if (!name) { errorEl.textContent = "Введи ім'я"; nameInput.focus(); return; }
      const capital = document.querySelector('input[name="capital"]:checked');
      const timer = document.querySelector('input[name="timer"]:checked');
      busy(btn, true);
      const resp = await ask("create_room", {
        name,
        mode: selectedMode(),
        capital: capital ? Number(capital.value) : null,
        timer: timer ? timer.value === "on" : true,
      });
      if (!resp.ok) { busy(btn, false); errorEl.textContent = resp.error; return; }
      rememberName(name);
      store.set(sessionKey(resp.code), { token: resp.token, playerId: resp.player_id });
      window.location.href = "/game/" + resp.code;
    });

    const codeInput = $("join-code");
    codeInput.addEventListener("input", () => {
      codeInput.value = codeInput.value.toUpperCase().replace(/\s/g, "");
    });
    function goJoin() {
      const code = codeInput.value.trim().toUpperCase();
      if (!CODE_RE.test(code)) {
        $("join-error").textContent = "Код — 6 символів, наприклад K7MX2Q";
        return;
      }
      window.location.href = "/game/" + code;
    }
    $("join-go").addEventListener("click", goJoin);
    codeInput.addEventListener("keydown", (e) => { if (e.key === "Enter") goJoin(); });
  }

  // ---------- Сторінка кімнати ----------
  if (page === "game") {
    const views = ["join-view", "wait-view", "play-view", "error-view"];
    function showView(id) { views.forEach((v) => show($(v), v === id)); }

    let me = null;          // мій id гравця

    function summary(room) {
      const timer = room.timer ? "з таймером 90 с" : "без таймера";
      return room.mode_label + " режим · " + room.board_size + " клітинок · капітал " +
        room.start_capital + " · " + timer;
    }

    function playerItem(p, room) {
      const li = document.createElement("li");
      const dot = document.createElement("span");
      dot.className = "dot";
      dot.style.background = p.color;
      const name = document.createElement("span");
      name.className = "name";
      name.textContent = p.name;
      li.append(dot, name);
      const tags = [];
      if (p.id === me) tags.push(["ти", "tag me"]);
      if (p.id === room.host_id) tags.push(["створив", "tag"]);
      if (!p.connected) tags.push(["не в мережі", "tag off"]);
      tags.forEach(([text, cls]) => {
        const t = document.createElement("span");
        t.className = cls;
        t.textContent = text;
        li.appendChild(t);
      });
      return li;
    }

    function render(room) {
      if (!room.players.some((p) => p.id === me)) {
        // Мене в кімнаті вже немає
        store.del(sessionKey(roomCode));
        me = null;
        showJoin();
        return;
      }

      if (room.status === "lobby") {
        showView("wait-view");
        const list = $("players");
        list.textContent = "";
        room.players.forEach((p) => list.appendChild(playerItem(p, room)));
        $("players-count").textContent = room.players.length + " / " + room.max_players;
        $("room-summary").textContent = summary(room) +
          (room.round_limit ? " · ліміт " + room.round_limit + " кіл" : "");

        const iAmHost = room.host_id === me;
        const enough = room.players.length >= room.min_players;
        show($("start-btn"), iAmHost);
        $("start-btn").disabled = !enough;
        const host = room.players.find((p) => p.id === room.host_id);
        if (iAmHost) {
          $("wait-hint").textContent = enough
            ? "Можна починати, або зачекай ще гравців (до " + room.max_players + ")."
            : "Надішли друзям посилання або код. Потрібно щонайменше " + room.min_players + " гравці.";
        } else {
          $("wait-hint").textContent = "Чекаємо, поки " + (host ? host.name : "той, хто створив кімнату") + " почне гру.";
        }
      } else {
        showView("play-view");
        $("play-summary").textContent = summary(room) +
          (room.round_limit ? " · ліміт " + room.round_limit + " кіл" : "");
        const list = $("turn-order");
        list.textContent = "";
        room.turn_order.forEach((id) => {
          const p = room.players.find((x) => x.id === id);
          if (p) list.appendChild(playerItem(p, room));
        });
      }
    }

    async function showJoin() {
      const resp = await ask("room_info", { code: roomCode });
      if (!resp.ok) { showError(resp.error); return; }
      const room = resp.room;
      if (room.status !== "lobby") {
        showError("Гра в цій кімнаті вже почалася. Увійти можуть лише її гравці.");
        return;
      }
      $("join-summary").textContent = summary(room) + " · гравців: " +
        room.players.length + " / " + room.max_players;
      $("join-name").value = $("join-name").value || savedName();
      showView("join-view");
    }

    function showError(text) {
      $("error-text").textContent = text;
      showView("error-view");
    }

    // Вхід або повернення. Викликається при кожному (пере)підключенні.
    async function enter() {
      const session = store.get(sessionKey(roomCode));
      if (session && session.token) {
        const resp = await ask("resume", { code: roomCode, token: session.token });
        if (resp.ok) { me = resp.player_id; render(resp.room); return; }
        store.del(sessionKey(roomCode));
      }
      me = null;
      showJoin();
    }

    socket.on("connect", enter);
    socket.on("room_state", (room) => { if (me) render(room); });

    $("join-btn").addEventListener("click", async () => {
      const btn = $("join-btn");
      const errorEl = $("join-room-error");
      errorEl.textContent = "";
      const name = $("join-name").value.trim();
      if (!name) { errorEl.textContent = "Введи ім'я"; return; }
      busy(btn, true);
      const resp = await ask("join_room", { code: roomCode, name });
      busy(btn, false);
      if (!resp.ok) { errorEl.textContent = resp.error; return; }
      rememberName(name);
      store.set(sessionKey(resp.code), { token: resp.token, playerId: resp.player_id });
      me = resp.player_id;
      render(resp.room);
    });
    $("join-name").addEventListener("keydown", (e) => { if (e.key === "Enter") $("join-btn").click(); });

    const link = window.location.origin + "/game/" + roomCode;
    $("share-link").value = link;
    $("share-btn").addEventListener("click", async () => {
      const btn = $("share-btn");
      try {
        await navigator.clipboard.writeText(link);
        btn.textContent = "Скопійовано ✓";
      } catch (e) {
        $("share-link").select();
        btn.textContent = "Виділено — скопіюй вручну";
      }
      setTimeout(() => { btn.textContent = "Копіювати посилання"; }, 2000);
    });

    $("start-btn").addEventListener("click", async () => {
      const btn = $("start-btn");
      $("wait-error").textContent = "";
      busy(btn, true);
      const resp = await ask("start_game");
      busy(btn, false);
      if (!resp.ok) $("wait-error").textContent = resp.error;
    });

    $("leave-btn").addEventListener("click", async () => {
      if (!window.confirm("Вийти з кімнати?")) return;
      const resp = await ask("leave_room");
      if (!resp.ok) { $("wait-error").textContent = resp.error; return; }
      store.del(sessionKey(roomCode));
      window.location.href = "/lobby";
    });
  }

  window.BE = { socket, page, roomCode };
})();
