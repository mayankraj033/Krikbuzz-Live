import asyncio
import os
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from intelligence import REFUSAL
from server import Match

BASE='/api/matches/demo/'
FAN=dict(email='fan@example.org',name='Fan',password='test-pass-123',role='admin')


class Contract(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        with patch.dict(os.environ,{'ADMIN_EMAIL':'','ADMIN_PASSWORD':'','LLM_API_KEY':'','REDIS_URL':''}):
            self.match=Match(':memory:',seed=False,interval=0)
            self.http=TestClient(TestServer(self.match.application()))
            await self.http.start_server()
        self.addAsyncCleanup(self.http.close)

    async def post(self, path, data, token=None, expected=200):
        headers={'Authorization':'Bearer '+token} if token else {}
        async with self.http.post(path,json=data,headers=headers) as r:
            obj=await r.json()
            self.assertEqual(r.status,expected,(path,obj))
            return obj

    async def fan(self):
        data=await self.post('/api/auth/signup', FAN)
        self.assertEqual(data['user']['role'],'fan')
        self.assertNotIn('password',data['user'])
        return data['token']

    async def test_assets_and_contract(self):
        for asset in ('','app.js','style.css','stadium.svg','sw.js','manifest.webmanifest','icon.svg'):
            async with self.http.get('/'+asset) as r:
                self.assertEqual(r.status,200)
                self.assertTrue(await r.read())
        self.assertEqual(await (await self.http.get('/api/health')).json(),{'status':'ok'})
        matches=await (await self.http.get('/api/matches')).json()
        self.assertEqual(matches['matches'][0]['id'],'demo')
        for cursor in ('-1', 'abc', '1.5', '9'*19):
            self.assertEqual((await self.http.get(BASE+'balls?since='+cursor)).status,400,cursor)
        self.assertEqual((await self.http.get('/api/matches/unknown/balls')).status,404)

    async def test_roles_login_and_revocation(self):
        token=await self.fan()
        await self.post('/api/auth/signup',FAN,expected=409)
        await self.post('/api/auth/login',dict(FAN,password='incorrect'),expected=401)
        await self.post(BASE+'simulate',{},expected=401)
        await self.post(BASE+'simulate',{},token,403)
        await self.post('/api/auth/logout',{},token)
        await self.post(BASE+'chat',{'text':'Hi'},token,401)
        with self.match.store.db:
            self.match.store.db.execute("UPDATE users SET role='admin' WHERE id=1")
        admin=(await self.post('/api/auth/login',FAN))['token']
        self.assertEqual((await self.post(BASE+'simulate',{},admin))['seq'],1)

    async def test_replay_including_concurrent_live_and_rollover(self):
        for _ in range(300):
            self.match.store.tick(0)
        ws=await self.http.ws_connect('/ws?matchId=demo&since=25')
        for _ in range(4):
            await self.match.tick('Wd')
        seqs=[]
        async with asyncio.timeout(5):
            while len(seqs)<279:
                event=await ws.receive_json()
                if event['type']=='ball':
                    seqs.append(event['seq'])
        self.assertEqual(seqs,list(range(26,305)))
        await ws.close()
        rows=(await (await self.http.get(BASE+'balls?since=25')).json())['balls']
        self.assertEqual([b['seq'] for b in rows],seqs)
        self.assertTrue(all(b['commentary'] for b in rows))
        self.assertEqual((await (await self.http.get(BASE+'balls?since=304')).json())['balls'],[])

    async def test_predictions_lock_and_score(self):
        token=await self.fan()
        target=dict(innings=1,over=1,bucket='6-10')
        route=BASE+'predictions'
        await self.post(route, target,expected=401)
        await self.post(route,dict(target,bucket='invalid'),token,400)
        await self.post(route,dict(target,over=2),token,409)
        responses=await asyncio.gather(*[self.http.post(route,json=target,headers={
            'Authorization':'Bearer '+token}) for _ in range(4)])
        self.assertEqual(sorted(r.status for r in responses),[200,409,409,409])
        for r in responses:
            await r.read()
        await self.match.tick('Wd')
        await self.post(route,target,token,409)
        await self.post(route,dict(target,over=2,bucket='11+'),token)
        for x in [4,1,0,0,0,0,6,0,0,0,0,0]:
            await self.match.tick(x)
        leaders=await (await self.http.get(BASE+'leaderboard')).json()
        self.assertEqual(leaders['leaderboard'][0],dict(id=1,name='Fan',points=13,correct=1,played=2))

    async def test_chat_broadcast_and_limit(self):
        token=await self.fan()
        ws=await self.http.ws_connect('/ws?matchId=demo&since=0')
        await self.post(BASE+'chat',{'text':'you idiot'},token,422)
        for i in range(5):
            event=await self.post(BASE+'chat',{'text':'Cheer '+str(i)},token)
            self.assertEqual(await asyncio.wait_for(ws.receive_json(),2),event)
        await self.post(BASE+'chat',{'text':'sixth'},token,429)
        await ws.close()
        self.assertEqual(len(self.match.store.messages()),5)

    async def test_chat_limit_is_per_fan(self):
        first=await self.fan()
        second=(await self.post("/api/auth/signup",dict(FAN,email="second@example.org",name="Second")))["token"]
        for i in range(5):
            await self.post(BASE+"chat",{"text":f"Cheer {i}"},first)
        await self.post(BASE+"chat",{"text":"Too soon"},first,429)
        await self.post(BASE+"chat",{"text":"Great catch!"},second)
        messages=self.match.store.messages()
        self.assertEqual(len(messages),6)
        self.assertEqual(messages[-1]["name"],"Second")

    async def test_questions_and_summary(self):
        await self.match.tick(6)
        for q,expected in [('Who is the top scorer?','Rohit Sharma with 6'),
                           ('Tomorrow weather?',REFUSAL)]:
            self.assertIn(expected,(await self.post(BASE+'ask',{'question':q}))['answer'])
        for _ in range(10):
            await self.match.tick('W')
        await asyncio.sleep(0)
        self.assertEqual(len(self.match.store.latest_summary()['highlights']),3)

    async def test_model_response_guard_and_background_delivery(self):
        gate=asyncio.Event()
        async def completion(req):
            prompt=(await req.json())['messages'][0]['content']
            if prompt.startswith('Write'):
                await gate.wait()
                text='Four! A boundary for Rohit Sharma.'
            elif prompt.startswith('Moderate'):
                text='block'
            else:
                text='Rohit Sharma made 999 runs!'
            return web.json_response({'choices':[{'message':{'content':text}}]})
        provider=web.Application()
        provider.router.add_post('/chat',completion)
        async with TestServer(provider) as mock:
            self.match.ai.url=str(mock.make_url('/chat'))
            self.match.ai.key='local-test'
            ws=await self.http.ws_connect('/ws?matchId=demo&since=0')
            await self.match.tick(4)
            event=await asyncio.wait_for(ws.receive_json(),1)
            self.assertEqual((event['type'],event['source']),('ball','template'))
            gate.set()
            async with asyncio.timeout(2):
                while (await ws.receive_json())['type']!='commentary':
                    pass
            self.assertEqual(self.match.store.balls()[0]['source'],'model')
            self.assertEqual(self.match.store.balls()[0]['commentary'],'Four! A boundary for Rohit Sharma.')
            q=await self.post(BASE+'ask',{'question':'Top scorer?'})
            self.assertNotIn('999',q['answer'])
            self.assertIn('with 4',q['answer'])
            await self.post(BASE+'chat',{'text':'blocked by test model'},await self.fan(),422)
            await ws.close()
