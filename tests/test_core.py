import os
import sqlite3

os.environ.setdefault("EL_ADMIN_PASSWORD", "test-password-not-for-production")
os.environ.setdefault("EL_APP_SECRET", "test-secret-at-least-32-characters-long")

from easylearn.main import capacity, expire_idle_sessions


def test_capacity_uses_host_reserve_and_vm_ram():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)")
    con.executemany("INSERT INTO settings VALUES(?,?)", [
        ("reserve_mb", "4096"),
        ("vm_ram_mb", "4096"),
    ])
    con.execute("CREATE TABLE sessions(id TEXT, node_id TEXT, status TEXT, ram_mb INTEGER)")
    node = {"id": "node-a", "total_mb": 16 * 1024}
    assert capacity(con, node) == 3
    con.execute("INSERT INTO sessions VALUES('s1','node-a','running',4096)")
    assert capacity(con, node) == 2
    con.execute("INSERT INTO sessions VALUES('s2','node-a','requested',4096)")
    assert capacity(con, node) == 1
    con.execute("INSERT INTO sessions VALUES('s3','node-a','stopping',4096)")
    assert capacity(con, node) == 0


def test_capacity_respects_custom_ram_per_session():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)")
    con.executemany("INSERT INTO settings VALUES(?,?)", [("reserve_mb", "4096"), ("vm_ram_mb", "4096")])
    con.execute("CREATE TABLE sessions(id TEXT, node_id TEXT, status TEXT, ram_mb INTEGER)")
    node = {"id": "node-a", "total_mb": 16 * 1024}
    assert capacity(con, node, 8192) == 1
    con.execute("INSERT INTO sessions VALUES('large','node-a','running',8192)")
    assert capacity(con, node, 4096) == 1
    assert capacity(con, node, 8192) == 0


def test_idle_session_is_marked_for_stop_after_ten_minutes(monkeypatch):
    import easylearn.main as main
    now = 2_000_000_000
    monkeypatch.setattr(main, "ts", lambda: now)
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE sessions(status TEXT, last_active INTEGER)")
    con.execute("INSERT INTO sessions VALUES('running', ?)", (now - main.IDLE_SECONDS - 1,))
    con.execute("INSERT INTO sessions VALUES('running', ?)", (now - main.IDLE_SECONDS + 1,))
    expire_idle_sessions(con)
    rows = con.execute("SELECT status FROM sessions ORDER BY last_active").fetchall()
    assert rows == [("stopping",), ("running",)]
