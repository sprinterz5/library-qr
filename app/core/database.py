import sqlite3
import os
from app.core.config import DB_PATH

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def save_reader_name(card: str, name: str) -> None:
    with db() as c:
        c.execute(
            "INSERT INTO reader_names (card_barcode, name, updated_at) VALUES (?, ?, datetime('now')) "
            "ON CONFLICT(card_barcode) DO UPDATE SET name=excluded.name, updated_at=excluded.updated_at",
            (card, name),
        )

def init_db():
    with db() as c:
        c.execute("""
        CREATE TABLE IF NOT EXISTS return_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            barcode TEXT NOT NULL,
            reader_id INTEGER,
            card_barcode TEXT,
            status TEXT NOT NULL DEFAULT 'PENDING', -- PENDING/APPROVED/REJECTED
            created_at TEXT NOT NULL,
            created_ip TEXT,
            created_ua TEXT,
            approved_at TEXT,
            approved_by TEXT
        )
        """)
        # Add card_barcode column if it doesn't exist (for existing databases)
        try:
            c.execute("ALTER TABLE return_requests ADD COLUMN card_barcode TEXT")
        except sqlite3.OperationalError:
            pass  # Column already exists
        # Таблица для выданных книг (логирование всех успешных выдач)
        c.execute("""
        CREATE TABLE IF NOT EXISTS issued_books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            barcode TEXT NOT NULL,
            reader_id INTEGER,
            card_barcode TEXT,
            loan_days INTEGER NOT NULL,
            issued_at TEXT NOT NULL,
            issued_by_ip TEXT,
            issued_by_ua TEXT
        )
        """)
        
        # Events table for dynamic homepage content
        c.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            type TEXT NOT NULL,       -- WORKSHOP, TRAINING, SESSION, etc.
            description TEXT,
            location TEXT,            -- e.g. "Library"
            date_display TEXT,        -- Free text label (optional now)
            event_date TEXT,          -- ISO8601 value for sorting/filtering
            color TEXT,               -- hex or class suffix
            created_at TEXT NOT NULL
        )
        """)
        
        # Migration: Add event_date if missing
        try:
            c.execute("ALTER TABLE events ADD COLUMN event_date TEXT")
        except sqlite3.OperationalError:
            pass

        # Optional end time supports multi-day events such as induction week.
        try:
            c.execute("ALTER TABLE events ADD COLUMN event_end_date TEXT")
        except sqlite3.OperationalError:
            pass

        # Migration: Add registration_link (custom override)
        try:
            c.execute("ALTER TABLE events ADD COLUMN registration_link TEXT")
        except sqlite3.OperationalError:
            pass

        # Names by card number, so the returns list can say who is returning.
        c.execute("""
        CREATE TABLE IF NOT EXISTS reader_names (
            card_barcode TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """)

        c.execute("""
        CREATE TABLE IF NOT EXISTS vip_guests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            visit_date TEXT NOT NULL,
            photo_url TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """)

        # Registrations from the "Registration for a Library Event" Microsoft Form,
        # pushed from its Excel responses by an Office Script (see
        # app/routers/registrations.py). response_id is the Forms "Id" column.
        c.execute("""
        CREATE TABLE IF NOT EXISTS event_registrations (
            response_id INTEGER PRIMARY KEY,
            event_id INTEGER,
            event_title TEXT,
            email TEXT,
            name TEXT,
            submitted_at TEXT,
            synced_at TEXT NOT NULL
        )
        """)

        # All event registrations: made on the site (/events/{id}/register) or,
        # for older ones, imported from the Microsoft Forms Excel (source='forms',
        # forms_id = the Forms "Id" column; see app/routers/registrations.py).
        c.execute("""
        CREATE TABLE IF NOT EXISTS event_signups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER,
            event_title TEXT,
            name TEXT,
            email TEXT,
            source TEXT NOT NULL DEFAULT 'site',
            forms_id INTEGER UNIQUE,
            created_at TEXT NOT NULL,
            created_ip TEXT
        )
        """)
        c.execute("CREATE INDEX IF NOT EXISTS idx_event_signups_event ON event_signups (event_id)")
        # One-time carry-over of rows synced before site registration existed.
        c.execute("""
        INSERT OR IGNORE INTO event_signups (event_id, event_title, name, email, source, forms_id, created_at)
        SELECT event_id, event_title, name, email, 'forms', response_id, COALESCE(NULLIF(submitted_at, ''), synced_at)
        FROM event_registrations
        """)
        c.execute("DELETE FROM event_registrations")

        c.execute("""
        CREATE TABLE IF NOT EXISTS book_club_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL DEFAULT ''
        )
        """)

        default_book_club_settings = {
            "title": "Book Club's Page",
            "subtitle": "Join library reading sessions, book discussions, and student-led conversations around fiction, non-fiction, academic reading, and ideas worth sharing.",
            "instagram_url": "",
            "email": "library@coventry.edu.kz",
            "contact_title": "Need More Information?",
            "contact_text": "For Book Club schedules, reading lists, registration details, or collaboration ideas, contact the library team.",
        }
        for key, value in default_book_club_settings.items():
            c.execute(
                "INSERT OR IGNORE INTO book_club_settings (key, value) VALUES (?, ?)",
                (key, value)
            )
