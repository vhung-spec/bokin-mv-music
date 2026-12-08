"""Lưu trữ SQLite (data_dir/anhbia.db).

Một kết nối dùng chung + khóa (đủ cho công cụ nội bộ, ghi rất nhỏ). Các cột JSON được tự mã hóa khi ghi, giải mã khi
đọc. Mọi thao tác ghi commit ngay => tự động lưu. Bảng được tạo khi mở CSDL lần đầu.
"""
from __future__ import annotations

import json
import secrets
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

JSON_COLS = {
    "thumbnails": {"faces", "design", "hints", "versions", "youtube", "ai", "cutout", "backdrop", "preset"},
    "users": set(),
    "audit": {"detail"},
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS thumbnails (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  background TEXT,
  bg_width INTEGER,
  bg_height INTEGER,
  faces TEXT NOT NULL DEFAULT '[]',
  design TEXT,
  hints TEXT NOT NULL DEFAULT '{}',
  versions TEXT NOT NULL DEFAULT '[]',
  youtube TEXT NOT NULL DEFAULT '[]',
  ai TEXT NOT NULL DEFAULT '{}',
  cutout TEXT NOT NULL DEFAULT '{}',
  backdrop TEXT,
  rev INTEGER NOT NULL DEFAULT 0,
  deleted INTEGER NOT NULL DEFAULT 0,
  created_by TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_thumbnails_list ON thumbnails(deleted, updated_at);
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL, role TEXT NOT NULL,
  password_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, last_login TEXT
);
CREATE TABLE IF NOT EXISTS audit (
  id TEXT PRIMARY KEY, at TEXT NOT NULL, user_id TEXT, username TEXT, action TEXT NOT NULL,
  method TEXT, path TEXT, thumbnail_id TEXT, status INTEGER, detail TEXT
);
CREATE INDEX IF NOT EXISTS ix_audit_at ON audit(at);
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, created_at TEXT NOT NULL, expires_at INTEGER NOT NULL,
  last_seen TEXT, user_agent TEXT, ip TEXT
);
CREATE INDEX IF NOT EXISTS ix_sessions_user ON sessions(user_id);
"""
# cột thêm sau bản đầu: CSDL cũ được bổ sung khi mở (ALTER TABLE ... ADD COLUMN)
ADDED_COLUMNS = {"thumbnails": [("cutout", "TEXT NOT NULL DEFAULT '{}'"), ("backdrop", "TEXT"), ("deleted_at", "TEXT"),
                                ("deleted_by", "TEXT"),
                                # người sửa cuối (bản cũ: trống, KHÔNG lấy người tạo); mẫu của kênh lúc tạo (ảnh bìa chưa
                                # có thiết kế thì trình sửa dựng thiết kế đầu tiên theo mẫu này)
                                ("updated_by", "TEXT"), ("preset", "TEXT")]}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(5)}"


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.executescript(SCHEMA)
            for table, cols in ADDED_COLUMNS.items():
                have = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}
                for name, decl in cols:
                    if name not in have:
                        self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")

    @staticmethod
    def _decode(table: str, row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        d = dict(row)
        for c in JSON_COLS.get(table, ()):
            if isinstance(d.get(c), str):
                try:
                    d[c] = json.loads(d[c])
                except json.JSONDecodeError:
                    pass
        return d

    @staticmethod
    def _encode(table: str, values: dict) -> dict:
        out = {}
        for k, v in values.items():
            if k in JSON_COLS.get(table, ()) and v is not None and not isinstance(v, str):
                out[k] = json.dumps(v, ensure_ascii=False)
            elif isinstance(v, bool):
                out[k] = int(v)
            else:
                out[k] = v
        return out

    def execute(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        # đọc hết kết quả TRONG khóa: kết nối dùng chung giữa các luồng
        with self.lock:
            return self.conn.execute(sql, tuple(params)).fetchall()

    def insert(self, table: str, values: dict) -> dict:
        vals = self._encode(table, values)
        cols = ",".join(vals)
        qs = ",".join("?" for _ in vals)
        with self.lock:
            self.conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({qs})", tuple(vals.values()))
        return self.get(table, values["id"])  # type: ignore[return-value]

    def update(self, table: str, id_: str, values: dict) -> dict | None:
        if not values:
            return self.get(table, id_)
        vals = self._encode(table, values)
        sets = ",".join(f"{k}=?" for k in vals)
        with self.lock:
            self.conn.execute(f"UPDATE {table} SET {sets} WHERE id=?", (*vals.values(), id_))
        return self.get(table, id_)

    def get(self, table: str, id_: str) -> dict | None:
        with self.lock:
            row = self.conn.execute(f"SELECT * FROM {table} WHERE id=?", (id_,)).fetchone()
        return self._decode(table, row)

    def one(self, table: str, where: str, params: Iterable[Any] = ()) -> dict | None:
        with self.lock:
            row = self.conn.execute(f"SELECT * FROM {table} WHERE {where} LIMIT 1", tuple(params)).fetchone()
        return self._decode(table, row)

    def all(self, table: str, where: str = "1=1", params: Iterable[Any] = (), order: str = "") -> list[dict]:
        sql = f"SELECT * FROM {table} WHERE {where}" + (f" ORDER BY {order}" if order else "")
        with self.lock:
            rows = self.conn.execute(sql, tuple(params)).fetchall()
        return [self._decode(table, r) for r in rows]  # type: ignore[misc]

    def close(self) -> None:
        with self.lock:
            self.conn.close()


_db: Database | None = None


def _default_path() -> Path:
    from .config import get_settings
    return get_settings().data_dir / "anhbia.db"


def get_db() -> Database:
    global _db
    if _db is None:
        _db = Database(_default_path())
    return _db


def reset_db(path: Path | None = None) -> Database:
    """Mở lại CSDL (sau reset_settings — dùng trong test). Kết nối cũ được đóng."""
    global _db
    if _db is not None:
        _db.close()
    _db = Database(path or _default_path())
    return _db
