"""SQLite database management, schema setup, and Helmet demo seeding."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from helmet_ils.config import DEFAULT_BRANCHES
from helmet_ils.models import hash_pin


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS branches (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    opening_hours TEXT NOT NULL DEFAULT '08:00-20:00'
);

CREATE TABLE IF NOT EXISTS notices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'info',
    city TEXT NOT NULL DEFAULT 'All',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collections (
    slug TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    curator_city TEXT NOT NULL,
    rights_statement TEXT NOT NULL DEFAULT 'Public / Free to Use and Reuse',
    featured INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS titles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_sierra_id TEXT UNIQUE,
    title TEXT NOT NULL,
    creator TEXT NOT NULL,
    format_scope TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'fi',
    publication_year INTEGER,
    isbn_issn TEXT,
    subjects_json TEXT NOT NULL DEFAULT '[]',
    summary TEXT NOT NULL DEFAULT '',
    collection_slug TEXT REFERENCES collections(slug) ON DELETE SET NULL,
    digital_url TEXT DEFAULT '',
    iiif_manifest_url TEXT DEFAULT '',
    rights_statement TEXT NOT NULL DEFAULT 'In Copyright - Educational Use',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_sierra_id TEXT UNIQUE,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    barcode TEXT NOT NULL UNIQUE,
    owning_branch TEXT NOT NULL REFERENCES branches(code),
    current_branch TEXT NOT NULL REFERENCES branches(code),
    shelf_location TEXT NOT NULL DEFAULT 'General Stacks',
    status TEXT NOT NULL DEFAULT 'available',
    is_reference_only INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS serial_issues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    issn TEXT NOT NULL,
    volume TEXT NOT NULL,
    issue_number TEXT NOT NULL,
    published_date TEXT NOT NULL,
    branch_code TEXT NOT NULL REFERENCES branches(code),
    received_at TEXT NOT NULL,
    loanable INTEGER NOT NULL DEFAULT 1,
    UNIQUE(title_id, volume, issue_number, branch_code)
);

CREATE TABLE IF NOT EXISTS patrons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_sierra_id TEXT UNIQUE,
    card_number TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL,
    municipality TEXT NOT NULL,
    home_branch TEXT NOT NULL REFERENCES branches(code),
    category TEXT NOT NULL DEFAULT 'adult',
    status TEXT NOT NULL DEFAULT 'active',
    gdpr_consent INTEGER NOT NULL DEFAULT 1,
    fines_eur REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS loans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    patron_id INTEGER NOT NULL REFERENCES patrons(id) ON DELETE CASCADE,
    checkout_branch TEXT NOT NULL REFERENCES branches(code),
    checked_out_at TEXT NOT NULL,
    due_at TEXT NOT NULL,
    returned_at TEXT,
    return_branch TEXT REFERENCES branches(code),
    renewal_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    patron_id INTEGER NOT NULL REFERENCES patrons(id) ON DELETE CASCADE,
    pickup_branch TEXT NOT NULL REFERENCES branches(code),
    status TEXT NOT NULL DEFAULT 'queued',
    assigned_item_id INTEGER REFERENCES items(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT
);

CREATE TABLE IF NOT EXISTS vendors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    country TEXT NOT NULL DEFAULT 'FI',
    contact_email TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS budget_funds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    city TEXT NOT NULL,
    fiscal_year INTEGER NOT NULL,
    allocated_eur REAL NOT NULL,
    spent_eur REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_number TEXT NOT NULL UNIQUE,
    vendor_id INTEGER NOT NULL REFERENCES vendors(id),
    fund_id INTEGER NOT NULL REFERENCES budget_funds(id),
    status TEXT NOT NULL DEFAULT 'ordered',
    created_at TEXT NOT NULL,
    received_at TEXT
);

CREATE TABLE IF NOT EXISTS purchase_order_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_id INTEGER NOT NULL REFERENCES purchase_orders(id) ON DELETE CASCADE,
    title_name TEXT NOT NULL,
    creator TEXT NOT NULL,
    format_scope TEXT NOT NULL,
    isbn_issn TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT 'fi',
    target_branch TEXT NOT NULL REFERENCES branches(code),
    quantity INTEGER NOT NULL,
    unit_price_eur REAL NOT NULL,
    received_quantity INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS reference_tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patron_name TEXT NOT NULL,
    patron_email TEXT NOT NULL,
    city TEXT NOT NULL,
    topic TEXT NOT NULL,
    question TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    librarian_reply TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS migration_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_system TEXT NOT NULL,
    dry_run INTEGER NOT NULL,
    summary_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reading_lists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patron_id INTEGER NOT NULL REFERENCES patrons(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(patron_id, name)
);

CREATE TABLE IF NOT EXISTS reading_list_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    list_id INTEGER NOT NULL REFERENCES reading_lists(id) ON DELETE CASCADE,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    notes TEXT NOT NULL DEFAULT '',
    added_at TEXT NOT NULL,
    UNIQUE(list_id, title_id)
);

CREATE TABLE IF NOT EXISTS saved_searches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patron_id INTEGER NOT NULL REFERENCES patrons(id) ON DELETE CASCADE,
    query TEXT NOT NULL DEFAULT '',
    search_type TEXT NOT NULL DEFAULT 'allfields',
    format_scope TEXT NOT NULL DEFAULT 'everything',
    fa_param TEXT NOT NULL DEFAULT '',
    alert_schedule TEXT NOT NULL DEFAULT 'none',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS item_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    patron_name TEXT NOT NULL,
    rating INTEGER,
    comment TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    branch_code TEXT NOT NULL REFERENCES branches(code),
    city TEXT NOT NULL,
    event_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS acquisition_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    requester_name TEXT NOT NULL,
    requester_email TEXT NOT NULL,
    title_name TEXT NOT NULL,
    creator TEXT NOT NULL,
    format_scope TEXT NOT NULL DEFAULT 'books',
    isbn_issn TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'submitted',
    created_at TEXT NOT NULL
);
"""


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Database:
    """Thread-safe SQLite database wrapper for the Helmet ILS."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def _raw_connect(self) -> sqlite3.Connection:
        """Create a configured SQLite connection."""
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Provide a SQLite connection that always closes cleanly on exit."""
        conn = self._raw_connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Provide an atomic transaction context."""
        conn = self._raw_connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        """Create schema, apply non-destructive column migrations, and seed branches."""
        with self.transaction() as conn:
            conn.executescript(SCHEMA_SQL)
            self._ensure_column(conn, "titles", "department", "TEXT NOT NULL DEFAULT 'Adults'")
            self._ensure_column(conn, "titles", "genre", "TEXT NOT NULL DEFAULT 'General'")
            self._ensure_column(conn, "titles", "shelfmark", "TEXT NOT NULL DEFAULT '000'")
            self._ensure_column(conn, "patrons", "pin_hash", "TEXT NOT NULL DEFAULT ''")
            for branch in DEFAULT_BRANCHES:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO branches (code, name, city)
                    VALUES (?, ?, ?)
                    """,
                    (branch["code"], branch["name"], branch["city"]),
                )

    @staticmethod
    def _ensure_column(
        conn: sqlite3.Connection, table: str, column: str, definition: str
    ) -> None:
        cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def seed_demo_data(self) -> dict[str, int]:
        """Populate realistic Helmet Consortium & loc.gov-inspired demo data idempotently."""
        now = utc_now_iso()
        with self.transaction() as conn:
            existing = conn.execute("SELECT COUNT(*) FROM titles").fetchone()[0]
            if existing > 0:
                return {"seeded": 0}

            conn.execute(
                """
                INSERT INTO notices (title, message, severity, city, active, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (
                    "Holiday Operating Hours (Dec 2026 – Jan 2027)",
                    "Oodi, Iso Omena, Tikkurila, and Kauniainen libraries operate self-service hours on public holidays. Sierra ILS migration cutover scheduled smoothly.",
                    "notice",
                    "All",
                    now,
                ),
            )

            collections = [
                (
                    "nordic-architecture-digital",
                    "Nordic Civic Architecture & Urban Design",
                    "Digitized blueprints, architectural photography, and Oodi/Espoo civic studies free to use and reuse.",
                    "Helsinki",
                    "Public Domain / CC0",
                    1,
                ),
                (
                    "helsinki-maritime-maps",
                    "Baltic & Helsinki Historical Maps",
                    "High-resolution cartographic scans of Helsinki archipelago and Uusimaa coastal charts.",
                    "Helsinki",
                    "Free to Use and Reuse",
                    1,
                ),
                (
                    "finnish-literary-heritage",
                    "Finnish & Swedish Literary Heritage",
                    "Curated bilingual novels, Kalevala editions, and manuscripts across Helmet libraries.",
                    "Espoo",
                    "Educational & Cultural Heritage",
                    1,
                ),
            ]
            for col in collections:
                conn.execute(
                    """
                    INSERT INTO collections (slug, title, description, curator_city, rights_statement, featured)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    col,
                )

            titles_data = [
                (
                    "b100001",
                    "Oodi: Architecture of an Open Civic Space",
                    "Aalto, Tuomas",
                    "books",
                    "en",
                    2024,
                    "978-952-00-0001-1",
                    ["Architecture", "Helsinki", "Public Libraries", "Nordic Design"],
                    "Comprehensive monograph on Helsinki Central Library Oodi and modern Finnish civic architecture.",
                    "nordic-architecture-digital",
                    "/digital/oodi-architecture.pdf",
                    "/iiif/b100001/manifest.json",
                    "Free to Use and Reuse",
                ),
                (
                    "b100002",
                    "Tuntematon sotilas (The Unknown Soldier)",
                    "Linna, Väinö",
                    "books",
                    "fi",
                    1954,
                    "978-951-0-00002-2",
                    ["Finnish Literature", "Classics", "History"],
                    "Landmark Finnish war novel held across Helsinki, Espoo, Vantaa, and Kauniainen collections.",
                    "finnish-literary-heritage",
                    "",
                    "",
                    "In Copyright",
                ),
                (
                    "b100003",
                    "Helsinki Archipelago Maritime Atlas 1890–1935",
                    "National Land Survey Archive",
                    "maps",
                    "sv",
                    1935,
                    "MAP-HEL-1935",
                    ["Maps", "Helsinki", "Baltic Sea", "Cartography"],
                    "Digitized nautical and coastal maps of Helsinki and Espoo islands with IIIF deep zoom.",
                    "helsinki-maritime-maps",
                    "/digital/helsinki-atlas-1935.tif",
                    "/iiif/b100003/manifest.json",
                    "Free to Use and Reuse",
                ),
                (
                    "b100004",
                    "Helsingin Sanomat Cultural Quarterly",
                    "Sanoma Media Finland",
                    "periodicals",
                    "fi",
                    2026,
                    "0355-2047",
                    ["Periodicals", "Culture", "Finland", "Current Affairs"],
                    "Periodical series covering Finnish arts, literature, and municipal cultural policy.",
                    None,
                    "",
                    "",
                    "Subscription Access",
                ),
                (
                    "b100005",
                    "Sibelius: Finlandia & Symphonic Manuscripts",
                    "Sibelius, Jean",
                    "notated-music",
                    "other",
                    1900,
                    "ISMN-979-0-55001-001",
                    ["Music", "Scores", "Finlandia", "Classical"],
                    "Critical edition orchestral score and digitized manuscript sketches.",
                    "finnish-literary-heritage",
                    "/digital/finlandia-score.pdf",
                    "/iiif/b100005/manifest.json",
                    "Public Domain",
                ),
                (
                    "b100006",
                    "Vantaa Urban Aviation & Rail History (Oral Archive)",
                    "Vantaa City Museum",
                    "audio",
                    "fi",
                    2022,
                    "AUDIO-VAN-2022",
                    ["Oral History", "Vantaa", "Aviation", "Audio"],
                    "Digitized oral history recordings and full transcripts from Tikkurila and Helsinki-Vantaa pioneers.",
                    None,
                    "/digital/vantaa-oral-history.mp3",
                    "",
                    "Free to Use and Reuse",
                ),
            ]
            title_ids: list[int] = []
            for t in titles_data:
                cur = conn.execute(
                    """
                    INSERT INTO titles (
                        external_sierra_id, title, creator, format_scope, language,
                        publication_year, isbn_issn, subjects_json, summary,
                        collection_slug, digital_url, iiif_manifest_url,
                        rights_statement, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        t[0], t[1], t[2], t[3], t[4], t[5], t[6],
                        json.dumps(t[7]), t[8], t[9], t[10], t[11], t[12], now,
                    ),
                )
                title_ids.append(int(cur.lastrowid))

            items_data = [
                ("i100001", title_ids[0], "HEL-000101", "HEL-OODI", "HEL-OODI", "3F Architecture", "available", 0),
                ("i100002", title_ids[0], "ESP-000102", "ESP-OMENA", "ESP-OMENA", "Art & Design", "available", 0),
                ("i100003", title_ids[1], "HEL-000201", "HEL-PASILA", "HEL-PASILA", "Fiction FI", "available", 0),
                ("i100004", title_ids[1], "VAN-000202", "VAN-TIKK", "VAN-TIKK", "Classics", "available", 0),
                ("i100005", title_ids[2], "HEL-000301", "HEL-OODI", "HEL-OODI", "Map Vault", "available", 1),
                ("i100006", title_ids[3], "KAU-000401", "KAU-MAIN", "KAU-MAIN", "Magazines Rack", "available", 0),
                ("i100007", title_ids[4], "ESP-000501", "ESP-SELLO", "ESP-SELLO", "Music Room", "available", 0),
                ("i100008", title_ids[5], "VAN-000601", "VAN-MYYR", "VAN-MYYR", "Media Archive", "available", 0),
            ]
            for item in items_data:
                conn.execute(
                    """
                    INSERT INTO items (
                        external_sierra_id, title_id, barcode, owning_branch,
                        current_branch, shelf_location, status, is_reference_only, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*item, now),
                )

            conn.execute(
                """
                INSERT INTO serial_issues (
                    title_id, issn, volume, issue_number, published_date,
                    branch_code, received_at, loanable
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (title_ids[3], "0355-2047", "Vol. 42", "No. 4", "2026-12-01", "KAU-MAIN", now, 1),
            )

            default_pin_hash = hash_pin("1234")
            patrons_data = [
                ("p100001", "HELMET-1001", "Aino Virtanen", "aino.virtanen@example.fi", "Helsinki", "HEL-OODI", "adult", "active"),
                ("p100002", "HELMET-1002", "Mikko Korhonen", "mikko.korhonen@example.fi", "Espoo", "ESP-OMENA", "researcher", "active"),
                ("p100003", "HELMET-1003", "Sofia Lindqvist", "sofia.lindqvist@example.fi", "Kauniainen", "KAU-MAIN", "adult", "active"),
            ]
            for p in patrons_data:
                conn.execute(
                    """
                    INSERT INTO patrons (
                        external_sierra_id, card_number, full_name, email,
                        municipality, home_branch, category, status, gdpr_consent, fines_eur, pin_hash, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 0.0, ?, ?)
                    """,
                    (*p, default_pin_hash, now),
                )

            conn.execute(
                "UPDATE titles SET department = 'Adults', genre = 'Architecture', shelfmark = '72.03' WHERE id = ?",
                (title_ids[0],),
            )
            conn.execute(
                "UPDATE titles SET department = 'Adults', genre = 'Fiction', shelfmark = '84.2' WHERE id = ?",
                (title_ids[1],),
            )
            conn.execute(
                "UPDATE titles SET department = 'Archives', genre = 'Cartography', shelfmark = '42.02' WHERE id = ?",
                (title_ids[2],),
            )
            conn.execute(
                "UPDATE titles SET department = 'Adults', genre = 'Periodicals', shelfmark = '05' WHERE id = ?",
                (title_ids[3],),
            )
            conn.execute(
                "UPDATE titles SET department = 'Music & Media', genre = 'Orchestral Score', shelfmark = '78.71' WHERE id = ?",
                (title_ids[4],),
            )
            conn.execute(
                "UPDATE titles SET department = 'Archives', genre = 'Oral History', shelfmark = '92.8' WHERE id = ?",
                (title_ids[5],),
            )

            conn.execute(
                """
                INSERT INTO reading_lists (patron_id, name, description, created_at)
                VALUES (1, 'Helsinki Architecture Reading List', 'Saved Oodi & civic design works', ?)
                """,
                (now,),
            )
            conn.execute(
                """
                INSERT INTO reading_list_items (list_id, title_id, notes, added_at)
                VALUES (1, ?, 'Must read before visiting Oodi 3F', ?)
                """,
                (title_ids[0], now),
            )
            conn.execute(
                """
                INSERT INTO item_feedback (title_id, patron_name, rating, comment, created_at)
                VALUES (?, 'Aino Virtanen', 5, 'Essential guide to Helsinki civic library design.', ?)
                """,
                (title_ids[0], now),
            )
            events_data = [
                ("Oodi Makerspace Open Workshop", "Training and courses", "HEL-OODI", "Helsinki", "2026-12-28", "14:00", "3D printing and vinyl cutter intro for Helmet card holders."),
                ("Finnish & English Language Café", "Language Cafés and discussion groups", "ESP-OMENA", "Espoo", "2026-12-29", "17:30", "Relaxed bilingual conversation table at Iso Omena."),
                ("Children's Winter Story Hour", "Story hours", "VAN-TIKK", "Vantaa", "2026-12-30", "10:30", "Picture books and songs for ages 3–6."),
                ("Nordic Chamber Music Evening", "Music", "KAU-MAIN", "Kauniainen", "2027-01-04", "18:00", "Live performance featuring Sibelius manuscript excerpts."),
            ]
            for ev in events_data:
                conn.execute(
                    """
                    INSERT INTO events (title, category, branch_code, city, event_date, start_time, description)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    ev,
                )

            conn.execute(
                "INSERT INTO vendors (name, country, contact_email) VALUES (?, ?, ?)",
                ("Kirjavälitys Oy", "FI", "orders@kirjavalitys.example.fi"),
            )
            conn.execute(
                "INSERT INTO budget_funds (code, city, fiscal_year, allocated_eur, spent_eur) VALUES (?, ?, 2026, 450000.0, 12500.0)",
                ("HEL-2026-GEN", "Helsinki"),
            )
            conn.execute(
                "INSERT INTO budget_funds (code, city, fiscal_year, allocated_eur, spent_eur) VALUES (?, ?, 2026, 220000.0, 4800.0)",
                ("ESP-2026-GEN", "Espoo"),
            )

            conn.execute(
                """
                INSERT INTO reference_tickets (
                    patron_name, patron_email, city, topic, question, status, librarian_reply, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "Mikko Korhonen",
                    "mikko.korhonen@example.fi",
                    "Espoo",
                    "Historical Maps",
                    "Are the 1935 Helsinki Archipelago maps available as IIIF manifests for thesis citation?",
                    "answered",
                    "Yes — item #3 includes a CC0 / Free to Use IIIF manifest endpoint at /iiif/b100003/manifest.json.",
                    now,
                ),
            )

            return {"seeded": len(title_ids)}
