"""Exercise two hub processes' application logic with a controlled transport."""
import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from hub import Hub
from replica import ReadStore
from server import Match, errors
from stream import Publisher, consume


class Subscription:
    def __init__(self, queue):
        self.queue=queue
        self.ack=True

    async def subscribe(self, channel):
        self.channel=channel

    async def get_message(self, **kw):
        if self.ack:
            self.ack=False
            return {'type':'subscribe'}
        data=await self.queue.get()
        if data is None:
            return None
        return dict(type='message',data=data)


class Replica(unittest.IsolatedAsyncioTestCase):
    async def test_delayed_events_replay_and_live(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
              'REDIS_URL':'','LLM_API_KEY':'','ADMIN_EMAIL':'','ADMIN_PASSWORD':''}):
            path=Path(tmp)/'demo.db'
            primary=Match(path,seed=False,interval=0)
            async with TestClient(TestServer(primary.application())):
                hub=Hub(ReadStore(path))
                hub.ready=False
                app=web.Application(middlewares=[errors])
                app.router.add_get('/ws',hub.socket)
                primary.publisher=Publisher('test')
                queue=primary.publisher.queue
                for _ in range(8):
                    await primary.tick(1)
                async with TestClient(TestServer(app)) as client:
                    # Delay delivery of the first eight notifications until after replay.
                    hub.ready=True
                    ws=await client.ws_connect('/ws?matchId=demo&since=2&view=centre')
                    task=asyncio.create_task(consume(hub,Subscription(queue)))
                    await primary.tick(4)
                    events=[]
                    async with asyncio.timeout(3):
                        while True:
                            msg=await ws.receive_json()
                            if msg['type']=='ball':
                                events.append(msg['seq'])
                            elif msg['type']=='state' and msg['seq']==9:
                                break
                    self.assertEqual(events,list(range(3,10)))
                    await ws.close()
                    queue.put_nowait(None)
                    with self.assertRaises(ConnectionError):
                        await task
                    self.assertFalse(hub.ready)
                hub.store.db.close()
