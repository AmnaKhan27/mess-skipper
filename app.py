# Flask application and the student API routes.
import os
import secrets
from datetime import datetime, timedelta, time, timezone

from flask import Flask, jsonify, request, Response, render_template

from db import connect_db

PAKISTAN_TIME = timezone(timedelta(hours=5))
app = Flask(__name__)
app.config["MANAGER_KEY"] = os.environ.get("MANAGER_KEY", "")
app.config["CUTOFF_TIME"] = os.environ.get("CUTOFF_TIME", "16:00")
app.config["DB_PATH"] = os.environ.get("DB_PATH", "mess.db")


# Return the current time in Pakistan's fixed UTC+5 timezone.
def get_now():
    return datetime.now(PAKISTAN_TIME)


# Read the dinner cutoff from the environment, defaulting to 16:00.
def get_cutoff():
    cutoff_text = os.environ.get("CUTOFF_TIME", "16:00")
    return time.fromisoformat(cutoff_text)


# Find a room for its secret token or return no room when it is unknown.
def find_room(token):
    connection = connect_db()
    try:
        return connection.execute(
            "SELECT id, room_number, occupants FROM rooms WHERE token = ?",
            (token,),
        ).fetchone()
    finally:
        connection.close()


# Add security headers to every response and disable caching for API responses.
@app.after_request
def add_response_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.path.startswith("/api/") or request.path.startswith("/m/"):
        response.headers["Cache-Control"] = "no-store"
    return response


# Read this room's saved dinner count for a Pakistan-local date.
def get_saved_count(room_id, meal_date):
    connection = connect_db()
    try:
        saved_skip = connection.execute(
            "SELECT count FROM skips WHERE room_id = ? AND meal_date = ? AND meal = ?",
            (room_id, meal_date, "dinner"),
        ).fetchone()
        return saved_skip["count"] if saved_skip else 0
    finally:
        connection.close()


# Show a small student page with the room state rendered into its first response.
@app.get("/r/<token>")
def student_page(token):
    room = find_room(token)
    if room is None:
        return Response("Not found", status=404, mimetype="text/plain")
    now = get_now()
    cutoff = get_cutoff()
    cutoff_label = cutoff.strftime("%I:%M %p").lstrip("0")
    return render_template(
        "student.html",
        room=room["room_number"],
        occupants=room["occupants"],
        count=get_saved_count(room["id"], now.date().isoformat()),
        locked=now.time() >= cutoff,
        cutoff_label=cutoff_label,
        token=token,
    )


# Check a manager key without allowing an unset key to grant access.
def manager_key_is_valid(candidate):
    expected = os.environ.get("MANAGER_KEY", "")
    return bool(expected) and secrets.compare_digest(
        expected.encode("utf-8"), candidate.encode("utf-8")
    )


# Format remaining minutes as hours and minutes for the manager display.
def format_minutes_left(minutes):
    if minutes < 1:
        return "less than 1 min"
    hours, remaining = divmod(minutes, 60)
    if hours and remaining:
        return str(hours) + " h " + str(remaining) + " min"
    if hours:
        return str(hours) + " h"
    return str(remaining) + " min"


# Build the live dinner summary for the server's current Pakistan-local date.
def build_summary():
    now = get_now()
    cutoff = get_cutoff()
    locked = now.time() >= cutoff
    connection = connect_db()
    try:
        room_rows = connection.execute(
            """
            SELECT r.room_number, r.occupants,
                   COALESCE(s.count, 0) AS skipping
            FROM rooms AS r
            LEFT JOIN skips AS s
              ON s.room_id = r.id AND s.meal_date = ? AND s.meal = ?
            ORDER BY r.room_number
            """,
            (now.date().isoformat(), "dinner"),
        ).fetchall()
    finally:
        connection.close()

    total_students = sum(row["occupants"] for row in room_rows)
    skipping = sum(row["skipping"] for row in room_rows)
    if locked:
        minutes_left = 0
    else:
        cutoff_at = datetime.combine(now.date(), cutoff, tzinfo=PAKISTAN_TIME)
        seconds_left = (cutoff_at - now).total_seconds()
        minutes_left = int((seconds_left + 59) // 60)
    return {
        "date": now.date().isoformat(),
        "total_students": total_students,
        "skipping": skipping,
        "cook_for": total_students - skipping,
        "locked": locked,
        "cutoff": cutoff.strftime("%H:%M"),
        "minutes_left": minutes_left,
        "rooms": [
            {
                "room": row["room_number"],
                "skipping": row["skipping"],
                "of": row["occupants"],
            }
            for row in room_rows
            if row["skipping"] > 0
        ],
    }


# Return the manager's dinner summary only when the URL key is valid.
@app.get("/api/summary/<manager_key>")
def manager_summary(manager_key):
    if not manager_key_is_valid(manager_key):
        return Response("Not found", status=404, mimetype="text/plain")
    return jsonify(build_summary())


# Show the manager page with the current summary in the first response.
@app.get("/m/<manager_key>")
def manager_page(manager_key):
    if not manager_key_is_valid(manager_key):
        return Response("Not found", status=404, mimetype="text/plain")
    now = get_now()
    summary = build_summary()
    return render_template(
        "manager.html",
        summary=summary,
        last_updated=now.strftime("%H:%M"),
        format_minutes_left=format_minutes_left,
    )


# Return the current room count and whether dinner changes are locked.
@app.get("/api/state/<token>")
def student_state(token):
    room = find_room(token)
    if room is None:
        return Response("Not found", status=404, mimetype="text/plain")

    now = get_now()
    meal_date = now.date().isoformat()
    cutoff = get_cutoff()
    return jsonify(
        {
            "room": room["room_number"],
            "occupants": room["occupants"],
            "count": get_saved_count(room["id"], meal_date),
            "locked": now.time() >= cutoff,
            "cutoff": cutoff.strftime("%H:%M"),
        }
    )


# Validate and save a room's dinner skip count, replacing its latest answer.
@app.post("/api/skip/<token>")
def save_skip(token):
    room = find_room(token)
    if room is None:
        return Response("Not found", status=404, mimetype="text/plain")

    payload = request.get_json(silent=True)
    count = payload.get("count") if isinstance(payload, dict) else None
    if isinstance(count, bool) or not isinstance(count, int):
        return jsonify({"message": "Count must be an integer."}), 400
    if count < 0 or count > room["occupants"]:
        return jsonify(
            {"message": "Count must be between 0 and the room's occupants."}
        ), 400

    now = get_now()
    cutoff = get_cutoff()
    if now.time() >= cutoff:
        return jsonify({"message": "Dinner count is already final."}), 403

    connection = connect_db()
    try:
        connection.execute(
            """
            INSERT INTO skips (room_id, meal_date, meal, count, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (room_id, meal_date, meal) DO UPDATE SET
              count = excluded.count,
              updated_at = excluded.updated_at
            """,
            (
                room["id"],
                now.date().isoformat(),
                "dinner",
                count,
                now.isoformat(),
            ),
        )
        connection.commit()
    finally:
        connection.close()
    return jsonify({"ok": True, "count": count})


# Keep the health check available for deployment checks.
@app.get("/health")
def health():
    return "ok"
