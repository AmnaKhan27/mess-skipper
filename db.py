# Database connection and table setup helpers for Mess Skipper.
import os
import sqlite3


# Open the configured SQLite database and enable foreign key checks.
def connect_db():
    database_path = os.environ.get("DB_PATH", "mess.db")
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


# Create the rooms and dinner skip tables if they do not exist yet.
def create_tables():
    connection = connect_db()
    try:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS rooms (
              id INTEGER PRIMARY KEY,
              room_number TEXT UNIQUE NOT NULL,
              occupants INTEGER NOT NULL CHECK (occupants >= 1),
              token TEXT UNIQUE NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS skips (
              room_id INTEGER NOT NULL REFERENCES rooms(id),
              meal_date TEXT NOT NULL,
              meal TEXT NOT NULL DEFAULT 'dinner',
              count INTEGER NOT NULL CHECK (count >= 0),
              updated_at TEXT NOT NULL,
              PRIMARY KEY (room_id, meal_date, meal)
            )
            """
        )
        connection.commit()
    finally:
        connection.close()
