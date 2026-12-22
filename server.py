"""Run with python server.py. One writer and one WebSocket hub per database."""
import asyncio
import logging
import os
import sqlite3
from pathlib import Path

from aiohttp import ClientSession, web

from auth import Access, ApiError, body, fail, field
from cricket import BUCKETS, upcoming
from intelligence import Intelligence, abusive
from store import Store, pack
from database import DatabaseUnavailable, Postgres
from hub import Hub, since
from stream import Publisher

WEB = Path(__file__).with_name('web')


@web.middleware
async def errors(req, handler):
    try:
        return await handler(req)
    except DatabaseUnavailable:
        return web.json_response({'error':'Database unavailable. Please retry.'},status=503)
    except ApiError as exc:
        return web.json_response({'error':exc.message},status=exc.status)
    except web.HTTPException as exc:
        return web.json_response({'error':exc.reason},status=exc.status)


async def headers(req, response):
    response.headers.update({
        'X-Content-Type-Options':'nosniff', 'Referrer-Policy':'no-referrer',
        'Content-Security-Policy':"default-src 'self'; connect-src 'self' ws: wss:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        'Cache-Control':'no-store' if req.path.startswith('/api/') else 'no-cache'})


class Match(Hub):
    def __init__(self, path, seed=True, interval=2.5):
        super().__init__(Store(path, seed))
        self.auth = Access(self.store.db)
        url = os.getenv('REDIS_URL')
        self.publisher = Publisher(url) if url else None
        self.interval = interval
        self.delivery_lock = asyncio.Lock()

    async def lifecycle(self, app):
        async with ClientSession() as http:
            self.ai = Intelligence(http)
            if self.publisher:
                import redis.asyncio  # Fail at startup if the optional dependency is missing.
                self.spawn(self.publisher.run())
            if self.interval:
                self.spawn(self.simulator())
            yield
            for t in list(self.tasks):
                t.cancel()
            await asyncio.gather(*self.tasks,return_exceptions=True)
        self.store.db.close()

    def publish(self, obj):
        super().publish(obj)
        if self.publisher:
            self.publisher.enqueue(obj)

    async def simulator(self):
        loop = asyncio.get_running_loop()
        due = loop.time() + self.interval
        while True:
            await asyncio.sleep(max(0, due - loop.time()))
            try:
                await self.tick()
            except (sqlite3.Error, DatabaseUnavailable):
                logging.exception('Could not commit delivery')
            due += self.interval
            if due < loop.time():
                due = loop.time() + self.interval

    async def tick(self, event=None):
        async with self.delivery_lock:
            return await self.commit_delivery(event)

    async def commit_delivery(self, event):
        ball, state = await self.query(self.store.tick,event)
        if self.current is not None:
            self.current = dict(id='demo', seq=ball['seq'], state=state, next=upcoming(state))
        self.publish(ball)
        self.publish(dict(type='state', seq=ball['seq'], state=state, next=upcoming(state), aiStatus=self.ai.status()))
        if ball['complete'] or (ball['innings']==1 and ball['over']==1 and ball['ball']==1):
            self.publish(dict(type='leaderboard',game=ball['game'],leaderboard=await self.query(self.store.board,ball['game'])))
        if self.ai.enabled:
            self.spawn(self.enrich(ball))
        if ball['inningsEnd']:
            self.spawn(self.summarise(state))
        return ball

    async def enrich(self, ball):
        text = await self.ai.commentary(ball)
        if text:
            await self.query(self.store.save_commentary,ball['seq'],text)
            self.publish(dict(type='commentary',seq=ball['seq'],commentary=text,source='model'))

    async def summarise(self, state):
        summary = await self.ai.summary(state,await self.query(self.store.innings,state))
        await self.query(self.store.save_summary,state,summary)
        self.publish(summary)

    async def health(self, req):
        await self.query(self.store.db.execute,'SELECT 1')
        return web.json_response({'status':'ok'})

    async def matches(self, req):
        return web.json_response({'matches':[self.snapshot()]})

    async def centre(self, req):
        user = await self.auth.user(req,False)
        centre = await self.query(self.store.centre,user['id'] if user else None)
        return web.json_response(dict(**centre,user=user,ai=self.ai.enabled,aiStatus=self.ai.status(),
            storage='postgres' if isinstance(self.store.db,Postgres) else 'sqlite'))

    async def balls(self, req):
        last = since(req)
        high = self.snapshot()['seq']
        out = web.StreamResponse(headers={'Content-Type':'application/json'})
        await out.prepare(req)
        await out.write(b'{"balls":[')
        first = True
        while last < high:
            page = await self.query(self.store.balls,last,None,min(128,high-last))
            await out.write((('' if first else ',')+','.join(map(pack,page))).encode())
            first = False
            last = page[-1]['seq']
            await asyncio.sleep(0)
        await out.write_eof(b']}')
        return out

    async def predictions(self, req):
        user = await self.auth.user(req)
        obj = await body(req)
        if obj.get('bucket') not in BUCKETS or any(type(obj.get(k))!=int for k in ('innings','over')):
            fail(400,'Use integer innings and over, and a valid bucket.')
        error = await self.query(self.store.predict,user['id'],obj)
        if error:
            fail(409,error)
        game = self.snapshot()['state']['game']
        board = await self.query(self.store.board,game)
        self.publish(dict(type='leaderboard',game=game,leaderboard=board))
        return web.json_response(dict(ok=True,picks=await self.query(self.store.picks,user['id'],game)))

    async def leaderboard(self, req):
        game = self.snapshot()['state']['game']
        return web.json_response(dict(game=game,leaderboard=await self.query(self.store.board,game)))

    async def chat(self, req):
        user = await self.auth.user(req)
        text = field(await body(req),'text',280)
        if abusive(text):
            fail(422,'Keep the chat respectful. Please rephrase.')
        self.auth.limit('chat',user['id'],5,10)
        allowed = await self.ai.allow(text)
        if allowed is None:
            fail(503,'Moderation unavailable. Try again shortly.')
        if not allowed:
            fail(422,'Keep the chat respectful. Please rephrase.')
        message = await self.query(self.store.chat,user['id'],text)
        if not message:
            fail(429,'Limit of 5 messages per 10 seconds.')
        message['name'] = user['name']
        self.publish(message)
        return web.json_response(message)

    async def ask(self, req):
        question = field(await body(req),'question',240)
        user = await self.auth.user(req,False)
        self.auth.limit('ask',user['id'] if user else req.remote,20,60)
        snap = self.snapshot()
        state = snap['state']
        answer, source = await self.ai.answer(question,state,await self.query(self.store.innings,state))
        return web.json_response(dict(answer=answer,seq=snap['seq'],source=source))

    async def simulate(self, req):
        if (await self.auth.user(req))['role']!='admin':
            fail(403,'Admin access required.')
        return web.json_response(await self.tick())

    async def static(self, req):
        name = req.match_info.get('file','index.html')
        path = WEB/name
        if not path.is_file() or path.resolve().parent!=WEB.resolve():
            fail(404,'File not found.')
        return web.FileResponse(path)

    def application(self):
        app = web.Application(middlewares=[errors],client_max_size=8192)
        app.cleanup_ctx.append(self.lifecycle)
        app.on_shutdown.append(self.shutdown)
        app.on_response_prepare.append(headers)
        app.router.add_get('/api/health',self.health)
        for op in ('login','signup','logout'):
            app.router.add_post('/api/auth/'+op,self.auth.logout if op=='logout' else self.auth.login)
        app.router.add_get('/api/matches',self.matches)
        for op in ('balls','leaderboard','centre','predictions','chat','ask','simulate'):
            method = 'GET' if op in ('balls','leaderboard','centre') else 'POST'
            app.router.add_route(method,'/api/matches/demo/'+op,getattr(self,op))
        app.router.add_get('/ws',self.socket)
        app.router.add_get('/',self.static)
        app.router.add_get('/{file}',self.static)
        return app


if __name__=='__main__':
    logging.basicConfig(level=logging.INFO)
    url = os.getenv('DATABASE_URL','').strip()
    if url and not url.startswith(('postgres://','postgresql://')):
        raise SystemExit('DATABASE_URL must be a PostgreSQL URL')
    match = Match(url or os.getenv('DB_PATH','data/match.db'))
    web.run_app(match.application(),host=os.getenv('HOST','0.0.0.0'),port=int(os.getenv('PORT','8080')),
                access_log=None)
