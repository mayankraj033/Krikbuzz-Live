PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
 password TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('fan','admin')));
CREATE TABLE IF NOT EXISTS sessions(
 digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS matches(
 id TEXT PRIMARY KEY, seq INTEGER NOT NULL, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS balls(
 match_id TEXT NOT NULL REFERENCES matches, seq INTEGER NOT NULL,
 game INTEGER NOT NULL, innings INTEGER NOT NULL, event TEXT NOT NULL, commentary TEXT NOT NULL,
 source TEXT NOT NULL, PRIMARY KEY(match_id,seq));
CREATE INDEX IF NOT EXISTS by_innings ON balls(match_id,game,innings,seq);
CREATE TABLE IF NOT EXISTS predictions(
 match_id TEXT NOT NULL REFERENCES matches, game INTEGER NOT NULL, innings INTEGER NOT NULL,
 over INTEGER NOT NULL, user_id INTEGER NOT NULL REFERENCES users,
 bucket TEXT NOT NULL CHECK(bucket IN ('0-5','6-10','11+')), points INTEGER,
 PRIMARY KEY(match_id,game,innings,over,user_id));
CREATE TABLE IF NOT EXISTS chat(
 id INTEGER PRIMARY KEY, match_id TEXT NOT NULL REFERENCES matches,
 user_id INTEGER NOT NULL REFERENCES users, text TEXT NOT NULL, timestamp INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS by_sender ON chat(user_id,timestamp);
CREATE INDEX IF NOT EXISTS by_room ON chat(match_id,id);
CREATE TABLE IF NOT EXISTS summaries(
 match_id TEXT NOT NULL, game INTEGER NOT NULL, innings INTEGER NOT NULL, body TEXT NOT NULL,
 PRIMARY KEY(match_id,game,innings));
