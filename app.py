# Flask application and the student API routes.
import os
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
    if request.path.startswith("/api/"):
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
