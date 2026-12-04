# Command-line administration commands for Mess Skipper.
import argparse
import csv
import secrets
import sys
from datetime import datetime, timedelta, timezone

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

    args = parser.parse_args()
    if args.command == "purge" and args.days < 0:
        parser.error("--days must be zero or greater")
    args.handler(args)


if __name__ == "__main__":
    main()
