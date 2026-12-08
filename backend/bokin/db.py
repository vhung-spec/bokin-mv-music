"""Lưu trữ SQLite cho BOKIN MV Studio.

Một kết nối dùng chung + khóa (đủ cho công cụ nội bộ, ghi rất nhỏ). Các cột
JSON được tự giải mã khi đọc. Mọi thao tác ghi đều commit ngay => tự động lưu.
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
    "projects": {"brief", "audio", "lyrics", "story", "bible", "settings"},
    "scenes": {"data"},
    "images": {"refs", "params"},
    "clips": {"motion", "params"},
    "refs": set(),
    "jobs": {"request", "result"},
    "exports": {"report", "snapshot"},
    "comments": {"context"},
    "reviews": {"snapshot", "summary"},
    "assignments": {"source", "ticket", "history"},
    "tool_presets": {"data"},
    "cost_entries": {"clip_ids"},
    "thumbnails": {"faces", "design", "hints", "versions", "youtube", "ai"},  # bảng tạo ở thumbnails.ensure_schema()
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  brief TEXT NOT NULL DEFAULT '{}',
  audio TEXT,
  lyrics TEXT NOT NULL DEFAULT '{}',
  story TEXT NOT NULL DEFAULT '{}',
  bible TEXT NOT NULL DEFAULT '{}',
  settings TEXT NOT NULL DEFAULT '{}',
  archived INTEGER NOT NULL DEFAULT 0,
  rev INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scenes (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  position INTEGER NOT NULL,
  start REAL NOT NULL DEFAULT 0,
  end REAL NOT NULL DEFAULT 0,
  label TEXT NOT NULL DEFAULT '',
  data TEXT NOT NULL DEFAULT '{}',
  approved_image_id TEXT,
  approved_clip_id TEXT,
  image_locked INTEGER NOT NULL DEFAULT 0,
  deleted INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_scenes_project ON scenes(project_id, deleted, position);
CREATE TABLE IF NOT EXISTS images (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  scene_id TEXT,
  version INTEGER NOT NULL,
  path TEXT NOT NULL,
  width INTEGER, height INTEGER,
  source TEXT NOT NULL,
  provider TEXT, model TEXT,
  prompt TEXT, negative_prompt TEXT,
  seed INTEGER,
  refs TEXT NOT NULL DEFAULT '[]',
  params TEXT NOT NULL DEFAULT '{}',
  cost REAL,
  job_id TEXT,
  note TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_images_scene ON images(scene_id);
CREATE TABLE IF NOT EXISTS clips (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  scene_id TEXT NOT NULL,
  image_id TEXT,
  version INTEGER NOT NULL,
  path TEXT NOT NULL,
  duration REAL, width INTEGER, height INTEGER, fps REAL,
  has_audio INTEGER NOT NULL DEFAULT 0,
  source TEXT NOT NULL,
  provider TEXT, model TEXT,
  motion_prompt TEXT,
  motion TEXT NOT NULL DEFAULT '{}',
  seed INTEGER,
  params TEXT NOT NULL DEFAULT '{}',
  cost REAL,
  job_id TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_clips_scene ON clips(scene_id);
CREATE TABLE IF NOT EXISTS refs (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  entity_type TEXT NOT NULL,
  entity_key TEXT NOT NULL,
  label TEXT,
  path TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  project_id TEXT,
  scene_id TEXT,
  kind TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL,
  provider TEXT,
  provider_job_id TEXT,
  paid INTEGER NOT NULL DEFAULT 0,
  request TEXT NOT NULL DEFAULT '{}',
  result TEXT,
  error TEXT,
  message TEXT,
  progress REAL NOT NULL DEFAULT 0,
  cost_estimate REAL,
  cost_actual REAL,
  attempts INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  submitted_at TEXT,
  finished_at TEXT,
  lease_token TEXT,
  lease_until REAL,
  worker_id TEXT,
  claimed_at TEXT,
  cancel_requested INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_jobs_project ON jobs(project_id, status);
CREATE TABLE IF NOT EXISTS exports (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  path TEXT,
  status TEXT NOT NULL,
  report TEXT,
  snapshot TEXT,
  job_id TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS comments (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, scene_id TEXT, t REAL, text TEXT NOT NULL,
  user_id TEXT, username TEXT, status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL,
  resolved_by TEXT, resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_comments_project ON comments(project_id, created_at);
-- 1.4: quyết định duyệt toàn bài (gắn với ảnh + điểm cắt + nhạc đã xem)
CREATE TABLE IF NOT EXISTS reviews (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  decision TEXT NOT NULL,
  user_id TEXT,
  username TEXT,
  note TEXT,
  snapshot TEXT,
  summary TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_reviews_project ON reviews(project_id, created_at);
-- 1.4: giao cảnh / nhận clip / trả sửa — mỗi dòng là một lượt, lưu nguồn (ảnh, mốc, nhạc, chỉ dẫn) tại lúc giao
CREATE TABLE IF NOT EXISTS assignments (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  scene_id TEXT NOT NULL,
  round INTEGER NOT NULL,
  code TEXT NOT NULL,
  take INTEGER,
  status TEXT NOT NULL,
  kind TEXT,
  assignee_id TEXT,
  assignee TEXT,
  due TEXT,
  tool TEXT,
  source TEXT,
  ticket TEXT,
  clip_id TEXT,
  parent_id TEXT,
  batch_id TEXT,
  return_reason TEXT,
  return_note TEXT,
  return_t REAL,
  rev INTEGER NOT NULL DEFAULT 1,
  history TEXT,
  created_by TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  submitted_at TEXT,
  submitted_by TEXT,
  reviewed_at TEXT,
  reviewed_by TEXT
);
CREATE INDEX IF NOT EXISTS ix_assign_scene ON assignments(project_id, scene_id, round);
CREATE INDEX IF NOT EXISTS ix_assign_code ON assignments(code);
CREATE TABLE IF NOT EXISTS tool_presets (
  id TEXT PRIMARY KEY, tool TEXT NOT NULL, name TEXT NOT NULL, data TEXT, updated_at TEXT, updated_by TEXT
);
CREATE TABLE IF NOT EXISTS cost_entries (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, batch_key TEXT NOT NULL UNIQUE, tool TEXT NOT NULL,
  takes INTEGER NOT NULL DEFAULT 0, credits REAL, amount REAL, currency TEXT, unit_price REAL, invoice TEXT,
  clip_ids TEXT, note TEXT, created_by TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_cost_project ON cost_entries(project_id);
"""

# Cột thêm sau (CSDL cũ được nâng cấp lúc khởi động bằng ALTER TABLE ... ADD COLUMN).
# Hàng đợi nhiều tiến trình: worker nhận job bằng "thẻ thuê" (lease_token) có hạn (lease_until, giây epoch),
# worker_id = máy-pid của worker đang giữ, claimed_at = lúc nhận; cancel_requested = người dùng bấm hủy
# (đọc được từ mọi tiến trình, không chỉ tiến trình web).
MIGRATIONS: dict[str, dict[str, str]] = {
    "jobs": {
        "lease_token": "TEXT",
        "lease_until": "REAL",
        "worker_id": "TEXT",
        "claimed_at": "TEXT",
        "cancel_requested": "INTEGER NOT NULL DEFAULT 0",
    },
    # 1.4: ghi chú "Cần sửa" khi duyệt toàn bài — loại, nhóm lỗi, ngữ cảnh lúc ghi (ảnh/clip/điểm cắt)
    "comments": {
        "kind": "TEXT NOT NULL DEFAULT 'note'",
        "tag": "TEXT",
        "context": "TEXT",
        "resolved_note": "TEXT",
    },
}
POST_MIGRATION_SQL = """
CREATE INDEX IF NOT EXISTS ix_jobs_status_lease ON jobs(status, lease_until);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(5)}"


class Result:
    """Kết quả câu lệnh đã đọc xong (an toàn khi dùng chung kết nối giữa nhiều luồng)."""

    def __init__(self, cur: sqlite3.Cursor):
        self.rows = cur.fetchall() if cur.description else []
        self.rowcount = cur.rowcount
        self.lastrowid = cur.lastrowid

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return list(self.rows)

    def __iter__(self):
        return iter(self.rows)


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
            self.conn.execute("PRAGMA foreign_keys=OFF")
            self.conn.executescript(SCHEMA)
            self._migrate()

    def _migrate(self) -> None:
        """Thêm cột còn thiếu vào CSDL cũ. Nhiều tiến trình cùng khởi động: bỏ qua lỗi "duplicate column"."""
        for table, cols in MIGRATIONS.items():
            have = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})").fetchall()}
            for name, decl in cols.items():
                if name in have:
                    continue
                try:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
                except sqlite3.OperationalError as e:
                    if "duplicate column" not in str(e).lower():
                        raise
        self.conn.executescript(POST_MIGRATION_SQL)

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _decode(table: str, row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        d = dict(row)
        for c in JSON_COLS.get(table, ()):
            if c in d and isinstance(d[c], str):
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

    def execute(self, sql: str, params: Iterable[Any] = ()) -> "Result":
        # đọc hết kết quả TRONG khóa: kết nối dùng chung giữa các luồng tác vụ, đọc ngoài khóa có thể
        # lẫn với câu lệnh của luồng khác
        with self.lock:
            return Result(self.conn.execute(sql, tuple(params)))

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

    def delete(self, table: str, id_: str) -> None:
        with self.lock:
            self.conn.execute(f"DELETE FROM {table} WHERE id=?", (id_,))

    def transaction(self):
        return _Tx(self)


class _Tx:
    def __init__(self, db: Database):
        self.db = db

    def __enter__(self):
        self.db.lock.acquire()
        self.db.conn.execute("BEGIN IMMEDIATE")
        return self.db

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self.db.conn.execute("COMMIT")
            else:
                self.db.conn.execute("ROLLBACK")
        finally:
            self.db.lock.release()
        return False


_db: Database | None = None


def get_db() -> Database:
    global _db
    if _db is None:
        from .config import get_settings
        _db = Database(get_settings().data_dir / "bokin.db")
    return _db


def reset_db(path: Path | None = None) -> Database:
    global _db
    if path is None:
        from .config import get_settings
        path = get_settings().data_dir / "bokin.db"
    _db = Database(path)
    return _db
