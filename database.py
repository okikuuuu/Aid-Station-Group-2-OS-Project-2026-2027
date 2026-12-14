"""
Database Layer for Aid Station Resource Management
Uses SQLite with thread-safe connection pooling and transactions.
All state changes are persisted and audited.
"""

import sqlite3
import threading
import time
import uuid
import os

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aid_station.db")
db_lock = threading.Lock()

def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()

        # 1. Vault Table
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS vault (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            drinks INTEGER NOT NULL DEFAULT 200,
            snacks INTEGER NOT NULL DEFAULT 200,
            meds INTEGER NOT NULL DEFAULT 100,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)

        # Insert default vault if empty
        cursor.execute("SELECT COUNT(*) FROM vault WHERE id = 1")
        if cursor.fetchone()[0] == 0:
            cursor.execute("INSERT INTO vault (id, drinks, snacks, meds) VALUES (1, 200, 200, 100)")

        # 2. Stations Table
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS stations (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            drinks INTEGER NOT NULL DEFAULT 0,
            snacks INTEGER NOT NULL DEFAULT 0,
            meds INTEGER NOT NULL DEFAULT 0,
            thresh_drinks INTEGER NOT NULL DEFAULT 8,
            thresh_snacks INTEGER NOT NULL DEFAULT 6,
            thresh_meds INTEGER NOT NULL DEFAULT 4,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)

        # Insert default stations if empty
        default_stations = [
            ('A', 'Aid Station A', 40, 30, 15, 8, 6, 4),
            ('B', 'Aid Station B', 50, 40, 20, 10, 8, 5),
            ('C', 'Aid Station C', 40, 30, 15, 12, 8, 6),
        ]
        for st in default_stations:
            cursor.execute("SELECT COUNT(*) FROM stations WHERE id = ?", (st[0],))
            if cursor.fetchone()[0] == 0:
                cursor.execute("""
                INSERT INTO stations (id, name, drinks, snacks, meds, thresh_drinks, thresh_snacks, thresh_meds)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, st)

        # 3. Station Registrations (Join requests for Stations A, B, C)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS station_registrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id TEXT NOT NULL,
            operator_name TEXT NOT NULL,
            token TEXT UNIQUE NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING',
            requested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TIMESTAMP,
            reviewed_by TEXT
        )
        """)

        # 4. Restock Requests
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS restock_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id TEXT NOT NULL,
            item TEXT NOT NULL,
            requested_amount INTEGER NOT NULL,
            approved_amount INTEGER DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'PENDING',
            requested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            resolved_at TIMESTAMP,
            notes TEXT
        )
        """)

        # 5. Audit Transactions Log (Every action is logged permanently)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            station_id TEXT NOT NULL,
            item TEXT NOT NULL,
            change_amount INTEGER NOT NULL,
            balance_after INTEGER,
            action_type TEXT NOT NULL,
            performed_by TEXT NOT NULL,
            details TEXT
        )
        """)

        conn.commit()
        conn.close()

# --- Transactions Logging ---
def log_transaction(station_id, item, change_amount, balance_after, action_type, performed_by, details=""):
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("""
        INSERT INTO audit_transactions (station_id, item, change_amount, balance_after, action_type, performed_by, details)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (station_id, item, change_amount, balance_after, action_type, performed_by, details))
        conn.commit()
        conn.close()

def get_transactions(limit=150, station_id=None):
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        if station_id:
            cursor.execute("""
            SELECT * FROM audit_transactions WHERE station_id = ? ORDER BY id DESC LIMIT ?
            """, (station_id, limit))
        else:
            cursor.execute("""
            SELECT * FROM audit_transactions ORDER BY id DESC LIMIT ?
            """, (limit,))
        rows = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return rows

# --- Vault State Persistence ---
def update_vault_stock(drinks, snacks, meds):
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("""
        UPDATE vault SET drinks = ?, snacks = ?, meds = ?, updated_at = CURRENT_TIMESTAMP WHERE id = 1
        """, (drinks, snacks, meds))
        conn.commit()
        conn.close()

def get_vault_stock():
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT drinks, snacks, meds FROM vault WHERE id = 1")
        row = cursor.fetchone()
        conn.close()
        if row:
            return dict(row)
        return {"drinks": 200, "snacks": 200, "meds": 100}

# --- Station State Persistence ---
def update_station_stock(station_id, drinks, snacks, meds):
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("""
        UPDATE stations SET drinks = ?, snacks = ?, meds = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?
        """, (drinks, snacks, meds, station_id))
        conn.commit()
        conn.close()

def get_stations_stock():
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM stations")
        rows = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return {r["id"]: r for r in rows}

# --- Registration / Role Requests ---
def create_registration(station_id, operator_name):
    token = str(uuid.uuid4())
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("""
        INSERT INTO station_registrations (station_id, operator_name, token, status)
        VALUES (?, ?, ?, 'PENDING')
        """, (station_id, operator_name, token))
        reg_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return {"id": reg_id, "token": token, "status": "PENDING", "station_id": station_id, "operator_name": operator_name}

def get_registrations(status=None):
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        if status:
            cursor.execute("SELECT * FROM station_registrations WHERE status = ? ORDER BY id DESC", (status,))
        else:
            cursor.execute("SELECT * FROM station_registrations ORDER BY id DESC")
        rows = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return rows

def verify_token(token):
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM station_registrations WHERE token = ?", (token,))
        row = cursor.fetchone()
        conn.close()
        if row:
            return dict(row)
        return None

def update_registration_status(reg_id, new_status, reviewed_by="Station D"):
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("""
        UPDATE station_registrations
        SET status = ?, reviewed_at = CURRENT_TIMESTAMP, reviewed_by = ?
        WHERE id = ?
        """, (new_status, reviewed_by, reg_id))
        conn.commit()
        conn.close()

def delete_registration(reg_id):
    """Remove an operator registration so they can re-select a station."""
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT station_id, operator_name FROM station_registrations WHERE id = ?", (reg_id,))
        row = cursor.fetchone()
        if not row:
            conn.close()
            return None
        info = dict(row)
        cursor.execute("DELETE FROM station_registrations WHERE id = ?", (reg_id,))
        conn.commit()
        conn.close()
        return info

# --- Restock Requests ---
def create_restock_request(station_id, item, requested_amount):
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("""
        INSERT INTO restock_requests (station_id, item, requested_amount, status)
        VALUES (?, ?, ?, 'PENDING')
        """, (station_id, item, requested_amount))
        req_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return req_id

def get_restock_requests(status=None):
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        if status:
            cursor.execute("SELECT * FROM restock_requests WHERE status = ? ORDER BY id DESC", (status,))
        else:
            cursor.execute("SELECT * FROM restock_requests ORDER BY id DESC")
        rows = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return rows

def resolve_restock_request(req_id, status, approved_amount=0, notes=""):
    with db_lock:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("""
        UPDATE restock_requests
        SET status = ?, approved_amount = ?, resolved_at = CURRENT_TIMESTAMP, notes = ?
        WHERE id = ?
        """, (status, approved_amount, notes, req_id))
        conn.commit()
        conn.close()
