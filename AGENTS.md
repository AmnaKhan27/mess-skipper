
# PART A: AGENTS.md (paste this whole part into the file)

## Project in one paragraph

Mess Skipper lets hostel students tell the mess manager they are skipping dinner, so the mess cooks the right amount of food. Each room has its own secret QR code. A student scans it, sets how many people in the room are skipping, and taps confirm. **No tap means everyone is eating.** The manager opens a private page showing "Cook for N" and which rooms are skipping.

## The four questions (keep these in README.md too)

1. **User:** a mess manager at a hostel of about 150 students who must decide quantities before cooking; and the students, on cheap Android phones with weak hostel data.
2. **Constraint:** weak 2G-level connection, cheap phones, no install, no sign-up, tiny pages.
3. **The moment:** a student has 10 seconds in the afternoon, thinking "I'm eating outside tonight." The manager's moment is just before cooking.
4. **Success after two minutes:** the student scanned, tapped once, and saw a clear confirmation. The manager sees a correct live "Cook for N".

## Hard rules (never break these)

- **Stack:** Python 3.13, Flask, SQLite (built into Python), `segno` for QR codes. No other runtime dependencies. Dev-only: `pytest`.
- **No JavaScript frameworks, no CSS frameworks, no external fonts, no images, no CDN links.** Every page is plain HTML with inline CSS and a small inline script.
- **Student page budget:** under 5 KB total over the wire (HTML + CSS + JS). Measure it. Never add something that breaks this.
- **No accounts, no names, no phone numbers.** The only identifiers are room number and a random room token.
- **No secrets in code.** The manager key and any config come from environment variables. Commit `.env.example`, never `.env`.
- **Never let one room see or change another room's data.** The token in the URL is the only credential for a student.
- **No AI, no LLM calls, no external API calls.**
- **Do only what the current stage asks.** Do not add features, do not refactor earlier stages unless asked, do not install extra packages. If something seems missing, say so instead of building it.
- Keep code simple and commented in plain English. The owner is new to Flask and must be able to explain every line to judges.

## Behavior rules

- Dinner only (one meal). Design the table so a `meal` column exists, but only `'dinner'` is used.
- **Timezone:** Pakistan is UTC+5 with no daylight saving. Use a fixed offset: `timezone(timedelta(hours=5))`. Do NOT use `zoneinfo` (it needs an extra package on Windows).
- **Meal date:** always "today" in UTC+5. At midnight it rolls over and a new day opens with zero skips.
- **Cutoff:** configured by env var `CUTOFF_TIME` in `HH:MM` format, default `16:00`. Before the cutoff, students can set or change their count. After it, the server rejects changes and the student page shows "Locked: tonight's count is final."
- **The server decides the date and the lock using its own clock.** Never trust a date or time sent by the browser.
- **Latest answer wins.** Setting the count again overwrites the previous one. Setting it to 0 is the undo.
- **Validation:** count must be an integer from 0 up to the room's `occupants`. Anything else returns HTTP 400.
- **Unknown token:** return a plain 404 page that does not reveal whether a room exists.

## Data model (SQLite file: `mess.db`, path from env var `DB_PATH`, default `mess.db`)

```
rooms(
  id INTEGER PRIMARY KEY,
  room_number TEXT UNIQUE NOT NULL,
  occupants INTEGER NOT NULL CHECK (occupants >= 1),
  token TEXT UNIQUE NOT NULL
)

skips(
  room_id INTEGER NOT NULL REFERENCES rooms(id),
  meal_date TEXT NOT NULL,          -- 'YYYY-MM-DD'
  meal TEXT NOT NULL DEFAULT 'dinner',
  count INTEGER NOT NULL CHECK (count >= 0),
  updated_at TEXT NOT NULL,         -- ISO time, server clock
  PRIMARY KEY (room_id, meal_date, meal)
)
```

Use parameterized queries only (`?` placeholders). Never build SQL with f-strings.

## Routes

| Route | Who | What it does |
|---|---|---|
| `GET /r/<token>` | student | Tiny page: room number, stepper `[-] n [+]`, Confirm button, status line. |
| `GET /api/state/<token>` | student page | JSON: `{room, occupants, count, locked, cutoff}`. Used on page load. |
| `POST /api/skip/<token>` | student page | Body `{"count": n}`. Validates, checks cutoff, upserts. Returns JSON `{ok, count}` or an error with a clear `message`. |
| `GET /m/<manager_key>` | manager | Manager page. Wrong key returns the same plain 404. |
| `GET /api/summary/<manager_key>` | manager page | JSON used for auto-refresh. |
| `GET /health` | deployment | Returns `ok`. |

- Compare the manager key with `secrets.compare_digest`.
- Add `Cache-Control: no-store` to all `/api/*` responses.
- Add headers: `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`.

## Summary JSON shape

```
{
  "date": "2026-12-05",
  "total_students": 150,
  "skipping": 38,
  "cook_for": 112,
  "locked": false,
  "cutoff": "16:00",
  "minutes_left": 95,
  "rooms": [ {"room": "101", "skipping": 2, "of": 3}, ... ]   // only rooms with skipping > 0
}
```

`cook_for = total_students - skipping`. `minutes_left` is 0 once locked.

## Student page behavior (this is the Constraint Fit part, get it right)

1. Page loads with the room number and a stepper. Max value is the room's occupants. Default is the current saved count.
2. Student taps Confirm. The script sends the POST with an 8-second timeout.
3. **If it succeeds:** show "Done: 2 of 3 skipping dinner tonight. You can change this until 4:00 PM."
4. **If the network fails or times out:** save `{token, count}` in `localStorage` under one key, and show "Saved on your phone. It will send when you are online."
5. **Retry:** when the browser fires the `online` event, on every page load, and every 15 seconds while something is pending, try to send the saved answer. On success, clear it and update the message.
6. **If the server says locked (HTTP 403):** clear the pending item and show "Too late: dinner count is already final."
7. Only one pending item is kept (latest wins).
8. Honest limit: the page itself must load once with a connection. After that, tapping works offline.
9. Big touch targets (at least 56px), high contrast, system font, readable at arm's length on a cheap screen.

## Manager page behavior

- Huge text at top: **"Cook for 112"**.
- Under it: "150 students, 38 skipping".
- A status badge: "Open: closes in 95 min" or "Final".
- List of rooms with skips, e.g. "Room 101: 2 of 3".
- Auto-refreshes every 30 seconds with `fetch`. If a refresh fails, keep showing the last numbers and show "Offline, showing last update at HH:MM".
- Plain HTML, inline CSS, no chart libraries.

## Admin script: `manage.py` (command line only, no admin web UI)

- `python manage.py init-db` creates tables.
- `python manage.py add-rooms rooms.csv` reads `room_number,occupants` and creates rooms with a random token each: `secrets.token_urlsafe(6)`. Skips rooms that already exist.
- `python manage.py make-qr --base-url https://YOUR-SITE` writes one SVG per room into `qr_out/`, plus `qr_out/sheet.html`, a printable page with a grid of QR codes labelled with the room number. Folder `qr_out/` is in `.gitignore` because the tokens are secrets.
- `python manage.py seed-demo` creates 6 demo rooms (occupants between 2 and 4) for the video.
- `python manage.py purge --days 30` deletes skip rows older than 30 days (data minimization).

## Files and structure

```
mess-skipper/
  AGENTS.md
  README.md
  app.py              # Flask app and routes
  db.py               # connection + helper functions
  manage.py           # admin commands
  templates/          # student.html, manager.html, locked/404 pages (small)
  tests/test_app.py
  measure.py          # prints page sizes
  rooms.example.csv
  requirements.txt    # flask, segno
  requirements-dev.txt# pytest
  .env.example
  .gitignore          # venv/, *.db, .env, qr_out/, __pycache__/
```

## Tests required (pytest, use a temporary database)

- Valid token + valid count saves, and re-saving overwrites.
- Count above occupants returns 400. Negative or non-integer returns 400.
- Unknown token returns 404 on both page and API.
- After the cutoff, POST returns 403 and nothing changes. (Make "now" injectable so the test can fake the time.)
- Manager summary math: `cook_for = total - skipping`.
- Wrong manager key returns 404.
- One room cannot change another room's row.

## Definition of done

- All tests pass.
- Student page is under 5 KB, measured by `measure.py`.
- The full demo works with the browser set to "Offline" in dev tools and then back online.
- README documents the user, constraint, limits, and measurements.

---
