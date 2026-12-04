# Tests for the student API using a separate temporary database per test.
from datetime import datetime, timedelta, timezone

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
