"""Which rows of ``photos`` a pass writes, a write of the value already there included."""


def log_writes(conn):
    """Record every UPDATE of a ``photos`` row from here on, on any connection."""
    conn.executescript("""CREATE TABLE written(path TEXT);
        CREATE TRIGGER log_write AFTER UPDATE ON photos BEGIN INSERT INTO written VALUES (NEW.path); END;""")


def take_writes(conn):
    """The written paths since the last call, sorted: one entry per write."""
    paths = [path for (path,) in conn.execute('SELECT path FROM written ORDER BY path')]
    conn.execute('DELETE FROM written')
    conn.commit()
    return paths
