from pathlib import Path
import sqlite3

def connect(root,engine='duckdb'):
    root=Path(root)
    if engine=='duckdb':
        try: import duckdb
        except ImportError as exc: raise RuntimeError('Install duckdb; sqlite_test is an explicit test-only fallback') from exc
        conn=duckdb.connect(str(root/'analytics.duckdb'))
        conn.execute('SET threads=2')
        conn.execute("SET memory_limit='512MB'")
    elif engine=='sqlite_test':
        conn=sqlite3.connect(root/'analytics_test.sqlite',check_same_thread=False)
    else: raise ValueError('invalid analytical engine')
    for sql in Path(__file__).with_name('analytical_schema.sql').read_text(encoding='utf-8').split(';'):
        if sql.strip(): conn.execute(sql)
    conn.commit()
    return conn
