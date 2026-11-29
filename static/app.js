// BUSINESS EMPIRE — код для браузера.
// Телефон лише показує гру й надсилає прохання; рішення приймає сервер.
(function () {
  const page = document.body.dataset.page;       // home | lobby | game
  const roomCode = document.body.dataset.room;   // код кімнати на сторінці гри
  const statusEl = document.getElementById("connection-status");

  function setStatus(text, cls) {
    if (!statusEl) return;
    statusEl.textContent = text;
    statusEl.className = "status " + (cls || "");
  }

  // ---------- Зв'язок із сервером ----------
  const socket = io({ transports: ["websocket", "polling"] });
  socket.on("server_hello", () => setStatus("Онлайн", "online"));
  socket.on("disconnect", () => setStatus("Немає зв'язку, підключаюся знову…", "offline"));
  socket.on("connect_error", () => setStatus("Сервер прокидається, зачекай…", "offline"));

  // ---------- Лобі (наступні етапи) ----------
  // ---------- Гра і поле (наступні етапи) ----------

  window.BE = { socket, page, roomCode };
})();
