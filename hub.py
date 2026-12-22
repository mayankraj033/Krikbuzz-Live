"""One ordered WebSocket writer per fan, shared by primary and replica."""
import asyncio

from aiohttp import WSMsgType, web

from auth import fail
from store import pack
from database import Postgres, run


def since(req):
    value = req.query.get('since','0')
    if not value.isascii() or not value.isdecimal() or len(value)>18:
        fail(400,'since must be a non-negative integer.')
    return int(value)


class Hub:
    def __init__(self, store):
        self.store=store
        self.clients={}
        self.tasks=set()
        self.ready=True
        # This primary is the sole writer. PG snapshots change only after commit.
        self.current = store.snapshot() if isinstance(store.db, Postgres) else None

    def snapshot(self):
        return self.current or self.store.snapshot()

    async def query(self, method, *args):
        return await run(self.store.db, method, *args)

    def spawn(self, coro):
        task=asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    async def shutdown(self, app=None):
        await asyncio.gather(*(socket.close(code=1001) for socket in list(self.clients)))

    def publish(self, obj):
        encoded=pack(obj)
        for ws,queue in list(self.clients.items()):
            try:
                queue.put_nowait((obj['type'],obj.get('seq'),encoded))
            except asyncio.QueueFull:
                self.clients.pop(ws,None)
                self.spawn(ws.close(code=1013,message=b'Resume from last sequence'))

    async def socket(self, req):
        if not self.ready:
            fail(503,'Connecting to the event stream.')
        if req.query.get('matchId') != 'demo':
            fail(404,'Unknown match.')
        cursor=since(req)
        if cursor > self.snapshot()['seq']:
            fail(400,'Cursor is ahead of the match.')
        ws=web.WebSocketResponse(heartbeat=20,max_msg_size=1024,compress=False)
        await ws.prepare(req)
        if not self.ready:
            await ws.close(code=1013)
            return ws
        # Registration and the snapshot read have no intervening await.
        queue=self.clients[ws]=asyncio.Queue(maxsize=512)
        snapshot=self.snapshot()
        high=snapshot['seq']
        live_view=req.query.get('view')=='centre'

        async def sender():
            last=cursor
            try:
                while last < high:
                    page=await self.query(self.store.balls,last,None,min(128,high-last))
                    for b in page:
                        await ws.send_str(pack(b))
                        last=b['seq']
                    await asyncio.sleep(0)
                if live_view:
                    await ws.send_str(pack(dict(type='state',**snapshot)))
                while not ws.closed:
                    kind,seq,encoded=await queue.get()
                    if kind=='ball':
                        # A replica may receive a notification already covered by replay.
                        if seq<=last:
                            continue
                        if seq!=last+1:
                            await ws.close(code=1013,message=b'Replay required')
                            break
                        last=seq
                    if kind=='state' and (not live_view or seq<=high or seq!=last):
                        continue
                    await ws.send_str(encoded)
            except (ConnectionError,RuntimeError):
                pass
            finally:
                if not ws.closed:
                    await ws.close()

        writer=asyncio.create_task(sender())
        try:
            async for msg in ws:
                if msg.type==WSMsgType.ERROR:
                    break
        finally:
            self.clients.pop(ws,None)
            writer.cancel()
            await asyncio.gather(writer,return_exceptions=True)
        return ws
