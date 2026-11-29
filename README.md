# BUSINESS EMPIRE

Онлайн-гра про бізнес для 2–4 гравців на телефоні. Сервер — Flask і Flask-SocketIO.

## Файли

| Файл | Що в ньому |
| --- | --- |
| `app.py` | сервер: налаштування, сторінки, зв'язок із гравцями, база |
| `game.py` | правила гри |
| `templates/index.html` | усі сторінки: головна, лобі, гра |
| `static/style.css` | стилі |
| `static/app.js` | код для браузера |
| `test_game.py` | автоматичні перевірки |
| `requirements.txt` | бібліотеки та версії |
| `render.yaml`, `.python-version` | налаштування Render |
| `.gitignore` | що не завантажувати на GitHub |

## Запуск на комп'ютері

Потрібен Python 3.12 або новіший.

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt pytest
python app.py
```

Відкрий http://localhost:5000. Напис «Онлайн» внизу означає, що зв'язок із сервером працює.

Перевірка тестами: `pytest`

## Публікація на Render

1. Завантаж файли на GitHub.
2. На Render: **New → Blueprint**, обери репозиторій.
3. Секретний ключ `SECRET_KEY` Render створить сам.

Що треба знати:
- Сервер працює одним процесом (`-w 1`), бо так вимагає Flask-SocketIO.
- Безкоштовний сервер засинає після 15 хвилин без відвідувачів і прокидається приблизно хвилину.
- Файл бази SQLite на безкоштовному Render зникає після перезапуску. Постійну базу обираємо до етапу 9.
