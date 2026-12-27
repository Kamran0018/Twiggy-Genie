"""SQLite concurrency and integrity configuration (WAL, busy timeout, foreign keys)."""

from django.db.backends.signals import connection_created


def _configure_sqlite_connection(sender, connection, **kwargs) -> None:
    if connection.vendor != 'sqlite':
        return
    with connection.cursor() as cursor:
        cursor.execute('PRAGMA foreign_keys = ON;')
        cursor.execute('PRAGMA busy_timeout = 20000;')
        # WAL mode improves concurrent read/write safety on file-backed SQLite databases;
        # in-memory databases silently keep 'memory' mode.
        try:
            cursor.execute('PRAGMA journal_mode = WAL;')
            cursor.execute('PRAGMA synchronous = NORMAL;')
        except Exception:
            pass


_connected = False


def install_sqlite_pragmas() -> None:
    global _connected
    if _connected:
        return
    connection_created.connect(_configure_sqlite_connection, dispatch_uid='twiggy_sqlite_pragmas')
    _connected = True
