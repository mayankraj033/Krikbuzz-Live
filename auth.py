import asyncio
import hashlib
import hmac
import os
import re
import secrets
import time
from collections import defaultdict, deque

from aiohttp import web
from database import run, transaction


def fail(status, message):
    raise ApiError(status, message)


class ApiError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message


async def body(req):
    try:
        obj = await req.json()
    except (ValueError, UnicodeError):
        fail(400,'Send a valid JSON object.')
    if not isinstance(obj, dict):
        fail(400,'Send a JSON object.')
    return obj


def field(obj, key, size):
    val = obj.get(key)
    if not isinstance(val,str) or not val.strip() or len(val) > size:
        fail(400,f'Enter a valid {key} (up to {size} characters).')
    return val.strip() if key != 'password' else val


def hashed(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt),
                            n=2**15, r=8, p=3, maxmem=64*1024*1024)
    return salt+'$'+digest.hex()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Access:
    def __init__(self, db):
        self.db = db
        self.slots = asyncio.Semaphore(2)
        self.attempts = defaultdict(deque)
        admin, secret = os.getenv('ADMIN_EMAIL'), os.getenv('ADMIN_PASSWORD')
        if admin and secret:
            if len(secret)<12:
                raise ValueError('Use at least 12 characters for ADMIN_PASSWORD')
            with transaction(self.db):
                self.db.execute("""INSERT INTO users(email,name,password,role) VALUES (?,?,?,'admin')
                    ON CONFLICT DO NOTHING""", (admin.strip().lower(),'Admin',hashed(secret)))

    def limit(self, label, key, count, span):
        now = time.monotonic()
        if len(self.attempts) > 4096:
            self.attempts = defaultdict(deque, {k:v for k,v in self.attempts.items() if v and v[-1]>now-60})
        q = self.attempts[(label,key)]
        while q and q[0]<=now-span:
            q.popleft()
        if len(q)>=count:
            fail(429,'Too many requests. Please wait a moment.')
        q.append(now)

    async def user(self, req, required=True):
        method, _, token = req.headers.get('Authorization','').partition(' ')
        if method.lower()=='bearer' and token:
            row = await run(self.db, self.lookup, """SELECT u.id,u.name,u.email,u.role FROM users u
                JOIN sessions s ON s.user_id=u.id WHERE s.digest=? AND s.expires>?""",
                (digest(token),time.time()))
            if row:
                return dict(row)
        if required:
            fail(401,'Sign in to continue.')
        return None

    async def login(self, req):
        self.limit('auth',req.remote,30,60)
        data = await body(req)
        email = field(data,'email',254).lower()
        secret = field(data,'password',256)
        if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email) or len(secret)<8:
            fail(400,'Enter an email and a password of at least 8 characters.')
        signup = req.path.endswith('/signup')
        async with self.slots:
            if signup:
                name = field(data,'name',36)
                value = await asyncio.to_thread(hashed, secret)
                row = await run(self.db, self.register, email, name, value)
                if not row:
                    fail(409,'Email already registered. Try signing in.')
            else:
                row = await run(self.db, self.lookup, 'SELECT * FROM users WHERE email=?',(email,))
                value = await asyncio.to_thread(hashed,secret,row['password'].split('$')[0] if row else None)
                if not row or not hmac.compare_digest(value,row['password']):
                    fail(401,'Incorrect email or password.')
        token = secrets.token_urlsafe(32)
        await run(self.db, self.session, row['id'], digest(token))
        return web.json_response(dict(token=token,user={k:row[k] for k in ('id','email','name','role')}))

    def register(self, email, name, value):
        with transaction(self.db):
            return self.db.execute("""INSERT INTO users(email,name,password,role) VALUES (?,?,?,'fan')
                ON CONFLICT(email) DO NOTHING RETURNING *""", (email,name,value)).fetchone()

    def lookup(self, sql, params):
        return self.db.execute(sql, params).fetchone()

    def session(self, uid, token_hash):
        with transaction(self.db):
            self.db.execute('DELETE FROM sessions WHERE expires<=?', (int(time.time()),))
            self.db.execute('INSERT INTO sessions VALUES (?,?,?)',
                            (token_hash,uid,int(time.time())+604800))

    def revoke(self, token_hash):
        with transaction(self.db):
            self.db.execute('DELETE FROM sessions WHERE digest=?', (token_hash,))

    async def logout(self, req):
        await self.user(req)
        await run(self.db, self.revoke, digest(req.headers['Authorization'].partition(' ')[2]))
        return web.json_response({'ok':True})
