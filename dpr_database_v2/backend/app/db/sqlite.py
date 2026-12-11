import sqlite3
from pathlib import Path

def connect(path):
    conn=sqlite3.connect(path,check_same_thread=False,timeout=15)
    conn.row_factory=sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('PRAGMA journal_mode=WAL')
    conn.executescript(Path(__file__).with_name('schema.sql').read_text(encoding='utf-8'))
    conn.commit()
    return conn
