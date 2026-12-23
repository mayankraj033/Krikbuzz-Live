# How the match centre works

## Components

```mermaid
flowchart TD
  Client[Phone or desktop] -->|HTTP| API[aiohttp primary]
  Clock[2.5 second simulator] --> API
  API -->|Atomic write| Store[(PostgreSQL or SQLite)]
  API -->|Committed events| Hub[Local WebSocket hub]
  Hub --> Client
  API -->|Background requests| Model[Language model]
  Model -->|Validated selection| API
  API -->|Optional queue| Redis[Redis Pub/Sub]
  Redis --> Replica[Second WebSocket hub]
  Store -->|Read only replay| Replica
  Replica --> Client
```

The default runs one Python service. The optional Docker profile adds Redis, Nginx and a second hub on the same host. No Redis connection is needed by the default service.

| File | Responsibility |
| --- | --- |
| cricket.py | Rules, strike, six legal deliveries per over, innings transitions and bucket points |
| schema.sql, postgres.sql, database.py and store.py | Persistent events, aggregate match state, fan picks, users, messages and summaries |
| server.py and auth.py | HTTP routes, rate limits, session checks, clock and model tasks |
| hub.py | WebSocket queues, replay and live ordering |
| stream.py and replica.py | Optional Redis transport and read-only process |
| intelligence.py | Verified facts, intent recognition, permitted sentences, abuse detection and model calls |
| web/app.js and web/sw.js | Event application, UI, speech, offline shell and last saved scorecard |

## Data model

[SQLite](schema.sql) and [PostgreSQL](postgres.sql) share the same logical keys. The public match ID stays `demo` across games. The game number separates rounds of play while the sequence keeps increasing.

| Table | Primary key | What it stores |
| --- | --- | --- |
| users | id | Unique email, name, salted password hash and role |
| sessions | digest | Token digest linked to a user, with an expiry |
| matches | id | Last committed sequence and serialized scorecard |
| balls | match_id, seq | Game, innings, delivery event, commentary and source. The innings index supports ordered reads. |
| predictions | match_id, game, innings, over, user_id | One bucket per fan and nullable points until settlement |
| chat | id | Match, sender, text and timestamp. Indexes support recent messages and per-user limits. |
| summaries | match_id, game, innings | One serialized recap per innings |

The leaderboard aggregates prediction points by user and game. A replay reads the ball log, while opening the match uses the current snapshot. The same transaction advances both so a restart cannot expose a score that is ahead of its delivery history.

## Design trade-offs

- **Single writer.** Serializing database work keeps scoring and lock decisions consistent. Slow database queries can delay the next commit, and the primary has no automatic failover.
- **Full replay.** Keeping each delivery lets fans recover from an old cursor. Storage and the cost of replay from zero grow with uptime. The client normally starts from a snapshot.
- **Bounded model output.** Selecting approved lines protects recorded numbers but limits language variety and the range of questions. The first score update can arrive before model commentary.
- **Free hosting.** External PostgreSQL preserves the score across restarts. The first visitor after a sleep can wait for startup and the simulation pauses during sleep.

## Render storage

The single Render primary uses a direct or pooled PostgreSQL URL supplied at runtime. The service verifies the server certificate and hostname on remote connections. One dedicated executor thread serializes database operations, leaving socket I/O on the event loop. Each delivery transaction writes the ball, sequence, score and points together. In-memory state is updated only after commit. Both replay and question data come from the database. A committed sequence survives an instance restart. No timed simulation runs while Render is asleep.

The optional Redis profile is for local SQLite deployments. A second independent match simulator should never be attached to the same database. A PostgreSQL failure does not create a temporary SQLite game.

## One ball from start to finish

1. The simulator wakes every 2.5 seconds. An authorized admin may trigger an extra delivery. The simulator samples a dot, runs, wicket or wide. In this simplified T20 model, a wide adds one extra and every wicket is credited to the bowler. Byes, no-balls, run-outs, rain and super overs are outside the event vocabulary.
2. The writer locks the match row in PostgreSQL, or uses an immediate transaction in SQLite, and reads the latest snapshot. If the previous innings ended, the next one starts now. After the second innings the game number increases and the sequence continues.
3. The scorer updates the batter, bowler, strike, total, wickets and legal balls. The overs display uses integer division and remainder. For example, 17 legal balls is 2.5 overs and a score of 34 gives a run rate of 34 × 6 ÷ 17 = 12.00.
4. The transaction inserts the delivery using the composite key (match_id, seq), writes the updated scorecard and settles any finished over. A failure rolls back the whole delivery.
5. After commit, the service queues the ball with an immediate local line. Each fan has an independent sender. A configured model may subsequently update the same line by seq. No model request runs inside the transaction or delays the first broadcast.

## How does a returning fan catch up?

A fan has applied 81 and the server has reached 85. The client reconnects with `since=81`. The hub registers the socket and reads 85 without yielding to the event loop. Its single sender streams 82 through 85 from persistent storage in order. If 86 arrives during replay, the queue holds it until replay finishes. A centre client also gets the scorecard at 85 before the live stream continues.

The browser keeps a temporary cursor for each socket. It stages new deliveries until it receives the matching scorecard. Only then does it update the saved cursor, score and feed together. If the phone drops out again mid-replay, the next socket asks for the same unconfirmed range. An offline reload also uses the saved cursor. A fresh online visit starts from the latest HTTP snapshot.

During replay the client counts deliveries, runs and wickets across innings, but keeps only the active innings for display. On reconnect it shows the totals once, suppresses old wicket notifications and refreshes model commentary for balls already on screen. The last delivery time on an offline screen comes from the server event, so reloading does not make the score appear newer.

The client ignores already applied events and reconnects on a gap. The server enforces this order too, including when a replica sees a late Redis notification already covered by its database read. Replay reads 128 records at a time. If a queue reaches 512 entries, that connection is closed for replay. A stalled connection is retried in the browser with capped exponential backoff. Chat and leaderboard state are refreshed by HTTP after a reconnect.

The WebSocket guarantee is ordered recovery with duplicate suppression. The simulator cannot guarantee an event every 2.5 seconds while its host is asleep, its event loop is blocked or the disk is unavailable. A restart resumes after the last committed sequence.

## How do picks stay fair?

The server returns the only open (game, innings, over) in `next`. The first delivery of an over locks it, including a wide. After the sixth legal ball, the upcoming over stays open until its first delivery. Signup cannot assign a role. The server derives user ID from the token and verifies the target inside the same locking protocol as the scorer. A database primary key prevents two tabs claiming the same over.

At the end of an over, map its total, including wides, to a bucket index. Distance zero awards 10, distance one awards 3, and distance two awards 0. A final partial over is settled at innings end. A pick for a future over that never starts is voided. Each game has a new leaderboard. Submitted picks are private and only aggregate results appear on the leaderboard.

## How does AI avoid invented numbers?

The default Docker image runs the quantized FLAN-T5 Small encoder and decoder through ONNX Runtime. The decoder is restricted to the labels of the verified choices for a ball, answer or highlight. For chat the classifier compares the positive and negative token scores for directed remarks, in addition to the abuse filter. Inference runs in a worker thread after the delivery is committed. An explicit Ollama transport or hosted API key takes priority over the bundled model.


The database is the source of facts. The question router accepts a limited set of current-innings questions. A Python function computes the answer using the snapshot and ordered records. Tied leaders are included. No unsupported question or unavailable stat goes to an unrestricted generator. The model may return only one of the verified strings or the refusal. An invented number fails exact membership and the deterministic fact is used. Every answer includes its source sequence because play may continue while the question is processed.

For commentary the model selects one of three ball-specific lines and receives only delivery facts. The app never infers shot direction, speed or field placement. Recaps choose three distinct recorded facts. This deliberately limits language variety. A failed commentary call leaves the instant line intact. There is no durable retry job for model outages.

Chat rejects locally recognized abuse first. With a configured model, only an explicit model allow decision permits storage. Invalid decisions and provider errors return 503. The fallback filter alone cannot recognize all contextual or multilingual abuse. Rate limits apply per user, including an independent database check before write. Signed-in requests use an opaque random token, stored as a digest with an expiry. Passwords use salted scrypt off the event loop. The app renders user text with escaping.

## What breaks first at 100,000 fans?

The first likely bottlenecks are open sockets, memory for connection state, event-loop scheduling and outgoing bandwidth. At an illustrative 3 KB per delivery including the scorecard, 100,000 viewers require about 300 MB every tick. At 2.5 seconds per tick that averages 120 MB/s before protocol overhead, with a much larger burst to meet the one-second target. A reconnect storm and synchronous database reads would add pressure.

The optional Redis profile demonstrates two fan-out processes. Redis is a transient event channel. The read-only process uses the shared SQLite volume for replay, closes clients on subscription loss and relies on sequence checks to recover. This setup has a single writer, one physical host and no automatic primary failover. Do not share SQLite WAL files across machines.

For a larger rollout, partition hubs by match, replace full scorecards with small deltas, cache the current snapshot, spread retries with jitter, and serve the static shell through a CDN. Move the event log to partitioned durable storage with one elected writer per match, use a transactional outbox and distribute cursor-based reads. Move rate limits to shared storage, throttle chat fan-out, aggregate leaderboard updates and cache repeated fact queries. Measure p95 and p99 end-to-end latency, event-loop lag, queue depth, dropped connections, replay time, model failure rate and disk growth before claiming capacity.
