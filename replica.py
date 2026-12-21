"""Optional read-only WebSocket process on the same machine as the primary."""
import asyncio
import os
import sqlite3
from pathlib import Path

from aiohttp import web
from hub import Hub
from server import headers, errors
from store import Store
from stream import follow


class ReadStore(Store):
    def __init__(self, path):
        self.db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)
        self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA query_only=ON')


def application(path,url):
    app=web.Application(middlewares=[errors])
    hub=Hub(ReadStore(path))
    hub.ready=False

    async def listener(app):
        task=asyncio.create_task(follow(hub,url))
        yield
        task.cancel()
        await asyncio.gather(task,return_exceptions=True)
        hub.store.db.close()

    async def health(req):
        status='ok' if hub.ready else 'waiting'
        return web.json_response({'status':status},status=200 if hub.ready else 503)

    app.cleanup_ctx.append(listener)
    app.on_shutdown.append(hub.shutdown)
    app.on_response_prepare.append(headers)
    app.router.add_get('/ws',hub.socket)
    app.router.add_get('/api/health',health)
    return app


if __name__=='__main__':
    web.run_app(application(os.environ['DB_PATH'],os.environ['REDIS_URL']),
                host='0.0.0.0',port=int(os.getenv('PORT',8081)),access_log=None)
