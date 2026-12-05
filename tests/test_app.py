# Tests for the student API using a separate temporary database per test.
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys

import pytest

import app as app_module
from db import connect_db, create_tables


# Give each test a fresh database with two rooms and a Flask test client.
@pytest.fixture
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "test.db"
    monkeypatch.setenv("DB_PATH", str(database_path))
    monkeypatch.setenv("CUTOFF_TIME", "23:59")
    create_tables()
    connection = connect_db()
    connection.executemany(
        "INSERT INTO rooms (room_number, occupants, token) VALUES (?, ?, ?)",
        [("101", 3, "token-one"), ("102", 2, "token-two")],
    )
    connection.commit()
    connection.close()
    app_module.app.config["TESTING"] = True
    monkeypatch.setattr(
        app_module,
        "get_now",
        lambda: datetime(2026, 12, 5, 12, 0, tzinfo=timezone(timedelta(hours=5))),
    )
    with app_module.app.test_client() as test_client:
        yield test_client


# Confirm that a later answer replaces the earlier count for that room.
def test_saving_and_overwriting_count(client):
    first = client.post("/api/skip/token-one", json={"count": 2})
    second = client.post("/api/skip/token-one", json={"count": 1})

    assert first.status_code == 200
    assert second.get_json() == {"ok": True, "count": 1}
    state = client.get("/api/state/token-one").get_json()
    assert state["count"] == 1


# Reject a count above the room's occupant total.
def test_count_above_occupants_is_rejected(client):
    response = client.post("/api/skip/token-one", json={"count": 4})

    assert response.status_code == 400
    assert "message" in response.get_json()


# Reject a negative skip count.
def test_negative_count_is_rejected(client):
    response = client.post("/api/skip/token-one", json={"count": -1})

    assert response.status_code == 400
    assert "message" in response.get_json()


# Reject a count that is not a JSON integer.
def test_non_integer_count_is_rejected(client):
    response = client.post("/api/skip/token-one", json={"count": "two"})

    assert response.status_code == 400
    assert "message" in response.get_json()


# Return a plain not-found response for a token that does not exist.
def test_unknown_token_is_not_found(client):
    state_response = client.get("/api/state/unknown-token")
    save_response = client.post("/api/skip/unknown-token", json={"count": 1})

    for response in (state_response, save_response):
        assert response.status_code == 404
        assert response.mimetype == "text/plain"
        assert response.get_data(as_text=True) == "Not found"


# Reject a valid count after the cutoff using a replaceable server clock.
def test_cutoff_rejects_changes(client, monkeypatch):
    monkeypatch.setenv("CUTOFF_TIME", "16:00")
    fake_now = datetime(2026, 12, 5, 16, 1, tzinfo=timezone(timedelta(hours=5)))
    monkeypatch.setattr(app_module, "get_now", lambda: fake_now)
    response = client.post("/api/skip/token-one", json={"count": 1})

    assert response.status_code == 403
    assert "message" in response.get_json()
    state = client.get("/api/state/token-one").get_json()
    assert state["count"] == 0


# Keep one room's saved row unchanged when another room submits an answer.
def test_room_cannot_change_another_rooms_row(client):
    client.post("/api/skip/token-one", json={"count": 2})
    response = client.post("/api/skip/token-two", json={"count": 1})

    assert response.status_code == 200
    assert client.get("/api/state/token-one").get_json()["count"] == 2
    assert client.get("/api/state/token-two").get_json()["count"] == 1


# Require no-cache and security headers on API responses.
def test_api_response_headers(client):
    response = client.get("/api/state/token-one")

    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "no-referrer"


# Return the room number in a successful student page response.
def test_student_page_has_room_number(client):
    response = client.get("/r/token-one")

    assert response.status_code == 200
    assert b"Room 101" in response.data


# Return the same plain not-found response for an unknown student page token.
def test_student_page_unknown_token_is_not_found(client):
    response = client.get("/r/not-a-token")

    assert response.status_code == 404
    assert response.mimetype == "text/plain"


# Keep the complete student page below the 5 KB raw response budget.
def test_student_page_size_is_under_budget(client):
    response = client.get("/r/token-one")

    assert len(response.data) < 5120


# Check summary totals and include only rooms that have skips.
def test_manager_summary_math_and_skipping_rooms(client, monkeypatch):
    monkeypatch.setenv("MANAGER_KEY", "manager-secret")
    connection = connect_db()
    connection.execute(
        "INSERT INTO skips (room_id, meal_date, meal, count, updated_at) "
        "SELECT id, ?, ?, ?, ? FROM rooms WHERE room_number = ?",
        ("2026-12-05", "dinner", 2, "2026-12-05T12:00:00+05:00", "101"),
    )
    connection.commit()
    connection.close()

    response = client.get("/api/summary/manager-secret")
    summary = response.get_json()

    assert response.status_code == 200
    assert summary["total_students"] == 5
    assert summary["skipping"] == 2
    assert summary["cook_for"] == summary["total_students"] - summary["skipping"]
    assert summary["rooms"] == [{"room": "101", "skipping": 2, "of": 3}]


# Return identical plain not-found responses for a wrong manager key.
def test_wrong_manager_key_is_not_found_on_both_routes(client, monkeypatch):
    monkeypatch.setenv("MANAGER_KEY", "right-key")

    page = client.get("/m/wrong-key")
    summary = client.get("/api/summary/wrong-key")

    for response in (page, summary):
        assert response.status_code == 404
        assert response.mimetype == "text/plain"
        assert response.get_data(as_text=True) == "Not found"


# Never allow a missing or empty configured manager key to grant access.
def test_empty_manager_key_never_matches(client, monkeypatch):
    monkeypatch.setenv("MANAGER_KEY", "")

    assert client.get("/m/anything").status_code == 404
    assert client.get("/api/summary/anything").status_code == 404


# Report zero minutes remaining once the server clock passes the cutoff.
def test_locked_manager_summary_has_zero_minutes(client, monkeypatch):
    monkeypatch.setenv("MANAGER_KEY", "manager-secret")
    monkeypatch.setenv("CUTOFF_TIME", "16:00")
    fake_now = datetime(2026, 12, 5, 16, 0, tzinfo=timezone(timedelta(hours=5)))
    monkeypatch.setattr(app_module, "get_now", lambda: fake_now)

    summary = client.get("/api/summary/manager-secret").get_json()

    assert summary["locked"] is True
    assert summary["minutes_left"] == 0


# Render manager numbers without exposing the manager key in page text.
def test_manager_page_renders_initial_numbers_without_key(client, monkeypatch):
    monkeypatch.setenv("MANAGER_KEY", "manager-secret")

    response = client.get("/m/manager-secret")

    assert response.status_code == 200
    assert b"Cook for 5" in response.data
    assert b"5 students, 0 skipping" in response.data
    assert b"manager-secret" not in response.data
    assert response.headers["Cache-Control"] == "no-store"


# Format remaining minutes the same way the manager page displays them.
@pytest.mark.parametrize(
    ("minutes", "expected"),
    [
        (754, "12 h 34 min"),
        (120, "2 h"),
        (61, "1 h 1 min"),
        (60, "1 h"),
        (45, "45 min"),
        (1, "1 min"),
        (0, "less than 1 min"),
    ],
)
def test_manager_time_left_format(minutes, expected):
    assert app_module.format_minutes_left(minutes) == expected


# Run QR generation in a temporary folder and check every room SVG is nonempty.
def test_make_qr_creates_one_nonempty_svg_per_room(tmp_path, monkeypatch):
    database_path = tmp_path / "qr-test.db"
    monkeypatch.setenv("DB_PATH", str(database_path))
    create_tables()
    connection = connect_db()
    connection.executemany(
        "INSERT INTO rooms (room_number, occupants, token) VALUES (?, ?, ?)",
        [("201", 2, "token-201"), ("202", 3, "token-202")],
    )
    connection.commit()
    connection.close()

    project_dir = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["DB_PATH"] = str(database_path)
    result = subprocess.run(
        [
            sys.executable,
            str(project_dir / "manage.py"),
            "make-qr",
            "--base-url",
            "https://mess.example/",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )

    svg_files = sorted((tmp_path / "qr_out").glob("room-*.svg"))
    assert len(svg_files) == 2
    assert all(svg.stat().st_size > 0 for svg in svg_files)
    assert (tmp_path / "qr_out" / "sheet.html").is_file()
    assert "Created 2 QR codes." in result.stdout
