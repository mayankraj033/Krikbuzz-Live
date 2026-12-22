"""Shared scoring and replay for SQLite and PostgreSQL."""
import json
import sqlite3
import time
from pathlib import Path
from cricket import advance, initial, upcoming, points, deliver
from intelligence import line
from database import Postgres, transaction


def pack(obj):
    return json.dumps(obj, separators=(',', ':'), ensure_ascii=False)


class Store:
    def __init__(self, path, seed=True):
        if str(path).startswith(('postgres://','postgresql://')):
            self.db = Postgres(path)
            with transaction(self.db):
                # A pre-provisioned runtime role only needs access to table data.
                tables = self.db.execute("SELECT to_regclass('matches') AS present").fetchone()
                if not tables['present']:
                    self.db.execute(Path(__file__).with_name('postgres.sql').read_text())
                self.db.execute("INSERT INTO matches VALUES ('demo',0,?) ON CONFLICT(id) DO NOTHING",
                                (pack(initial()),))
            return
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(Path(__file__).with_name('schema.sql').read_text())
        if not self.db.execute("SELECT 1 FROM matches").fetchone():
            with self.db:
                self.db.execute("INSERT INTO matches VALUES ('demo',0,?)", (pack(initial()),))
            # A recorded opening spell gives a fresh install a useful scorecard.
            if seed:
                events = [0,1,4,0,1,2,1,0,'Wd',4,1,0,6,0,1,2,'W',0,1,
                          4,0,1,1,2,4,1,1,0,0,1,4,6,1,0,1,2,1,
                          0,'W',1,1,4,0,0,2,4,1,0,6,1,0,4]
                for i, event in enumerate(events):
                    self.tick(event, int(time.time()*1000)-(len(events)-i)*2500)

    def snapshot(self, lock=False):
        suffix = " FOR UPDATE" if lock and isinstance(self.db, Postgres) else ""
        row = self.db.execute("SELECT * FROM matches WHERE id='demo'" + suffix).fetchone()
        state = json.loads(row['state'])
        return dict(id='demo', seq=row['seq'], state=state, next=upcoming(state))

    def tick(self, event=None, timestamp=None):
        with transaction(self.db):
            snap = self.snapshot(lock=True)
            s = advance(snap['state'])
            b = deliver(s, snap['seq']+1, event)
            if timestamp is not None:
                b['timestamp'] = timestamp
            commentary = line(b)
            self.db.execute("INSERT INTO balls VALUES ('demo',?,?,?,?,?,?)",
                            (b['seq'],s['game'],s['innings'],pack(b),commentary,'template'))
            self.db.execute("UPDATE matches SET state=?,seq=? WHERE id='demo'", (pack(s),b['seq']))
            if b['complete']:
                args = (s['game'], s['innings'], b['over'])
                awards = tuple(points(bucket, s['overRuns']) for bucket in ('0-5','6-10','11+'))
                self.db.execute("""UPDATE predictions SET points=CASE bucket WHEN '0-5' THEN ?
                    WHEN '6-10' THEN ? ELSE ? END WHERE match_id='demo' AND game=? AND innings=?
                    AND "over"=? AND points IS NULL""", awards + args)
            if s['done']:
                self.db.execute("""DELETE FROM predictions WHERE match_id='demo' AND game=?
                    AND innings=? AND points IS NULL""", (s['game'], s['innings']))
        return dict(b,commentary=commentary,source='template'), s

    def predict(self, uid, data):
        with transaction(self.db):
            target = self.snapshot(lock=True)['next']
            if not target or any(data.get(k) != target[k] for k in ('innings','over')) or (
                    'game' in data and data['game'] != target['game']):
                return 'That over is locked. Choose the next open over.'
            result = self.db.execute("""INSERT INTO predictions VALUES ('demo',?,?,?,?,?,NULL)
                ON CONFLICT DO NOTHING""", (target['game'],target['innings'],target['over'],uid,data['bucket']))
            if not result.rowcount:
                return 'You already picked for that over.'
        return None

    def picks(self, uid, game):
        return [dict(r) for r in self.db.execute("""SELECT game,innings,"over",bucket,points FROM predictions
                WHERE match_id='demo' AND game=? AND user_id=? ORDER BY innings,"over" """, (game,uid))]

    def board(self, game):
        return [dict(r) for r in self.db.execute("""SELECT u.id,u.name,coalesce(sum(p.points),0) points,
                count(p.points) played,sum(CASE WHEN p.points=10 THEN 1 ELSE 0 END) correct FROM predictions p
                JOIN users u ON u.id=p.user_id WHERE match_id='demo' AND game=? GROUP BY u.id
                ORDER BY points DESC,correct DESC,u.id""", (game,))]

    def chat(self, uid, text):
        with transaction(self.db):
            if isinstance(self.db, Postgres):
                self.db.execute("SELECT id FROM users WHERE id=? FOR UPDATE", (uid,))
            now = int(time.time()*1000)
            count = self.db.execute('SELECT count(*) AS n FROM chat WHERE user_id=? AND timestamp>?',
                                    (uid,now-10000)).fetchone()["n"]
            if count >= 5:
                return None
            ident = self.db.execute("INSERT INTO chat(match_id,user_id,text,timestamp) VALUES ('demo',?,?,?) RETURNING id",
                                    (uid,text,now)).fetchone()["id"]
        return dict(type='chat',id=ident,text=text,timestamp=now)

    def messages(self):
        rows = self.db.execute("""SELECT c.id,c.text,c.timestamp,u.name FROM chat c JOIN users u
            ON c.user_id=u.id WHERE match_id='demo' ORDER BY c.id DESC LIMIT 60""")
        return [dict(r) for r in rows][::-1]

    def balls(self, since=0, state=None, limit=128):
        query = 'SELECT event,commentary,source FROM balls WHERE match_id=? AND seq>?'
        args = ['demo',since]
        if state is not None:
            query += ' AND game=? AND innings=?'
            args.extend([state['game'],state['innings']])
        query += ' ORDER BY seq'
        if limit >= 0:
            query += ' LIMIT ?'
            args.append(limit)
        return [dict(json.loads(r['event']),commentary=r['commentary'],source=r['source'])
                for r in self.db.execute(query, tuple(args))]

    def innings(self, state):
        return self.balls(state=state, limit=-1)

    def latest_summary(self):
        row = self.db.execute("""SELECT body FROM summaries WHERE match_id='demo'
                                 ORDER BY game DESC,innings DESC LIMIT 1""").fetchone()
        return json.loads(row["body"]) if row else None

    def save_commentary(self, seq, text):
        with transaction(self.db):
            self.db.execute("UPDATE balls SET commentary=?,source='model' WHERE match_id='demo' AND seq=?",
                            (text,seq))

    def save_summary(self, state, summary):
        with transaction(self.db):
            self.db.execute("""INSERT INTO summaries VALUES ('demo',?,?,?)
                ON CONFLICT(match_id,game,innings) DO UPDATE SET body=excluded.body""",
                (state['game'],state['innings'],pack(summary)))

    def centre(self, uid=None):
        with transaction(self.db):
            snap = self.snapshot(lock=True)
            state = snap['state']
            game = state['game']
            return dict(**snap, balls=self.innings(state), leaderboard=self.board(game),
                        chat=self.messages(), summary=self.latest_summary(),
                        picks=self.picks(uid, game) if uid else [])
