# Mess Skipper

Mess Skipper is a tiny offline-tolerant tool that lets hostel students tell the mess how many people are skipping dinner. Live demo: https://amnakhan02.pythonanywhere.com

## The four questions

1. **User:** The main user is a mess manager at a hostel of about 150 students who must decide food quantities before cooking, along with students using cheap Android phones on weak hostel data.
2. **Constraint:** It must work over weak 2G-level connections on cheap phones, with no install, no sign-up, and tiny pages.
3. **The moment:** A student has ten seconds in the afternoon while thinking, “I'm eating outside tonight,” and the manager checks the count just before cooking.
4. **Success after two minutes:** The student has scanned, tapped once, and seen a clear confirmation, while the manager sees a correct live “Cook for N”.

## How it works

Each room has a secret QR code that opens that room's page. No tap means everyone is eating. A student uses the stepper to choose how many people in the room are skipping dinner and confirms the count. The server accepts changes before the configured cutoff (16:00 by default, Pakistan time) and rejects answers sent after it. The private manager page shows “Cook for N” and the rooms reporting skips.

## How it handles the constraint

The student page is a small, self-contained page with inline CSS and JavaScript. If a submission cannot reach the server, one pending answer is saved in the phone's localStorage and retried automatically when online, on page load, and while it remains pending. Students need no install and no sign-up.

## What it does not do

- It does not take payments or manage menus.
- It does not collect student names or contact details.
- A student who forgets to tap is counted as eating, so food is still cooked for them.
- The page must load once with a connection before an offline answer can be saved.
- It handles dinner only.
- An answer sent after the cutoff is rejected.

## Data protection decisions

The database stores room numbers, occupant counts, random room tokens, and dinner skip counts with their update timestamps. The random room token is the student's only credential. The manager key is read from an environment variable and is not stored in the source code; a wrong key receives a plain 404. Old skip rows can be removed with the `purge` command. The server determines the meal date and cutoff using its own clock, never a browser-supplied date or time. Database queries use parameters. The app makes no AI or third-party API calls.

The manager key is part of the private page URL. The application does not explicitly log it, but the Flask development server and hosting access logs may record request paths. Review access-log retention and visibility for the chosen host.

## Why no AI

A form with a number does not need AI.

## Setup and run

The project targets Python 3.13 and uses Flask, SQLite (included with Python), and Segno. Pytest is only for development. For a fresh checkout, create a virtual environment, then install the pinned dependencies:

```sh
python3.13 -m venv venv
venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt
```

Set the environment values before starting the app. The manager key should be a long random value kept private; the cutoff defaults to 16:00 and the database path defaults to `mess.db`.

Initialize the database and add either demo rooms or rooms from a CSV with `room_number,occupants` columns:

```sh
venv/bin/python manage.py init-db
venv/bin/python manage.py seed-demo
# Or, instead of demo rooms:
venv/bin/python manage.py add-rooms rooms.csv
```

Generate secret room QR files using the URL where the app will be reached:

```sh
venv/bin/python manage.py make-qr --base-url https://your-site.example
```

The QR files are written to `qr_out/`; they contain secret room links and should not be uploaded or shared publicly. Start the local development server and run the tests with:

```sh
venv/bin/python -m flask --app app run
venv/bin/python -m pytest
```

### PythonAnywhere deployment

Set the manager key, cutoff, and an absolute writable database path in the PythonAnywhere WSGI file before importing the Flask app. Keep the manager key out of source control. Reload the web app after changing the WSGI configuration. Use the deployed site's base URL when generating QR codes, and keep generated QR files private.

## Measurements

Network figures for the live site were measured with curl and Chrome DevTools on 2026-12-05.

For the Lean Machine Award, the live host's student page measured **2,597 bytes uncompressed** and **about 1,303 bytes compressed**. The runtime has **2 dependencies: Flask and segno**. On the normal online path, network use is one request to load the page and one small request per answer; the page loads nothing from other sites. Offline retries can send additional attempts when connectivity returns.

- Memory use: Measured in Chrome's Task Manager on the live student page: 24,856 K total tab memory (mostly browser overhead, any page uses a similar amount) and 2,048 K JavaScript memory allocated, of which 1,220 K was live.
- Slow-network load result: Loaded in 1.82 s on a simulated slow 2G-level connection (Chrome DevTools custom profile: 50 kbit/s download, 20 kbit/s upload, 800 ms latency, cache disabled, Incognito window with no extensions). One request, 1.6 kB transferred, 2.6 kB uncompressed.
- Lowest-spec device tested: No low-end physical phone was available. The page was opened on a Samsung Galaxy Z Flip 4 over Wi-Fi, and a low-end phone was simulated in Chrome DevTools with a 6x CPU slowdown. The page stayed usable with very little noticeable lag. This is a simulation and not a measurement on real low-end hardware.
