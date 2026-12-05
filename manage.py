# Command-line administration commands for Mess Skipper.
import argparse
import csv
import html
from pathlib import Path
import secrets
import sys
from datetime import datetime, timedelta, timezone

import segno

from db import connect_db, create_tables

PAKISTAN_TIME = timezone(timedelta(hours=5))


# Create the database tables before rooms or skips are managed.
def command_init_db(_args):
    create_tables()
    print("Database tables are ready.")


# Add rooms from a CSV file and report new and existing room numbers.
def command_add_rooms(args):
    added = 0
    skipped = 0
    connection = connect_db()
    try:
        with open(args.csv, newline="", encoding="utf-8") as room_file:
            reader = csv.DictReader(room_file)
            if reader.fieldnames != ["room_number", "occupants"]:
                raise ValueError("CSV header must be: room_number,occupants")
            for row in reader:
                room_number = row["room_number"].strip()
                occupants = int(row["occupants"])
                if not room_number:
                    raise ValueError("Room numbers cannot be empty")
                if occupants < 1:
                    raise ValueError("Occupants must be at least 1")
                existing = connection.execute(
                    "SELECT 1 FROM rooms WHERE room_number = ?",
                    (room_number,),
                ).fetchone()
                if existing:
                    skipped += 1
                    continue
                connection.execute(
                    "INSERT INTO rooms (room_number, occupants, token) VALUES (?, ?, ?)",
                    (room_number, occupants, secrets.token_urlsafe(6)),
                )
                added += 1
        connection.commit()
    except (OSError, csv.Error, KeyError, TypeError, ValueError) as error:
        connection.rollback()
        print("Could not add rooms: " + str(error), file=sys.stderr)
        raise SystemExit(1) from error
    finally:
        connection.close()
    print("Added: " + str(added) + "; skipped: " + str(skipped) + ".")


# Add six repeatable demo rooms with two to four occupants apiece.
def command_seed_demo(_args):
    demo_rooms = [
        ("Demo-101", 2),
        ("Demo-102", 3),
        ("Demo-103", 4),
        ("Demo-104", 2),
        ("Demo-105", 3),
        ("Demo-106", 4),
    ]
    connection = connect_db()
    added = 0
    try:
        for room_number, occupants in demo_rooms:
            result = connection.execute(
                "INSERT OR IGNORE INTO rooms (room_number, occupants, token) VALUES (?, ?, ?)",
                (room_number, occupants, secrets.token_urlsafe(6)),
            )
            added += result.rowcount
        connection.commit()
    finally:
        connection.close()
    print("Added " + str(added) + " demo rooms.")


# Remove skip records whose Pakistan-local meal date is older than the requested age.
def command_purge(args):
    today = datetime.now(PAKISTAN_TIME).date()
    oldest_kept_date = (today - timedelta(days=args.days)).isoformat()
    connection = connect_db()
    try:
        result = connection.execute(
            "DELETE FROM skips WHERE meal_date < ?",
            (oldest_kept_date,),
        )
        connection.commit()
    finally:
        connection.close()
    print("Deleted " + str(result.rowcount) + " old skip records.")


# Create one secret SVG QR code per room and an inline printable sheet.
def command_make_qr(args):
    base_url = args.base_url.rstrip("/")
    output_dir = Path("qr_out")
    output_dir.mkdir(parents=True, exist_ok=True)
    connection = connect_db()
    try:
        rooms = connection.execute(
            "SELECT room_number, occupants, token FROM rooms ORDER BY room_number"
        ).fetchall()
    finally:
        connection.close()

    cards = []
    for room in rooms:
        room_number = room["room_number"]
        room_url = base_url + "/r/" + room["token"]
        qr = segno.make(room_url)
        qr.save(str(output_dir / ("room-" + room_number + ".svg")), scale=4, border=2)
        label = html.escape(room_number)
        inline_svg = qr.svg_inline(scale=4, border=2)
        cards.append(
            '<article class="card"><div>' + inline_svg + '</div><strong>Room '
            + label + '</strong><br>' + str(room["occupants"]) + ' occupants</article>'
        )

    sheet = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Room QR codes</title>
<style>
@page{size:A4;margin:10mm}*{box-sizing:border-box}body{margin:0;font:12pt system-ui,sans-serif;color:#111}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:3mm}.card{height:62mm;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;border:1px solid #bbb;padding:2mm;break-inside:avoid;page-break-inside:avoid}.card svg{width:44mm;height:44mm}.card strong{margin-top:1mm}@media screen{body{padding:10mm}.grid{max-width:190mm}}
</style></head><body><main class="grid">""" + "".join(cards) + "</main></body></html>"
    (output_dir / "sheet.html").write_text(sheet, encoding="utf-8")
    print("Created " + str(len(rooms)) + " QR codes.")
    print("These files contain secret room links. Do not upload qr_out/ to GitHub or share it publicly.")


# Parse the requested admin command and run its handler.
def main():
    parser = argparse.ArgumentParser(description="Manage Mess Skipper data.")
    commands = parser.add_subparsers(dest="command", required=True)

    init_parser = commands.add_parser("init-db", help="create database tables")
    init_parser.set_defaults(handler=command_init_db)

    add_parser = commands.add_parser("add-rooms", help="add rooms from a CSV file")
    add_parser.add_argument("csv", help="CSV file with room_number,occupants columns")
    add_parser.set_defaults(handler=command_add_rooms)

    seed_parser = commands.add_parser("seed-demo", help="add six demo rooms")
    seed_parser.set_defaults(handler=command_seed_demo)

    purge_parser = commands.add_parser("purge", help="delete old skip records")
    purge_parser.add_argument("--days", type=int, required=True)
    purge_parser.set_defaults(handler=command_purge)

    qr_parser = commands.add_parser("make-qr", help="create room QR codes")
    qr_parser.add_argument("--base-url", required=True, help="public base URL for the app")
    qr_parser.set_defaults(handler=command_make_qr)

    args = parser.parse_args()
    if args.command == "purge" and args.days < 0:
        parser.error("--days must be zero or greater")
    args.handler(args)


if __name__ == "__main__":
    main()
