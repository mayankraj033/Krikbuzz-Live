"""Run with TEST_DATABASE_URL pointing to a disposable PostgreSQL database."""
import asyncio
import os
import secrets
import unittest
from unittest.mock import patch
from aiohttp.test_utils import TestClient, TestServer
from server import Match


@unittest.skipUnless(os.getenv('TEST_DATABASE_URL'), 'Needs a disposable PostgreSQL database')
class DurableDemo(unittest.IsolatedAsyncioTestCase):
    async def test_restart_and_replay(self):
        import psycopg
        root = os.environ['TEST_DATABASE_URL']
        schema = 'kriktest_' + secrets.token_hex(6)
        with psycopg.connect(root) as admin:
            admin.execute('CREATE SCHEMA ' + schema)
        def cleanup():
            with psycopg.connect(root) as admin:
                admin.execute('DROP SCHEMA ' + schema + ' CASCADE')
        self.addCleanup(cleanup)
        from urllib.parse import quote
        url = root + ('&' if '?' in root else '?') + 'options=' + quote('-csearch_path=' + schema)
        prefix = '/api/matches/demo/'
        with patch.dict(os.environ, LLM_API_KEY='', LLM_TRANSPORT='off', REDIS_URL='',
                        ADMIN_EMAIL='', ADMIN_PASSWORD=''):
            first = Match(url, interval=0)
            async with TestClient(TestServer(first.application())) as client:
                info = dict(email='fan@example.org', name='Fan', password='local-test-password')
                signup = await client.post('/api/auth/signup', json=info)
                self.assertEqual(signup.status,200)
                headers = {'Authorization':'Bearer '+(await signup.json())['token']}
                target = dict(innings=1,over=1,bucket='6-10')
                requests = [client.post(prefix+'predictions',headers=headers,json=target) for _ in range(3)]
                replies = await asyncio.gather(*requests)
                self.assertEqual(sorted(r.status for r in replies),[200,409,409])
                for r in replies:
                    await r.read()
                for event in [1,0,4,0,0,2]:
                    await first.tick(event)
                result = await client.post(prefix+'chat',json={'text':'Great game!'},headers=headers)
                self.assertEqual(result.status,200)
                self.assertEqual((await result.json())['text'],'Great game!')
            second = Match(url, interval=0)
            async with TestClient(TestServer(second.application())) as client:
                snap = await (await client.get(prefix+'centre',headers=headers)).json()
                self.assertEqual(snap['storage'],'postgres')
                self.assertEqual(snap['user']['name'],'Fan')
                self.assertEqual(snap['leaderboard'][0]['points'],10)
                self.assertEqual(snap['chat'][0]['text'],'Great game!')
                self.assertEqual(snap['picks'][0]['points'],10)
                self.assertEqual(snap['seq'],6)
                self.assertEqual((await client.post('/api/auth/login',json=info)).status,200)
                ws = await client.ws_connect('/ws?matchId=demo&since=4')
                await second.tick(1)
                self.assertEqual([(await ws.receive_json())['seq'] for _ in range(3)],[5,6,7])
                await ws.close()
