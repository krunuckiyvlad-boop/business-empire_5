// BUSINESS EMPIRE — код для браузера.
// Телефон лише показує гру й надсилає прохання; рішення приймає сервер.
(function () {
  const page = document.body.dataset.page;       // home | lobby | game
  const roomCode = document.body.dataset.room;   // код кімнати на сторінці гри
  const $ = (id) => document.getElementById(id);

  const CUR = " $";  // позначка ігрових грошей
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

  // Render засинає, якщо 15 хвилин немає звичайних запитів до сайту
  // (повідомлення гри через WebSocket він може не рахувати). Поки сторінка
  // відкрита, раз на 4 хвилини тихо стукаємо на /health — сервер не засне посеред гри.
  setInterval(() => {
    fetch("/health", { cache: "no-store" }).catch(() => {});
  }, 4 * 60 * 1000);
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

  // ---------- Звуки (створюються в браузері, без файлів) ----------
  const Sound = {
    on: store.get("be-sound") !== false,
    ctx: null,
    ready() {
      if (!this.ctx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return null;
        try { this.ctx = new AC(); } catch (e) { return null; }
      }
      if (this.ctx.state === "suspended") this.ctx.resume().catch(() => {});
      return this.ctx;
    },
    tone(freq, start, dur, type, vol) {
      const c = this.ctx;
      const o = c.createOscillator();
      const g = c.createGain();
      o.type = type || "sine";
      o.frequency.setValueAtTime(freq, c.currentTime + start);
      g.gain.setValueAtTime(0.0001, c.currentTime + start);
      g.gain.exponentialRampToValueAtTime(vol || 0.15, c.currentTime + start + 0.01);
      g.gain.exponentialRampToValueAtTime(0.0001, c.currentTime + start + dur);
      o.connect(g).connect(c.destination);
      o.start(c.currentTime + start);
      o.stop(c.currentTime + start + dur + 0.05);
    },
    click(start, vol) {
      const c = this.ctx;
      const len = Math.floor(c.sampleRate * 0.03);
      const buf = c.createBuffer(1, len, c.sampleRate);
      const data = buf.getChannelData(0);
      for (let i = 0; i < len; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / len);
      const src = c.createBufferSource();
      src.buffer = buf;
      const f = c.createBiquadFilter();
      f.type = "bandpass";
      f.frequency.value = 1800 + Math.random() * 1200;
      const g = c.createGain();
      g.gain.value = vol || 0.5;
      src.connect(f).connect(g).connect(c.destination);
      src.start(c.currentTime + start);
    },
    play(name) {
      if (!this.on || !this.ready()) return;
      try {
        if (name === "dice") [0, 0.08, 0.17, 0.27, 0.4, 0.52].forEach((t, i) => this.click(t, 0.6 - i * 0.07));
        else if (name === "coin") { this.tone(988, 0, 0.09, "square", 0.06); this.tone(1319, 0.08, 0.3, "square", 0.06); }
        else if (name === "pay") { this.tone(392, 0, 0.12, "triangle", 0.12); this.tone(294, 0.1, 0.22, "triangle", 0.12); }
        else if (name === "turn") [523, 659, 784].forEach((f, i) => this.tone(f, i * 0.11, 0.35, "sine", 0.14));
        else if (name === "card") { this.click(0, 0.35); this.tone(660, 0.05, 0.12, "sine", 0.08); this.tone(880, 0.13, 0.18, "sine", 0.08); }
      } catch (e) { /* звук не обов'язковий */ }
    },
  };
  // ---------- Теми оформлення ----------
  const THEMES = [
    ["classic", "🟩 Класична", "#0f5a36"],
    ["city", "🌃 Нічне місто", "#111a45"],
    ["mafia", "🕶️ Мафія", "#1a1515"],
  ];
  const OLD_THEMES = { table: "classic", casino: "classic", sea: "classic", night: "city" };
  function currentTheme() { const t = store.get("be-theme") || "classic"; return OLD_THEMES[t] || t; }
  function applyTheme(name) {
    const theme = THEMES.find((t) => t[0] === name) || THEMES[0];
    if (theme[0] === "classic") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme[0];
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme[2]);
    document.querySelectorAll(".swatch").forEach((b) => b.classList.toggle("on", b.dataset.theme === theme[0]));
    return theme;
  }
  function setTheme(name) {
    store.set("be-theme", name);
    return applyTheme(name);
  }
  applyTheme(currentTheme());
  document.querySelectorAll(".swatch").forEach((b) =>
    b.addEventListener("click", () => setTheme(b.dataset.theme))
  );

  // Браузер дозволяє звук лише після першого дотику
  document.addEventListener("pointerdown", () => Sound.ready(), { once: true });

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
        span.className = "cap-bill";
        span.textContent = "💵 " + value + " $";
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
    function showView(id) {
      views.forEach((v) => show($(v), v === id));
      if (id !== "wait-view") show($("start-bar"), false);
    }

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

    let lastStatus = null;
    function render(room) {
      // «Зіграти ще раз»: нова партія — сторінка оновлюється з чистого аркуша
      if (lastStatus === "finished" && room.status === "playing") { window.location.reload(); return; }
      lastStatus = room.status;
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
        show($("start-bar"), iAmHost);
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
        renderPlay(room);
      }
    }

    // ---------- Поле ----------
    const SPECIAL = {
      start: "▶", chance: "?", event: "!", tax: "%", fine: "§",
      check: "⚖", forum: "◎", go_to_check: "→⚖", transport: "Т", utility: "К",
    };
    const LEVEL_LABELS = { expansion_1: "Розширення 1", expansion_2: "Розширення 2", corporation: "Corporation" };
    const LEVEL_SHORT = { expansion_1: "Р1", expansion_2: "Р2", corporation: "★" };
    const CORNER_LABELS = { start: "СТАРТ", check: "ПЕРЕВІРКА", forum: "ФОРУМ", go_to_check: "НА ПЕРЕВІРКУ" };
    let board = null;          // дані поля з сервера
    let latestRoom = null;     // останній стан кімнати для поля

    async function loadBoard(mode) {
      if (board && board.mode === mode) return board;
      const resp = await fetch("/api/board/" + encodeURIComponent(mode));
      if (!resp.ok) throw new Error("board");
      board = await resp.json();
      buildBoard();
      return board;
    }

    // Клітинка i (0…N-1) → рядок і стовпчик сітки. Старт — правий нижній кут,
    // рух проти годинникової стрілки, як у настільній грі.
    function gridPos(i, side) {
      const s = side - 1;
      if (i <= s) return [side, side - i];
      if (i <= 2 * s) return [side - (i - s), 1];
      if (i <= 3 * s) return [1, 1 + (i - 2 * s)];
      return [1 + (i - 3 * s), side];
    }

    function buildBoard() {
      const el = $("board");
      el.querySelectorAll(".cell").forEach((c) => c.remove());
      const side = board.size / 4 + 1;
      el.style.setProperty("--side", side);
      el.style.setProperty("--inner", side - 2);
      const center = $("board-center");
      center.style.gridRow = "2 / " + side;
      center.style.gridColumn = "2 / " + side;

      board.cells.forEach((cell, i) => {
        const [row, col] = gridPos(i, side);
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "cell cell-" + cell.type;
        btn.style.gridRow = String(row);
        btn.style.gridColumn = String(col);
        btn.dataset.pos = String(cell.pos);
        btn.setAttribute("aria-label", cell.pos + ". " + cell.name);

        const stripe = document.createElement("span");
        stripe.className = "stripe";
        if (cell.group) {
          const g = board.groups[cell.group];
          stripe.style.background = g.color;
          stripe.textContent = g.symbol;
          btn.style.setProperty("--g", g.color);
          btn.classList.add("has-group");
          btn.dataset.group = cell.group;
        }
        const icon = document.createElement("span");
        icon.className = "icon";
        icon.textContent = cell.icon || SPECIAL[cell.type] || "";
        const num = document.createElement("span");
        num.className = "num";
        num.textContent = String(cell.pos);
        const tokens = document.createElement("span");
        tokens.className = "tokens";
        btn.append(stripe, icon);
        if (CORNER_LABELS[cell.type]) {
          btn.classList.add("corner");
          const label = document.createElement("span");
          label.className = "corner-label";
          label.textContent = CORNER_LABELS[cell.type];
          btn.appendChild(label);
        } else {
          // Назва й ціна — видно на ноутбуці
          const cname = document.createElement("span");
          cname.className = "cname";
          cname.textContent = cell.name;
          btn.appendChild(cname);
          if (cell.price || cell.amount) {
            const cprice = document.createElement("span");
            cprice.className = "cprice";
            cprice.textContent = (cell.price || cell.amount) + CUR;
            btn.appendChild(cprice);
          }
        }
        btn.append(num, tokens);
        btn.addEventListener("click", () => openCell(cell.pos));
        el.appendChild(btn);
      });
    }

    function placeTokens(room, positions, moving) {
      positions = positions || (room.game ? room.game.position : {});
      moving = moving || [];
      document.querySelectorAll("#board .tokens").forEach((t) => { t.textContent = ""; });
      // Власники клітинок: кутик кольору власника
      const owners = (room.game && room.game.owner) || {};
      const levels = (room.game && room.game.level) || {};
      const mortgaged = (room.game && room.game.mortgaged) || {};
      document.querySelectorAll("#board .cell").forEach((c) => {
        const ownerId = owners[c.dataset.pos];
        const p = ownerId && room.players.find((x) => x.id === ownerId);
        c.classList.toggle("owned", !!p);
        if (p) c.style.setProperty("--owner", p.color); else c.style.removeProperty("--owner");
        // Рівень розширення: Р1, Р2, ★ (Corporation)
        let badge = c.querySelector(".lvl");
        const lv = levels[c.dataset.pos] || 0;
        if (lv) {
          if (!badge) {
            badge = document.createElement("span");
            badge.className = "lvl";
            c.appendChild(badge);
          }
          const key = board.levels[lv - 1];
          badge.textContent = LEVEL_SHORT[key];
          badge.classList.toggle("corp", key === "corporation");
        } else if (badge) {
          badge.remove();
        }
        // Об'ємні будиночки (видно в 3D на ноутбуці)
        let bld = c.querySelector(".bld");
        const bkey = lv ? board.levels[lv - 1] : "";
        if (bld && bld.dataset.k !== bkey) { bld.remove(); bld = null; }
        if (lv && !bld) {
          bld = document.createElement("span");
          bld.className = "bld";
          bld.dataset.k = bkey;
          const items = bkey === "corporation" ? ["🏢"] : Array(lv).fill("🏠");
          items.forEach((e) => {
            const h = document.createElement("i");
            h.className = "house" + (bkey === "corporation" ? " tower" : "");
            h.textContent = e;
            bld.appendChild(h);
          });
          c.appendChild(bld);
        }
        c.classList.toggle("mortgaged", c.dataset.pos in mortgaged);
      });
      const current = room.game && room.game.current;
      const out = (room.game && room.game.out) || [];
      room.turn_order.filter((id) => !out.includes(id)).forEach((id) => {
        const p = room.players.find((x) => x.id === id);
        const pos = positions[id] || 1;
        const cellEl = document.querySelector('#board .cell[data-pos="' + pos + '"] .tokens');
        if (!p || !cellEl) return;
        const dot = document.createElement("span");
        dot.className = "token" + (id === current ? " current" : "") + (moving.includes(id) ? " moving" : "");
        dot.style.background = p.color;
        dot.style.setProperty("--pc", p.color);
        dot.title = p.name;
        cellEl.appendChild(dot);
      });
    }

    async function renderPlay(room) {
      latestRoom = room;
      showView("play-view");
      try {
        await loadBoard(room.mode);
      } catch (e) {
        $("turn-info").textContent = "Не вдалося завантажити поле. Онови сторінку.";
        return;
      }
      room = latestRoom;  // за час завантаження міг прийти новіший стан
      animateMoves(room);

      const game = room.game || { money: {}, bonus: {}, current: null, round: 1, position: {} };
      const current = room.players.find((p) => p.id === game.current);
      const myTurn = !!current && current.id === me && room.status === "playing";
      const pill = $("turn-info");
      pill.textContent = "";
      if (room.status === "finished") {
        pill.textContent = "🏁 Гру завершено";
      } else if (current) {
        const dot = document.createElement("span");
        dot.className = "dot";
        dot.style.background = current.color;
        pill.append(dot, document.createTextNode(myTurn ? "Твій хід!" : "Ходить " + current.name));
      }
      roundText = "Коло " + game.round + (room.round_limit ? " з " + room.round_limit : "");
      $("round-info").textContent = roundText;

      // Підсвітка клітинки, де стоїть той, хто ходить
      document.querySelectorAll("#board .cell.active-cell").forEach((c) => c.classList.remove("active-cell"));
      if (current && game.position[current.id]) {
        const activeCell = document.querySelector('#board .cell[data-pos="' + game.position[current.id] + '"]');
        if (activeCell) activeCell.classList.add("active-cell");
      }

      renderDice(game);
      announce(room, game, myTurn);
      renderActions(room, game, current, myTurn);
      syncTrade(game);
      startCountdown(game);

      const list = $("turn-order");
      list.textContent = "";
      room.turn_order.forEach((id) => {
        const p = room.players.find((x) => x.id === id);
        if (!p) return;
        const li = playerItem(p, room);
        if ((game.out || []).includes(id)) {
          li.classList.add("is-out");
          const t = document.createElement("span");
          t.className = "tag bad";
          t.textContent = "💀 банкрут";
          li.appendChild(t);
          list.appendChild(li);
          return;
        }
        if ((game.debts || {})[id]) {
          const t = document.createElement("span");
          t.className = "tag bad";
          t.textContent = "💸 борг";
          li.appendChild(t);
        }
        if (game.in_check && game.in_check[id] !== undefined) {
          const t = document.createElement("span");
          t.className = "tag";
          t.textContent = "🔍 на перевірці";
          li.appendChild(t);
        }
        const owned = Object.values(game.owner || {}).filter((o) => o === id).length;
        if (owned) {
          const t = document.createElement("span");
          t.className = "tag";
          t.textContent = "🏢 " + owned;
          li.appendChild(t);
        }
        const money = document.createElement("span");
        const value = game.money[id] ?? room.start_capital;
        money.className = "money bill" + (value < 0 ? " negative" : "");
        money.textContent = value + CUR;
        li.appendChild(money);
        moneyDelta(li, id, value);
        const cards = activeCards(game, id);
        if (cards.length) li.appendChild(miniCards(cards));
        if (id === game.current && room.status !== "finished") li.classList.add("is-turn");
        list.appendChild(li);
      });

      // Журнал подій: найновіші зверху
      const logEl = $("game-log");
      logEl.textContent = "";
      (game.log || []).slice().reverse().slice(0, 8).forEach((line, i) => {
        const li = document.createElement("li");
        li.textContent = line;
        if (i === 0) li.className = "latest";
        logEl.appendChild(li);
      });

      renderResult(room, game);
      renderMyProps(room, game, myTurn);
      show($("resign-btn"), room.status === "playing" && !(game.out || []).includes(me));
      renderWallet(room, game);
      renderDecks(room, game);
      showCard(room, game);
      const lic = $("licenses-info");
      show(lic, !!game.licenses && room.status === "playing");
      if (game.licenses) {
        lic.textContent = "📜 Ліцензії: " + game.licenses.expansion + " розширень · " +
          game.licenses.corporation + " Corporation";
      }
      $("play-summary").textContent = summary(room);
      if (!$("cell-sheet").hidden) openCell(Number($("cell-sheet").dataset.pos));
    }

    // ---------- Рух фішок клітинка за клітинкою ----------
    const shownPos = {};        // де фішки показані на екрані зараз
    let shownInCheck = {};
    let animTimer = null;
    const STEP_MS = 350;
    const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    // Слід ходу: клітинки, якими пройшла фішка, на мить підсвічуються її кольором
    function leaveTrail(room, id, pos) {
      if (!pos) return;
      const c = document.querySelector('#board .cell[data-pos="' + pos + '"]');
      const p = room.players.find((x) => x.id === id);
      if (!c || !p) return;
      c.style.setProperty("--trail", p.color);
      c.classList.remove("trail");
      void c.offsetWidth;
      c.classList.add("trail");
      clearTimeout(c._trailT);
      c._trailT = setTimeout(() => c.classList.remove("trail"), 1600);
    }

    function animateMoves(room) {
      const game = room.game;
      if (!game) { placeTokens(room); return; }
      if (animTimer) { clearInterval(animTimer); animTimer = null; }
      const size = board.size;
      const paths = {};
      let maxSteps = 0;
      Object.keys(game.position).forEach((id) => {
        const from = shownPos[id];
        const to = game.position[id];
        const steps = from ? (to - from + size) % size : 0;
        // Відправлений на перевірку — переноситься одразу, без ходьби
        const sentToCheck = game.in_check && game.in_check[id] !== undefined && shownInCheck[id] === undefined;
        if (!from || !steps || steps > 12 || sentToCheck || reduceMotion) {
          shownPos[id] = to;
          return;
        }
        paths[id] = { from, steps };
        maxSteps = Math.max(maxSteps, steps);
      });
      shownInCheck = Object.assign({}, game.in_check || {});
      if (!maxSteps) { placeTokens(room, shownPos); return; }

      let k = 0;
      const movingIds = Object.keys(paths);
      placeTokens(room, shownPos, movingIds);
      animTimer = setInterval(() => {
        k += 1;
        movingIds.forEach((id) => {
          const p = paths[id];
          if (k <= p.steps) {
            shownPos[id] = (p.from - 1 + k) % size + 1;
            leaveTrail(room, id, k === 1 ? p.from : null);
            leaveTrail(room, id, shownPos[id]);
          }
        });
        const done = k >= maxSteps;
        placeTokens(latestRoom, shownPos, done ? [] : movingIds);
        if (done) { clearInterval(animTimer); animTimer = null; }
      }, STEP_MS);
    }

    // ---------- Спливаючі повідомлення ----------
    let seenLog = null;       // скільки рядків журналу вже показано
    let lastLogLine = "";
    let wasMyTurn = false;

    function toast(text, kind) {
      const box = $("toasts");
      const el = document.createElement("div");
      el.className = "toast " + (kind || "");
      el.textContent = text;
      box.appendChild(el);
      while (box.children.length > 3) box.firstChild.remove();
      setTimeout(() => el.classList.add("hide"), kind === "big" ? 2200 : 2800);
      setTimeout(() => el.remove(), kind === "big" ? 2600 : 3200);
    }

    function announce(room, game, myTurn) {
      const log = game.log || [];
      const last = log[log.length - 1] || "";
      if (seenLog === null) {
        // Перший показ сторінки: старі події не показуємо
        seenLog = log.length;
        lastLogLine = last;
      } else if (last !== lastLogLine) {
        // Нові рядки = ті, що після останнього показаного
        const idx = log.lastIndexOf(lastLogLine);
        const fresh = idx >= 0 ? log.slice(idx + 1) : log.slice(-2);
        fresh.slice(-3).forEach((line) => {
          const myName = (room.players.find((p) => p.id === me) || {}).name;
          toast(line, myName && line.startsWith(myName) ? "mine" : "");
        });
        lastLogLine = last;
      }
      if (myTurn && !wasMyTurn && room.status === "playing") {
        toast("🎲 Твій хід!", "big");
        Sound.play("turn");
        if (navigator.vibrate) { try { navigator.vibrate(150); } catch (e) {} }
      }
      wasMyTurn = myTurn;
    }

    // ---------- Гроші й активні картки ----------
    const shownMoney = {};      // яку суму вже показували, щоб побачити зміну

    function deltaEl(diff) {
      const d = document.createElement("span");
      d.className = "delta " + (diff > 0 ? "plus" : "minus");
      d.textContent = (diff > 0 ? "+" : "−") + Math.abs(diff) + CUR;
      return d;
    }

    function moneyDelta(el, id, value) {
      const prev = shownMoney[id];
      shownMoney[id] = value;
      if (prev === undefined || prev === value) return;
      el.appendChild(deltaEl(value - prev));
    }

    // Картки, які зараз діють або лежать у гравця
    function activeCards(game, id) {
      const held = (game.held || {})[id] || {};
      const mod = (game.rent_mod || {})[id];
      const out = [];
      for (let i = 0; i < (held.c_pass || 0); i++) out.push(["🎫", "Пропуск перевірки", "chance"]);
      for (let i = 0; i < (held.c_discount || 0); i++) out.push(["🏷", "Знижка 50%", "chance"]);
      if (mod > 1) out.push(["📈", "Оренда +25%", "event"]);
      if (mod < 1) out.push(["📉", "Оренда −25%", "event bad"]);
      return out;
    }

    function miniCards(cards) {
      const box = document.createElement("span");
      box.className = "mini-cards";
      cards.forEach(([icon, text, cls]) => {
        const c = document.createElement("span");
        c.className = "mini-card " + cls;
        c.title = text;
        const i = document.createElement("span");
        i.className = "mc-icon";
        i.textContent = icon;
        const t = document.createElement("span");
        t.textContent = text;
        c.append(i, t);
        box.appendChild(c);
      });
      return box;
    }

    let walletShown;
    function renderWallet(room, game) {
      const wallet = $("my-wallet");
      const mine = room.turn_order.includes(me) && !(game.out || []).includes(me) && game.money[me] !== undefined;
      show(wallet, mine);
      const cardsBox = $("my-cards");
      cardsBox.textContent = "";
      if (!mine) { show(cardsBox, false); return; }
      const value = game.money[me];
      wallet.className = "wallet" + (value < 0 ? " negative" : "");
      wallet.textContent = "";
      const coin = document.createElement("span");
      coin.className = "coin";
      coin.textContent = "$";
      wallet.append(coin, document.createTextNode(value + CUR));
      if (walletShown !== undefined && walletShown !== value) {
        wallet.appendChild(deltaEl(value - walletShown));
        Sound.play(value > walletShown ? "coin" : "pay");
      }
      walletShown = value;
      const cards = activeCards(game, me);
      show(cardsBox, cards.length > 0);
      if (cards.length) cardsBox.append(...miniCards(cards).children);
    }

    // ---------- Колоди на полі ----------
    const lastByDeck = {};      // остання відкрита картка кожної колоди
    let deckSeen = 0;

    function renderDecks(room, game) {
      const c = game.last_card;
      let fresh = null;
      if (c && c.n !== deckSeen) {
        lastByDeck[c.deck] = c;
        if (deckSeen) fresh = c.deck;      // після перезавантаження без анімації
        deckSeen = c.n;
      }
      [["chance", "🍀", "Можливість"], ["event", "📰", "Економічна подія"]].forEach(([deck, icon, title]) => {
        const el = $("deck-" + deck);
        const last = lastByDeck[deck];
        el.textContent = "";
        const i = document.createElement("span");
        i.className = "d-icon";
        i.textContent = icon;
        const t = document.createElement("span");
        t.className = "d-title";
        t.textContent = title;
        el.append(i, t);
        el.classList.toggle("open", !!last);
        if (last) {
          const txt = document.createElement("span");
          txt.className = "d-text";
          txt.textContent = last.text;
          el.appendChild(txt);
        }
        if (fresh === deck) {
          el.classList.remove("flip");
          void el.offsetWidth;            // перезапуск анімації
          el.classList.add("flip");
        }
      });
    }

    function openDeck(deck) {
      const last = lastByDeck[deck];
      const room = latestRoom;
      $("card-pop-title").textContent = deck === "chance" ? "🍀 Можливість" : "📰 Економічна подія";
      $("card-pop-text").textContent = last ? last.text : "Карток ще не тягнули. Стань на клітинку " +
        (deck === "chance" ? "🍀" : "📰") + ", щоб узяти картку.";
      const who = last && room && room.players.find((p) => p.id === last.pid);
      $("card-pop-who").textContent = who ? "Остання картка: " + (who.id === me ? "твоя" : who.name) : "";
      document.querySelector("#card-pop .game-card").classList.toggle("event", deck === "event");
      show($("card-pop"), true);
    }

    // ---------- Картка, яку витягнули ----------
    let seenCard = null;
    let cardTimer = null;
    function showCard(room, game) {
      const c = game.last_card;
      const n = c ? c.n : 0;
      if (seenCard === null) { seenCard = n; return; }   // старі картки після перезавантаження не показуємо
      if (!c || n === seenCard) return;
      seenCard = n;
      const who = room.players.find((p) => p.id === c.pid);
      $("card-pop-title").textContent = c.title;
      $("card-pop-text").textContent = c.text;
      $("card-pop-who").textContent = who ? (who.id === me ? "Твоя картка" : "Картка для " + who.name) : "";
      document.querySelector("#card-pop .game-card").classList.toggle("event", c.deck === "event");
      show($("card-pop"), true);
      Sound.play("card");
      if (cardTimer) clearTimeout(cardTimer);
      cardTimer = setTimeout(() => show($("card-pop"), false), 4500);
    }

    // ---------- Кубики ----------
    const PIPS = {
      1: ["2/2"], 2: ["1/1", "3/3"], 3: ["1/1", "2/2", "3/3"],
      4: ["1/1", "1/3", "3/1", "3/3"], 5: ["1/1", "1/3", "2/2", "3/1", "3/3"],
      6: ["1/1", "2/1", "3/1", "1/3", "2/3", "3/3"],
    };
    let lastDiceKey = "";
    function renderDice(game) {
      const box = $("dice");
      const d = game.dice || [];
      if (!d.length) { box.hidden = true; return; }
      box.hidden = false;
      const key = d.join("-") + "|" + (game.log || []).slice(-1)[0];
      if (key === lastDiceKey) return;
      const animate = lastDiceKey !== "";
      lastDiceKey = key;
      if (animate) Sound.play("dice");
      box.textContent = "";
      d.forEach((v) => {
        const die = document.createElement("div");
        die.className = "die" + (animate ? " rolling" : "");
        (PIPS[v] || []).forEach((area) => {
          const pip = document.createElement("span");
          pip.className = "pip";
          pip.style.gridArea = area;
          die.appendChild(pip);
        });
        box.appendChild(die);
      });
    }

    // 3D-кубик: шість граней, випале число — зверху
    function pipFace(v, cls) {
      const f = document.createElement("span");
      f.className = "face " + cls;
      (PIPS[v] || []).forEach((area) => {
        const pip = document.createElement("span");
        pip.className = "pip";
        pip.style.gridArea = area;
        f.appendChild(pip);
      });
      return f;
    }
    function makeCube(v, animate, i) {
      const wrap = document.createElement("div");
      wrap.className = "die3" + (animate ? " rolling" : "");
      wrap.style.setProperty("--dz", (i ? 14 : -18) + "deg");
      wrap.style.animationDelay = i ? "0.08s" : "0s";
      const cube = document.createElement("div");
      cube.className = "cube";
      const rest = [1, 2, 3, 4, 5, 6].filter((x) => x !== v && x !== 7 - v);
      cube.append(
        pipFace(v, "f-top"), pipFace(7 - v, "f-bottom"),
        pipFace(rest[0], "f-n"), pipFace(7 - rest[0], "f-s"),
        pipFace(rest[1], "f-e"), pipFace(7 - rest[1], "f-w"));
      wrap.appendChild(cube);
      return wrap;
    }

    // ---------- Кнопки дій ----------
    function addAction(text, cls, action, disabled) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "button " + (cls || "");
      btn.textContent = text;
      btn.disabled = !!disabled || !action;
      if (typeof action === "function") btn.addEventListener("click", action);
      else if (action) btn.addEventListener("click", () => doAction(action));
      $("actions").appendChild(btn);
      return btn;
    }

    // Аукціон: бачать і роблять ставки всі гравці
    function renderAuction(room, game) {
      const a = game.auction;
      const cell = board.cells[a.pos - 1];
      const note = $("action-note");
      note.textContent = "";
      const box = document.createElement("span");
      box.className = "auction-box";
      box.style.display = "block";
      const title = document.createElement("b");
      title.textContent = "🔨 Аукціон: " + (cell.icon ? cell.icon + " " : "") + cell.name +
        " (ціна " + cell.price + CUR + ")";
      const bid = document.createElement("span");
      bid.className = "bid";
      const leader = a.leader && room.players.find((p) => p.id === a.leader);
      bid.textContent = leader
        ? a.price + CUR + " — " + (leader.id === me ? "твоя ставка" : leader.name)
        : "Старт: " + a.start + CUR + " · ставок ще немає";
      const left = document.createElement("span");
      left.className = "js-left";
      box.append(title, bid, document.createTextNode("⏱ "), left);
      note.appendChild(box);

      if (a.decliner === me) {
        addAction("Ти відмовився купувати — ставки роблять інші", "waiting", null, true);
        return;
      }
      if (a.passed.includes(me)) {
        addAction("Ти сказав «пас» — чекаємо інших", "waiting", null, true);
        return;
      }
      if (a.leader === me) {
        addAction("✓ Твоя ставка найвища", "waiting", null, true);
        return;
      }
      // Перша ставка — від стартової ціни, далі — підняти на 10 / 50 / 100
      const steps = a.leader ? game.bid_steps : [0, 50, 100];
      steps.forEach((step) => {
        const total = a.price + step;
        const label = step ? "+" + step + "\n= " + total + CUR : "Ставка\n" + total + CUR;
        addAction(label, "gold bid-btn", () => send("bid", { step }), game.money[me] < total);
      });
      addAction("Пас", "secondary bid-btn", "pass_bid");
    }

    function renderActions(room, game, current, myTurn) {
      $("actions").textContent = "";
      $("action-error").textContent = "";
      const note = $("action-note");
      if (room.status === "finished") {
        note.textContent = "Гру завершено. Результати — у таблиці.";
        return;
      }
      if ((game.out || []).includes(me)) {
        note.textContent = "💀 Ти вибув з гри. Можеш дивитися, як грають інші.";
        return;
      }
      if (game.auction) { renderAuction(room, game); return; }
      const debts = game.debts || {};
      if (Object.keys(debts).length) {
        if (debts[me]) {
          note.textContent = "";
          const box = document.createElement("span");
          box.className = "debt-box";
          box.textContent = "💸 Борг " + (-game.money[me]) + CUR + ". Заклади фірми або продай розширення в «Мої бізнеси».";
          if (debts[me].seconds_left != null) {
            const left = document.createElement("span");
            left.className = "js-left";
            box.append(document.createTextNode(" ⏱ "), left);
          }
          note.appendChild(box);
          addAction("🏢 Мої бізнеси", "gold", () => $("my-props-card").scrollIntoView({ behavior: "smooth" }));
          addAction("💀 Банкрутство", "secondary", () => {
            if (window.confirm("Оголосити банкрутство? Ти вибуваєш з гри.")) doAction("resign");
          });
        } else {
          const names = Object.keys(debts).map((id) => (room.players.find((p) => p.id === id) || {}).name).join(", ");
          note.textContent = "⏳ " + names + " розраховується з боргом. Зачекай.";
          addAction("⏳ Чекаємо", "waiting", null, true);
        }
        return;
      }
      if (game.trade) {
        const t = game.trade;
        const from = room.players.find((p) => p.id === t.from);
        const to = room.players.find((p) => p.id === t.to);
        if (t.to === me) {
          note.textContent = "🤝 " + from.name + " пропонує тобі обмін.";
          addAction("Переглянути обмін", "gold", openTrade);
        } else if (t.from === me) {
          note.textContent = "⏳ Чекаємо, що відповість " + to.name + ".";
          addAction("Відкрити обмін", "secondary", openTrade);
        } else {
          note.textContent = "🤝 " + from.name + " пропонує обмін гравцю " + to.name + ".";
          addAction("⏳ Чекаємо відповідь", "waiting", null, true);
        }
        return;
      }
      if (!myTurn) {
        note.textContent = current ? "Зараз ходить " + current.name + ". Чекай свою чергу." : "";
        addAction("⏳ Хід: " + (current ? current.name : "…"), "waiting", null, true);
        return;
      }
      const money = game.money[me];
      if (game.phase === "roll") {
        if (game.in_check && game.in_check[me] !== undefined) {
          const used = game.in_check[me];
          note.textContent = "Ти на податковій перевірці: викинь дубль або заплати " + game.check_fee + CUR + ".";
          addAction("🎲 Дубль? (" + (used + 1) + " з " + game.check_attempts + ")", "gold", "roll");
          addAction("Заплатити " + game.check_fee + CUR, "secondary", "pay_check");
          if (((game.held || {})[me] || {}).c_pass) addAction("🎫 Пропуск", "secondary", "use_pass");
        } else {
          note.textContent = game.extra_roll ? "Дубль! Кидай ще раз." : "Твій хід! Кидай кубики.";
          addAction(game.extra_roll ? "🎲 Кинути ще раз" : "🎲 Кинути кубики", "gold", "roll");
        }
      } else if (game.phase === "buy" && game.pending) {
        const cell = board.cells[game.pending - 1];
        const can = money >= cell.price;
        note.textContent = (cell.icon ? cell.icon + " " : "") + cell.name + " вільна." +
          (can ? " Купуєш?" : " Не вистачає грошей.");
        addAction("Купити за " + cell.price + CUR, "gold", "buy", !can);
        addAction("🔨 На аукціон", "secondary", "decline");
        addAction("Не купую", "secondary", "skip");
      } else if (game.phase === "end") {
        note.textContent = "Хід зроблено. Можна передати хід.";
        addAction("Завершити хід ➜", "", "end_turn");
      }
      if (game.phase !== "buy" && myBuildable(game).length) {
        note.textContent += " 🏗 Можна розширити бізнес — дивись «Мої бізнеси».";
      }
      if ((game.phase === "roll" || game.phase === "end") && game.trades_left > 0 && room.turn_order.length > 1) {
        addAction("🤝 Обмін", "secondary", () => { draft = null; openTrade(); });
      }
    }

    // ---------- Розширення і застава: ті самі правила, що й на сервері ----------
    const lvlOf = (game, pos) => (game.level || {})[String(pos)] || 0;
    const isMortgaged = (game, pos) => String(pos) in (game.mortgaged || {});
    const mortgageOf = (game, pos) => (game.mortgaged || {})[String(pos)];
    // Застава: 55% від ціни + вкладеного в розширення
    const mortgageAmount = (game, cell) =>
      Math.ceil((cell.price + (cell.step || 0) * lvlOf(game, cell.pos)) * board.mortgage_rate - 1e-9);
    const hasDiscount = (game) => !!((game.held || {})[me] || {}).c_discount;
    const stepCost = (game, cell) => (hasDiscount(game) ? Math.floor(cell.step / 2) : cell.step);
    const inDebt = (game) => !!(game.debts || {})[me];
    const groupOf = (group) => board.cells.filter((c) => c.group === group).map((c) => c.pos);
    const ownsGroup = (game, pid, group) =>
      groupOf(group).every((p) => (game.owner || {})[String(p)] === pid);

    function buildWhy(game, cell) {
      if (cell.type !== "business") return "Транспорт і комунальні компанії не розширюються";
      if (!ownsGroup(game, me, cell.group)) return "Спершу збери всю групу";
      const group = groupOf(cell.group);
      if (group.some((p) => isMortgaged(game, p))) return "У групі є клітинка в заставі — спершу викупи її";
      const lvl = lvlOf(game, cell.pos);
      const max = board.levels.length;
      if (lvl >= max) return "Тут уже Corporation";
      if (lvl > Math.min(...group.map((p) => lvlOf(game, p)))) return "Розширюй групу рівномірно: спершу інші клітинки";
      if (game.money[me] < stepCost(game, cell)) return "Не вистачає грошей: потрібно " + stepCost(game, cell) + CUR;
      if (game.licenses) {
        const corp = lvl + 1 === max;
        if (game.licenses[corp ? "corporation" : "expansion"] < 1) {
          return corp ? "Ліцензії Corporation закінчилися" : "Ліцензії на розширення закінчилися";
        }
      }
      return "";
    }

    function sellWhy(game, cell) {
      if (isMortgaged(game, cell.pos)) return "Фірма в заставі — спершу викупи її";
      const lvl = lvlOf(game, cell.pos);
      const group = groupOf(cell.group);
      if (lvl < Math.max(...group.map((p) => lvlOf(game, p)))) return "Продавай рівномірно: спершу з інших клітинок групи";
      const max = board.levels.length;
      if (game.licenses && lvl === max && game.licenses.expansion < max - 1) {
        return "Щоб продати Corporation, у банку мають бути " + (max - 1) + " ліцензії на розширення";
      }
      return "";
    }

    function mortgageWhy(game, cell) {
      return "";
    }

    function myCells(game) {
      return Object.keys(game.owner || {})
        .filter((pos) => game.owner[pos] === me)
        .map(Number)
        .sort((x, y) => x - y)
        .map((pos) => board.cells[pos - 1]);
    }

    function myBuildable(game) {
      return myCells(game).filter((c) => c.type === "business" && !buildWhy(game, c));
    }

    function levelText(game, cell, pid) {
      pid = pid || me;
      if (isMortgaged(game, cell.pos)) return "🔒 застава до кола " + mortgageOf(game, cell.pos).until;
      const lvl = lvlOf(game, cell.pos);
      if (lvl) return LEVEL_LABELS[board.levels[lvl - 1]];
      if (cell.type === "business") return ownsGroup(game, pid, cell.group) ? "уся група ✓" : "без розширень";
      return "";
    }

    function renderMyProps(room, game, myTurn) {
      const cells = room.status === "playing" ? myCells(game) : [];
      show($("my-props-card"), cells.length > 0);
      const list = $("my-props");
      list.textContent = "";
      cells.forEach((cell) => {
        const li = document.createElement("li");
        if (cell.group) li.style.setProperty("--g", board.groups[cell.group].color);
        const name = document.createElement("span");
        name.className = "p-name";
        name.textContent = (cell.icon ? cell.icon + " " : "") + cell.name;
        const lvl = document.createElement("span");
        lvl.className = "p-level";
        lvl.textContent = levelText(game, cell);
        li.append(name, lvl);
        if (myTurn && cell.type === "business" && !buildWhy(game, cell)) {
          li.classList.add("can-build");
          const t = document.createElement("span");
          t.className = "tag me";
          t.textContent = "🏗 можна";
          li.appendChild(t);
        }
        li.classList.toggle("is-mortgaged", isMortgaged(game, cell.pos));
        li.addEventListener("click", () => openCell(cell.pos));
        list.appendChild(li);
      });
    }

    // Дія з додатковими даними (ставка, пропозиція обміну)
    async function send(action, extra, errId) {
      const scope = errId === "trade-error" ? "#trade-buttons button" : "#actions button";
      document.querySelectorAll(scope).forEach((b) => { b.disabled = true; });
      const resp = await ask("game_action", Object.assign({ action }, extra || {}));
      if (!resp.ok) {
        if (latestRoom) renderPlay(latestRoom);
        $(errId || "action-error").textContent = resp.error;
      }
      return resp;
    }

    async function doAction(action, pos) {
      const fromSheet = pos !== undefined;
      const scope = fromSheet ? "#sheet-actions button" : "#actions button";
      document.querySelectorAll(scope).forEach((b) => { b.disabled = true; });
      const resp = await ask("game_action", fromSheet ? { action, pos } : { action });
      if (!resp.ok) {
        if (latestRoom) renderPlay(latestRoom);
        $(fromSheet ? "sheet-error" : "action-error").textContent = resp.error;
      }
    }

    // ---------- Таймер ходу ----------
    let roundText = "";
    let deadlineAt = 0;
    let countdown = null;
    function startCountdown(game) {
      // Аукціон і обмін мають свій час; інакше — час на хід
      const myDebt = (game.debts || {})[me];
      const anyDebt = Object.values(game.debts || {}).find((d) => d.seconds_left != null);
      const timed = game.auction || game.trade || myDebt || anyDebt;
      const secs = timed ? timed.seconds_left : game.seconds_left;
      deadlineAt = secs != null ? Date.now() + secs * 1000 : 0;
      if (countdown) clearInterval(countdown);
      const tick = () => {
        const el = $("round-info");
        if (!deadlineAt) { el.textContent = roundText; el.classList.remove("urgent"); return; }
        const left = Math.max(0, Math.round((deadlineAt - Date.now()) / 1000));
        el.textContent = roundText + " · ⏱ " + left + " с";
        el.classList.toggle("urgent", left <= (timed ? 5 : 15));
        document.querySelectorAll(".js-left").forEach((x) => { x.textContent = left + " с"; });
      };
      tick();
      if (deadlineAt) countdown = setInterval(tick, 500);
    }

    // ---------- Кінець гри ----------
    function renderResult(room, game) {
      const card = $("result-card");
      const res = game.result;
      show(card, room.status === "finished" && !!res);
      if (!res) return;
      const nameOf = (id) => (room.players.find((p) => p.id === id) || {}).name || "?";
      $("result-title").textContent = res.winners.length > 1
        ? "🤝 Нічия: " + res.winners.map(nameOf).join(", ")
        : "🏆 Переможець: " + nameOf(res.winners[0]);
      const list = $("result-list");
      list.textContent = "";
      res.ranking.forEach((r) => {
        const p = room.players.find((x) => x.id === r.id);
        if (!p) return;
        const li = playerItem(p, room);
        const cap = document.createElement("span");
        cap.className = "money" + (r.bankrupt ? " negative" : "");
        cap.textContent = r.bankrupt ? "💀 банкрут" : "капітал " + r.capital + CUR;
        li.appendChild(cap);
        list.appendChild(li);
      });
      renderSummary(room, res.summary);
    }

    // ---------- Підсумки партії ----------
    function renderSummary(room, sum) {
      const box = $("result-summary");
      box.textContent = "";
      if (!sum) return;
      const nameOf = (id) => (room.players.find((p) => p.id === id) || {}).name || "?";
      const facts = [];
      if (sum.rent_got) facts.push(["💰", "Найбільше заробив на оренді: " + nameOf(sum.rent_got.id), sum.rent_got.value + CUR]);
      if (sum.rent_paid) facts.push(["💸", "Найбільше заплатив оренди: " + nameOf(sum.rent_paid.id), sum.rent_paid.value + CUR]);
      if (sum.top_cell) facts.push([sum.top_cell.icon || "🏢", "Найприбутковіша фірма: " + sum.top_cell.name, sum.top_cell.value + CUR]);
      if (sum.bought) facts.push(["🛒", "Купив найбільше фірм: " + nameOf(sum.bought.id), String(sum.bought.value)]);
      if (sum.paid_bank) facts.push(["🏦", "Найбільше віддав банку: " + nameOf(sum.paid_bank.id), sum.paid_bank.value + CUR]);
      if (facts.length) {
        const ul = document.createElement("ul");
        ul.className = "facts";
        facts.forEach(([icon, text, value]) => {
          const li = document.createElement("li");
          const i = document.createElement("span");
          i.className = "f-icon";
          i.textContent = icon;
          const t = document.createElement("span");
          t.textContent = text;
          const b = document.createElement("b");
          b.textContent = value;
          li.append(i, t, b);
          ul.appendChild(li);
        });
        box.appendChild(ul);
      }
      if (sum.history && sum.history.length > 1) box.appendChild(capitalChart(room, sum.history));
    }

    // Графік капіталу кожного гравця по колах
    function capitalChart(room, history) {
      const W = 320, H = 150, L = 34, R = 8, T = 8, B = 20;
      const NS = "http://www.w3.org/2000/svg";
      const ids = room.turn_order;
      const values = history.flatMap((h) => ids.map((id) => h[id] || 0));
      const max = Math.max(100, ...values);
      const min = Math.max(0, Math.floor(Math.min(...values) * 0.8 / 100) * 100);   // щоб лінії не зливалися
      const x = (i) => L + (i * (W - L - R)) / Math.max(1, history.length - 1);
      const y = (v) => T + (H - T - B) * (1 - (v - min) / Math.max(1, max - min));
      const svg = document.createElementNS(NS, "svg");
      svg.setAttribute("viewBox", "0 0 " + W + " " + H);
      svg.setAttribute("role", "img");
      svg.setAttribute("aria-label", "Графік капіталу гравців по колах");
      const add = (tag, attrs, text) => {
        const el = document.createElementNS(NS, tag);
        Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v));
        if (text) el.textContent = text;
        svg.appendChild(el);
        return el;
      };
      [0, 0.5, 1].forEach((f) => {
        const v = Math.round(min + (max - min) * f);
        add("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: "#e2d3ad", "stroke-width": 1 });
        add("text", { x: L - 4, y: y(v) + 3, "text-anchor": "end", "font-size": 9, fill: "#6b5a45" }, String(v));
      });
      add("text", { x: L, y: H - 4, "font-size": 9, fill: "#6b5a45" }, "коло 1");
      add("text", { x: W - R, y: H - 4, "text-anchor": "end", "font-size": 9, fill: "#6b5a45" }, "кінець");
      ids.forEach((id) => {
        const p = room.players.find((pl) => pl.id === id);
        if (!p) return;
        const pts = history.map((h, i) => x(i).toFixed(1) + "," + y(h[id] || 0).toFixed(1)).join(" ");
        add("polyline", { points: pts, fill: "none", stroke: p.color, "stroke-width": 2.5, "stroke-linejoin": "round" });
        const last = history[history.length - 1][id] || 0;
        add("circle", { cx: x(history.length - 1), cy: y(last), r: 3.5, fill: p.color });
      });
      const wrap = document.createElement("div");
      wrap.className = "chart-box";
      const h3 = document.createElement("h3");
      h3.textContent = "📈 Капітал по колах";
      wrap.append(h3, svg);
      return wrap;
    }

    // ---------- Картка клітинки ----------
    function addRow(table, label, value) {
      const tr = document.createElement("tr");
      const th = document.createElement("th");
      th.textContent = label;
      const td = document.createElement("td");
      td.textContent = value;
      tr.append(th, td);
      table.appendChild(tr);
    }

    function openCell(pos) {
      if (!board) return;
      const cell = board.cells[pos - 1];
      const sheet = $("cell-sheet");
      sheet.dataset.pos = String(pos);
      const table = $("sheet-table");
      table.textContent = "";
      $("sheet-title").textContent = (cell.icon ? cell.icon + " " : "") + cell.name;
      $("sheet-note").textContent = "";
      const stripe = $("sheet-stripe");
      stripe.style.background = cell.group ? board.groups[cell.group].color : "var(--wood)";
      hideTapHint();
      highlightGroup(cell.group);

      const typeNames = {
        business: "Підприємство", transport: "Транспортна компанія", utility: "Комунальна компанія",
        start: "Кутова клітинка", check: "Кутова клітинка", forum: "Кутова клітинка",
        go_to_check: "Кутова клітинка", chance: "Картка", event: "Картка", tax: "Податок", fine: "Штраф",
      };
      let sub = typeNames[cell.type] + " · клітинка " + pos;
      if (cell.group) {
        const g = board.groups[cell.group];
        const members = board.cells.filter((c) => c.group === cell.group);
        sub = g.symbol + " " + g.label + " група (" + members.length + " клітинки: " +
          members.map((c) => c.pos).join(", ") + ") · ця — " + pos;
      }
      $("sheet-sub").textContent = sub;

      if (cell.type === "business") {
        addRow(table, "Ціна", cell.price + CUR);
        addRow(table, "Крок розширення", cell.step + CUR);
        addRow(table, "Оренда", cell.rents[0] + CUR);
        addRow(table, "Уся група", cell.rents[0] * 2 + CUR);
        board.levels.forEach((lvl, i) => addRow(table, LEVEL_LABELS[lvl], cell.rents[i + 1] + CUR));
        $("sheet-note").textContent = "Розширювати можна, коли вся група твоя і жодна її клітинка не в заставі. Будуй рівномірно по групі. " +
          "Застава: банк дає 55% від ціни й розширень; викупити за ту саму суму можна протягом кола, інакше фірма йде банку. Оренда за фірму в заставі йде.";
      } else if (cell.type === "transport") {
        addRow(table, "Ціна", cell.price + CUR);
        board.transport_rent.forEach((r, i) =>
          addRow(table, "Оренда, якщо компаній " + (i + 1), r + CUR));
        $("sheet-note").textContent = "Транспортні компанії не розширюються.";
      } else if (cell.type === "utility") {
        addRow(table, "Ціна", cell.price + CUR);
        board.utility_mult.forEach((m, i) =>
          addRow(table, "Оренда, якщо компаній " + (i + 1), "кубики × " + m));
        $("sheet-note").textContent = "Комунальні компанії не розширюються.";
      } else if (cell.type === "tax" || cell.type === "fine") {
        addRow(table, "Платіж банку", cell.amount + CUR);
      } else if (cell.type === "start") {
        addRow(table, "За кожне нове коло", board.pass_start + CUR);
      } else if (cell.type === "chance") {
        $("sheet-note").textContent = "Візьми картку з колоди «Можливості».";
      } else if (cell.type === "event") {
        $("sheet-note").textContent = "Візьми картку з колоди «Економічні події».";
      } else if (cell.type === "check") {
        $("sheet-note").textContent = "Звичайна зупинка безпечна. Хто відправлений сюди, виходить: заплативши 50 $, картою «Пропуск перевірки» або викинувши дубль (3 спроби).";
      } else if (cell.type === "forum") {
        $("sheet-note").textContent = "Безпечна зупинка: без виплат і штрафів.";
      } else if (cell.type === "go_to_check") {
        const check = board.cells.find((c) => c.type === "check");
        $("sheet-note").textContent = "Фішка переходить на клітинку " + check.pos + " («" + check.name + "») без виплати за Старт.";
      }

      const room = latestRoom;
      const game = room && room.game;
      const actionsEl = $("sheet-actions");
      actionsEl.textContent = "";
      $("sheet-error").textContent = "";
      if (["business", "transport", "utility"].includes(cell.type)) {
        const m = game && mortgageOf(game, pos);
        if (m) {
          addRow(table, "У заставі", m.amount + CUR + " · викуп до кола " + m.until);
        } else {
          addRow(table, "Застава банку (55%)", "+" + (game ? mortgageAmount(game, cell) : cell.mortgage) + CUR);
        }
        const ownerId = game && game.owner ? game.owner[String(pos)] : null;
        const owner = ownerId && room.players.find((p) => p.id === ownerId);
        addRow(table, "Власник", owner ? owner.name + (owner.id === me ? " (ти)" : "") : "банк (вільна)");
        if (owner) addRow(table, "Зараз", levelText(game, cell, owner.id) || "—");
        if (owner && owner.id === me && room.status === "playing") renderCellActions(room, game, cell);
      }

      const here = room && room.game
        ? room.players.filter((p) => room.game.position[p.id] === pos).map((p) => p.name)
        : [];
      $("sheet-here").textContent = here.length ? "Тут стоять: " + here.join(", ") : "";

      sheet.hidden = false;
      sheet.querySelector(".sheet-body").scrollTop = 0;
      $("sheet-close").focus({ preventScroll: true });
    }

    function sheetButton(text, cls, action, pos, why, locked) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "button " + cls;
      btn.textContent = text;
      btn.disabled = locked || !!why;
      btn.addEventListener("click", () => doAction(action, pos));
      $("sheet-actions").appendChild(btn);
      if (why && !locked) {
        const p = document.createElement("p");
        p.className = "why";
        p.textContent = why;
        $("sheet-actions").appendChild(p);
      }
    }

    function renderCellActions(room, game, cell) {
      const myTurn = game.current === me;
      const pos = cell.pos;
      const box = $("sheet-actions");
      const debt = inDebt(game);
      if (!myTurn && !debt) {
        const p = document.createElement("p");
        p.className = "why";
        p.textContent = "Розширювати, закладати й викупляти можна під час свого ходу.";
        box.appendChild(p);
      }
      const locked = !myTurn && !debt;
      const lvl = lvlOf(game, pos);
      if (cell.type === "business" && !isMortgaged(game, pos)) {
        if (lvl < board.levels.length) {
          sheetButton("🏗 Побудувати " + LEVEL_LABELS[board.levels[lvl]] + " за " + stepCost(game, cell) + CUR +
            (hasDiscount(game) ? " (знижка 50%)" : ""),
            "gold", "build", pos, buildWhy(game, cell), locked);
        }
        if (lvl > 0) {
          sheetButton("Продати " + LEVEL_LABELS[board.levels[lvl - 1]] + " (+" + cell.sell + CUR + ")",
            "secondary", "sell", pos, sellWhy(game, cell), locked);
        }
      }
      if (isMortgaged(game, pos)) {
        const m = mortgageOf(game, pos);
        const why = game.money[me] < m.amount ? "Не вистачає грошей: потрібно " + m.amount + CUR : "";
        sheetButton("🔓 Викупити за " + m.amount + CUR, "gold", "redeem", pos, why, locked);
      } else {
        sheetButton("🏦 Закласти банку (+" + mortgageAmount(game, cell) + CUR + ")", "secondary", "mortgage", pos,
          mortgageWhy(game, cell), locked);
      }
    }

    // ---------- Обмін ----------
    let draft = null;          // пропозиція, яку я зараз складаю
    let tradeMode = "";        // compose | wait | incoming
    let seenTradeKey = "";

    function tradeable(game, cell) {
      if (!["business", "transport", "utility"].includes(cell.type)) return false;
      return !(cell.type === "business" && groupOf(cell.group).some((p) => lvlOf(game, p)));
    }

    function cellsOf(game, pid) {
      return Object.keys(game.owner || {})
        .filter((pos) => game.owner[pos] === pid)
        .map((pos) => board.cells[Number(pos) - 1])
        .sort((x, y) => x.pos - y.pos);
    }

    const tradeFee = (cell) => {
      const m = mortgageOf(latestRoom.game, cell.pos);
      return m ? Math.ceil(m.amount * (latestRoom.game.trade_fee_rate || 0.1) - 1e-9) : 0;
    };
    const cellLabel = (game, cell) => (cell.icon ? cell.icon + " " : "") + cell.name +
      (isMortgaged(game, cell.pos) ? " 🔒" : "");

    function openTrade() {
      $("trade-sheet").hidden = false;
      $("trade-error").textContent = "";
      tradeMode = "";
      renderTrade();
    }

    function closeTrade() {
      $("trade-sheet").hidden = true;
      tradeMode = "";
    }

    function renderTrade() {
      const room = latestRoom;
      if (!room || !room.game || $("trade-sheet").hidden) return;
      const game = room.game;
      const t = game.trade;
      const mode = t ? (t.to === me ? "incoming" : t.from === me ? "wait" : "") : "compose";
      if (!mode || (mode === "compose" && (game.current !== me || game.auction))) { closeTrade(); return; }
      if (mode === "compose" && tradeMode === "compose") return;   // не скидати те, що вже вибрано
      tradeMode = mode;
      const body = $("trade-body");
      const btns = $("trade-buttons");
      body.textContent = "";
      btns.textContent = "";
      if (mode === "compose") composeTrade(room, game, body, btns);
      else showOffer(room, game, t, mode, body, btns);
    }

    function addTradeBtn(text, cls, onClick) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "button " + cls;
      b.textContent = text;
      b.addEventListener("click", onClick);
      $("trade-buttons").appendChild(b);
      return b;
    }

    function composeTrade(room, game, body, btns) {
      const others = room.turn_order.filter((id) => id !== me);
      if (!draft || !others.includes(draft.to)) {
        draft = { to: others[0], give: new Set(), get: new Set() };
      }
      const hint = document.createElement("p");
      hint.className = "hint";
      hint.textContent = "З ким міняєшся?";
      const chips = document.createElement("div");
      chips.className = "chips";
      others.forEach((id) => {
        const p = room.players.find((x) => x.id === id);
        const c = document.createElement("button");
        c.type = "button";
        c.className = "chip" + (id === draft.to ? " on" : "");
        const dot = document.createElement("span");
        dot.className = "dot";
        dot.style.background = p.color;
        c.append(dot, document.createTextNode(p.name));
        c.addEventListener("click", () => {
          draft = { to: id, give: new Set(), get: new Set() };
          tradeMode = "";
          renderTrade();
        });
        chips.appendChild(c);
      });
      body.append(hint, chips);

      const other = room.players.find((x) => x.id === draft.to);
      body.appendChild(tradeSide(game, "Ти віддаєш", cellsOf(game, me), draft.give, "give-money", game.money[me]));
      body.appendChild(tradeSide(game, other.name + " віддає тобі", cellsOf(game, draft.to), draft.get, "get-money", game.money[draft.to]));

      const note = document.createElement("p");
      note.className = "hint small";
      note.textContent = "Бізнеси з розширеннями обміняти не можна — спершу продай розширення. " +
        "За клітинку в заставі (🔒) новий власник платить банку 10% від застави.";
      body.appendChild(note);

      addTradeBtn("📨 Надіслати пропозицію", "gold", async () => {
        const offer = {
          to: draft.to,
          give: [...draft.give],
          get: [...draft.get],
          give_money: Number($("give-money").value) || 0,
          get_money: Number($("get-money").value) || 0,
        };
        $("trade-error").textContent = "";
        const resp = await send("propose_trade", { offer }, "trade-error");
        if (resp.ok) { tradeMode = ""; renderTrade(); }
        else document.querySelectorAll("#trade-buttons button").forEach((b) => { b.disabled = false; });
      });
      addTradeBtn("Закрити", "secondary", closeTrade);
    }

    function tradeSide(game, title, cells, chosen, moneyId, maxMoney) {
      const box = document.createElement("div");
      box.className = "trade-side";
      const h = document.createElement("h3");
      h.textContent = title;
      const pick = document.createElement("div");
      pick.className = "pick";
      const ok = cells.filter((c) => tradeable(game, c));
      if (!ok.length) {
        const e = document.createElement("p");
        e.className = "empty";
        e.textContent = "Немає бізнесів для обміну";
        pick.appendChild(e);
      }
      ok.forEach((cell) => {
        const lab = document.createElement("label");
        if (cell.group) lab.style.setProperty("--g", board.groups[cell.group].color);
        const box2 = document.createElement("input");
        box2.type = "checkbox";
        box2.checked = chosen.has(cell.pos);
        box2.addEventListener("change", () => {
          if (box2.checked) chosen.add(cell.pos); else chosen.delete(cell.pos);
        });
        lab.append(box2, document.createTextNode(cellLabel(game, cell)));
        pick.appendChild(lab);
      });
      const money = document.createElement("label");
      money.className = "money-input";
      const inp = document.createElement("input");
      inp.type = "number";
      inp.id = moneyId;
      inp.min = "0";
      inp.max = String(Math.max(0, maxMoney));
      inp.step = "10";
      inp.inputMode = "numeric";
      inp.placeholder = "0";
      money.append(document.createTextNode("+ гроші:"), inp, document.createTextNode("$"));
      box.append(h, pick, money);
      return box;
    }

    function offerList(game, cells, money) {
      const ul = document.createElement("ul");
      cells.forEach((pos) => {
        const li = document.createElement("li");
        li.textContent = cellLabel(game, board.cells[pos - 1]);
        ul.appendChild(li);
      });
      if (money) {
        const li = document.createElement("li");
        li.textContent = "💵 " + money + CUR;
        ul.appendChild(li);
      }
      if (!ul.children.length) {
        const li = document.createElement("li");
        li.textContent = "нічого";
        ul.appendChild(li);
      }
      return ul;
    }

    function showOffer(room, game, t, mode, body, btns) {
      const from = room.players.find((p) => p.id === t.from);
      const to = room.players.find((p) => p.id === t.to);
      const sum = document.createElement("div");
      sum.className = "trade-sum";
      const head = document.createElement("p");
      head.textContent = mode === "incoming"
        ? from.name + " пропонує тобі обмін:"
        : "Твоя пропозиція для " + to.name + ":";
      const t1 = document.createElement("p");
      t1.className = "side-title";
      t1.textContent = mode === "incoming" ? "✅ Ти отримаєш:" : "Ти віддаєш:";
      const t2 = document.createElement("p");
      t2.className = "side-title";
      t2.textContent = mode === "incoming" ? "↩️ Ти віддаєш:" : "Ти отримаєш:";
      // incoming: я отримую t.give і t.give_money
      const mine = mode === "incoming" ? [t.give, t.give_money, t.get, t.get_money] : [t.give, t.give_money, t.get, t.get_money];
      sum.append(head, t1, offerList(game, mine[0], mine[1]), t2, offerList(game, mine[2], mine[3]));
      body.appendChild(sum);

      const received = mode === "incoming" ? t.give : t.get;
      const fee = received.filter((p) => isMortgaged(game, p)).reduce((s, p) => s + tradeFee(board.cells[p - 1]), 0);
      if (fee) {
        const f = document.createElement("p");
        f.className = "hint small";
        f.textContent = "Збір банку за клітинки в заставі: " + fee + CUR + ".";
        body.appendChild(f);
      }
      const wait = document.createElement("p");
      wait.className = "trade-wait";
      const left = document.createElement("span");
      left.className = "js-left";
      wait.append(document.createTextNode(mode === "incoming" ? "⏱ На відповідь: " : "⏳ Чекаємо відповідь · "), left);
      body.appendChild(wait);

      if (mode === "incoming") {
        addTradeBtn("✅ Прийняти", "gold", () => send("accept_trade", null, "trade-error"));
        addTradeBtn("❌ Відхилити", "secondary", () => send("decline_trade", null, "trade-error"));
      } else {
        addTradeBtn("Скасувати пропозицію", "secondary", () => send("cancel_trade", null, "trade-error"));
        addTradeBtn("Згорнути", "ghost", closeTrade);
      }
    }

    // Нова пропозиція для мене — вікно відкривається саме
    function syncTrade(game) {
      const t = game.trade;
      const key = t ? t.from + ">" + t.to + ":" + t.give.join(",") + "|" + t.get.join(",") + "|" + t.give_money + "|" + t.get_money : "";
      if (key !== seenTradeKey) {
        seenTradeKey = key;
        if (t && t.to === me) openTrade();
        else if (!t) closeTrade();          // обмін завершився — результат видно в повідомленнях
        else { tradeMode = ""; renderTrade(); }
      } else {
        renderTrade();
      }
    }

    function closeCell() { $("cell-sheet").hidden = true; highlightGroup(null); }

    // Підсвічує всі клітинки однієї групи, решта поля тьмяніє
    function highlightGroup(group) {
      const el = $("board");
      el.classList.toggle("focus-group", !!group);
      el.querySelectorAll(".cell").forEach((c) => {
        c.classList.toggle("in-group", !!group && c.dataset.group === group);
      });
    }

    // Підказка «торкнись клітинки» — показується, доки гравець її не закриє
    function showTapHint() { show($("tap-hint"), !store.get("be-hint-cells")); }
    function hideTapHint() { store.set("be-hint-cells", true); show($("tap-hint"), false); }
    $("tap-hint-close").addEventListener("click", hideTapHint);
    $("sheet-close").addEventListener("click", closeCell);
    $("cell-sheet").addEventListener("click", (e) => { if (e.target.id === "cell-sheet") closeCell(); });
    $("trade-sheet").addEventListener("click", (e) => { if (e.target.id === "trade-sheet") closeTrade(); });
    $("card-pop").addEventListener("click", () => show($("card-pop"), false));
    $("deck-chance").addEventListener("click", () => openDeck("chance"));

    // Пласке поле або об'ємне (3D), як дошка на столі
    // Повне 3D (крутиться поле, будиночки, 3D-кубики) — тільки на ноутбуці
    const PRO_MQ = window.matchMedia("(min-width: 900px) and (min-height: 521px)");
    function isPro3d() { return store.get("be-3d") !== false && PRO_MQ.matches && !reduceMotion; }
    const cam = Object.assign({ rx: 42, rz: 0 }, store.get("be-cam") || {});
    function applyCam(smooth) {
      const b = $("board");
      b.classList.toggle("cam-smooth", !!smooth);
      b.style.setProperty("--rx", cam.rx + "deg");
      b.style.setProperty("--rz", cam.rz + "deg");
    }
    function snapCam() {
      cam.rz = Math.round(cam.rz / 90) * 90;
      applyCam(true);
      store.set("be-cam", cam);
    }
    (function setupCamera() {
      const wrap = document.querySelector(".board-wrap");
      const ctrl = document.createElement("div");
      ctrl.className = "cam-ctrl";
      [["⟲", "Повернути поле", () => { cam.rz -= 90; }],
       ["⟳", "Повернути поле", () => { cam.rz += 90; }],
       ["⤒", "Нахилити більше", () => { cam.rx = Math.min(62, cam.rx + 8); }],
       ["⤓", "Нахилити менше", () => { cam.rx = Math.max(18, cam.rx - 8); }],
       ["⌂", "Як було", () => { cam.rx = 42; cam.rz = 0; }]].forEach(([t, title, fn]) => {
        const b = document.createElement("button");
        b.type = "button"; b.textContent = t; b.title = title;
        b.addEventListener("click", () => { fn(); snapCam(); });
        ctrl.appendChild(b);
      });
      const tip = document.createElement("p");
      tip.className = "cam-tip";
      tip.textContent = "🖱 Затисни й потягни поле, щоб покрутити";
      wrap.append(ctrl, tip);
      let drag = null, suppressClick = false;
      wrap.addEventListener("pointerdown", (e) => {
        if (!isPro3d() || e.button !== 0 || e.target.closest(".cam-ctrl, .tap-hint")) return;
        drag = { x: e.clientX, y: e.clientY, rx: cam.rx, rz: cam.rz, moved: false, id: e.pointerId };
      });
      wrap.addEventListener("pointermove", (e) => {
        if (!drag || e.pointerId !== drag.id) return;
        const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
        if (!drag.moved && Math.hypot(dx, dy) < 6) return;
        if (!drag.moved) { drag.moved = true; wrap.classList.add("dragging"); try { wrap.setPointerCapture(e.pointerId); } catch (err) {} }
        cam.rz = drag.rz + dx * 0.35;
        cam.rx = Math.max(18, Math.min(62, drag.rx - dy * 0.2));
        applyCam(false);
      });
      const end = (e) => {
        if (!drag || e.pointerId !== drag.id) return;
        if (drag.moved) { suppressClick = true; setTimeout(() => { suppressClick = false; }, 50); snapCam(); }
        wrap.classList.remove("dragging");
        drag = null;
      };
      wrap.addEventListener("pointerup", end);
      wrap.addEventListener("pointercancel", end);
      wrap.addEventListener("click", (e) => {
        if (suppressClick) { e.stopPropagation(); e.preventDefault(); suppressClick = false; }
      }, true);
      applyCam(false);
    })();
    function applyView() {
      const is3d = store.get("be-3d") !== false;
      document.querySelector(".board-wrap").classList.toggle("is-3d", is3d);
      document.querySelector(".board-wrap").classList.toggle("pro3d", isPro3d());
      if (latestRoom && latestRoom.game) { lastDiceKey = ""; renderDice(latestRoom.game); }
      $("view-btn").textContent = is3d ? "▦ 2D" : "🧊 3D";
      $("view-btn").title = is3d ? "Зробити поле пласким" : "Зробити поле об'ємним";
    }
    $("view-btn").addEventListener("click", () => {
      store.set("be-3d", store.get("be-3d") === false);
      applyView();
    });
    if (PRO_MQ.addEventListener) PRO_MQ.addEventListener("change", applyView);
    applyView();
    function applySound() {
      $("sound-btn").textContent = Sound.on ? "🔊" : "🔇";
      $("sound-btn").title = Sound.on ? "Вимкнути звук" : "Увімкнути звук";
    }
    $("sound-btn").addEventListener("click", () => {
      Sound.on = !Sound.on;
      store.set("be-sound", Sound.on);
      applySound();
      if (Sound.on) Sound.play("coin");
    });
    applySound();
    $("theme-btn").addEventListener("click", () => {
      const i = THEMES.findIndex((t) => t[0] === currentTheme());
      const next = setTheme(THEMES[(i + 1) % THEMES.length][0]);
      toast("🎨 Вигляд: " + next[1]);
    });
    $("deck-event").addEventListener("click", () => openDeck("event"));
    $("resign-btn").addEventListener("click", () => {
      if (window.confirm("Вийти з гри? Ти станеш банкрутом, а твої фірми повернуться в банк.")) doAction("resign");
    });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeCell(); closeTrade(); } });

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
    // Якщо сервер просто не відповів (прокидається, перезапуск) — пробуємо ще,
    // а не викидаємо гравця з кімнати. Ключ видаляємо лише коли сервер прямо відмовив.
    let entering = false;
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    async function enter() {
      if (entering) return;
      entering = true;
      try {
        const session = store.get(sessionKey(roomCode));
        if (session && session.token) {
          for (let attempt = 0; attempt < 40; attempt++) {
            const resp = await ask("resume", { code: roomCode, token: session.token });
            if (resp.ok) { me = resp.player_id; render(resp.room); return; }
            if (!/не відповідає/i.test(resp.error || "")) break;   // сервер прямо відмовив
            setStatus("Повертаю тебе в гру…", "offline");
            await sleep(3000);
            if (!socket.connected) return;   // після підключення enter() запуститься знову
          }
          if (me && !socket.connected) return;
          store.del(sessionKey(roomCode));
        }
        me = null;
        showJoin();
      } finally {
        entering = false;
      }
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
    const inviteText = "Го грати в BUSINESS EMPIRE! 🎲 Код кімнати: " + roomCode;
    $("invite-tg").href = "https://t.me/share/url?url=" + encodeURIComponent(link) + "&text=" + encodeURIComponent(inviteText);
    $("invite-wa").href = "https://wa.me/?text=" + encodeURIComponent(inviteText + " " + link);
    $("invite-vb").href = "viber://forward?text=" + encodeURIComponent(inviteText + " " + link);
    if (navigator.share) {
      show($("native-share"), true);
      $("native-share").addEventListener("click", () => {
        navigator.share({ title: "BUSINESS EMPIRE", text: inviteText, url: link }).catch(() => {});
      });
    }
    $("rematch-btn").addEventListener("click", async () => {
      const btn = $("rematch-btn");
      $("rematch-error").textContent = "";
      busy(btn, true);
      const resp = await ask("rematch");
      if (!resp.ok) { busy(btn, false); $("rematch-error").textContent = resp.error; }
    });
    $("share-btn").addEventListener("click", async () => {
      const btn = $("share-btn");
      try {
        await navigator.clipboard.writeText(link);
        btn.textContent = "Скопійовано ✓";
      } catch (e) {
        $("share-link").select();
        btn.textContent = "Виділено — скопіюй вручну";
      }
      setTimeout(() => { btn.textContent = "Копіювати посилання для друзів"; }, 2000);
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

  // ---------- Застосунок на телефоні ----------
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => { navigator.serviceWorker.register("/sw.js").catch(() => {}); });
  }
  const installBtn = $("install-btn");
  const standalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone;
  if (installBtn && !standalone) {
    let installEvent = null;
    // Android і комп'ютер (Chrome, Edge): браузер сам пропонує встановлення
    window.addEventListener("beforeinstallprompt", (e) => {
      e.preventDefault();
      installEvent = e;
      show(installBtn, true);
    });
    installBtn.addEventListener("click", async () => {
      if (!installEvent) return;
      installEvent.prompt();
      await installEvent.userChoice;
      installEvent = null;
      show(installBtn, false);
    });
    window.addEventListener("appinstalled", () => show(installBtn, false));
    // iPhone: встановлення лише через «Поділитися» → «На екран „Додому“»
    const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
    if (ios) show($("ios-hint"), true);
  }

  window.BE = { socket, page, roomCode };
})();
