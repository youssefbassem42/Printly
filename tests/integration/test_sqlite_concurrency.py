import threading
import time
from pathlib import Path

from django.conf import settings
from django.db import connections
from django.db.backends.sqlite3.base import DatabaseWrapper


def test_sqlite_settings_timeout_and_pragmas_on_new_connection(tmp_path: Path) -> None:
    assert settings.DATABASES["default"]["OPTIONS"]["timeout"] == 20
    database = dict(connections.databases["default"])
    database["NAME"] = tmp_path / "concurrency.sqlite3"
    connection = DatabaseWrapper(database, alias="concurrency-test")
    connection.connect()
    try:
        with connection.cursor() as cursor:
            journal_mode = cursor.execute("PRAGMA journal_mode").fetchone()[0]
            synchronous = cursor.execute("PRAGMA synchronous").fetchone()[0]
            busy_timeout = cursor.execute("PRAGMA busy_timeout").fetchone()[0]
        assert str(journal_mode).lower() == "wal"
        assert synchronous == 1
        assert busy_timeout == 20000
    finally:
        connection.close()


def test_two_connections_can_write_concurrently(tmp_path: Path) -> None:
    database = dict(connections.databases["default"])
    database["NAME"] = tmp_path / "writers.sqlite3"
    first = DatabaseWrapper(database, alias="writer-one")
    first.connect()
    ready = threading.Event()
    errors: list[BaseException] = []

    def second_writer() -> None:
        second = DatabaseWrapper(database, alias="writer-two")
        second.connect()
        try:
            ready.set()
            with second.cursor() as cursor:
                cursor.execute("INSERT INTO writes (writer) VALUES ('second')")
        except BaseException as exc:  # pragma: no cover - assertion reports it
            errors.append(exc)
        finally:
            second.close()

    try:
        with first.cursor() as cursor:
            cursor.execute("CREATE TABLE writes (id INTEGER PRIMARY KEY, writer TEXT)")
        with first.cursor() as cursor:
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute("INSERT INTO writes (writer) VALUES ('first')")
        thread = threading.Thread(target=second_writer)
        thread.start()
        assert ready.wait(timeout=2)
        time.sleep(0.15)
        with first.cursor() as cursor:
            cursor.execute("COMMIT")
        thread.join(timeout=5)
        assert not thread.is_alive()
        assert errors == []
        with first.cursor() as cursor:
            rows = cursor.execute("SELECT writer FROM writes ORDER BY id").fetchall()
        assert rows == [("first",), ("second",)]
    finally:
        first.close()
