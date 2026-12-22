"""Serialize a single writer's PostgreSQL operations off the asyncio event loop."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager


async def run(db, func, *args):
    if isinstance(db, Postgres):
        return await asyncio.get_running_loop().run_in_executor(db.worker, db.call, func, args)
    return func(*args)


@contextmanager
def transaction(db):
    if isinstance(db, Postgres):
        with db.conn.transaction():
            yield
    else:
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield


class DatabaseUnavailable(Exception):
    pass


class Postgres:
    """One connection per primary. Each submitted operation owns its transaction."""
    def __init__(self, url):
        import psycopg
        self.driver = psycopg
        self.url = url
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="postgres")
        self.conn = self.connect()

    def connect(self):
        from psycopg.rows import dict_row
        from psycopg.conninfo import conninfo_to_dict
        config = conninfo_to_dict(self.url)
        host = config.get("host", "")
        if host and not host.startswith("/") and host not in ("127.0.0.1","localhost","::1"):
            config["sslmode"] = "verify-full"
            config.setdefault("sslrootcert","system")
        config.setdefault("connect_timeout", 8)
        return self.driver.connect(**config, autocommit=True, row_factory=dict_row, prepare_threshold=None)

    def call(self, func, args):
        try:
            if self.conn.closed:
                self.conn = self.connect()
            return func(*args)
        except self.driver.OperationalError:
            # A disconnected commit may have succeeded. Never blindly repeat a write.
            self.conn.close()
            raise DatabaseUnavailable("Postgres connection interrupted") from None

    def execute(self, sql, args=()):
        # Shared queries use positional placeholders and contain no literal question marks.
        return self.conn.execute(sql.replace('?', '%s'), args or None)

    def close(self):
        self.worker.shutdown(wait=True)
        self.conn.close()
