# Krikbuzz Live

A phone-first India vs Australia T20 match centre. The simulator delivers a ball every 2.5 seconds while the server runs. Open it in two tabs to see the same score, chat and leaderboard.

[Open the public demo](https://krikbuzz-live-uem6.onrender.com) · [Check API health](https://krikbuzz-live-uem6.onrender.com/api/health)

The public demo runs on Render. The free instance can sleep after 15 minutes without inbound traffic. Allow about a minute for a cold start. Render uses Neon PostgreSQL for durable storage. A sleeping server pauses the simulator. The next launch resumes at the last committed sequence. See [deployment instructions](DEPLOY.md) for setup and verification.

## Included CPU model

The Docker image includes [FLAN-T5 Small](https://huggingface.co/Xenova/flan-t5-small) (Google, ONNX conversion by Xenova, [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0)). The build downloads checksum-verified quantized weights. No API key or inference billing is required. One CPU inference at a time selects a short commentary line, a stored answer variant or an innings highlight. The model also assesses sentiment for directed insults, alongside local abuse filters. Sarcasm, multilingual abuse and false positives remain limitations. Keep the default settings for this mode.

## Start on a Mac with local AI

With Docker Desktop running, execute `bash launch-local.sh`. This starts a private Ollama container, downloads Qwen 2.5 0.5B and opens the match at [localhost on port 8092](http://localhost:8092). Choose a different free port with `KRIK_PORT=8093 bash launch-local.sh`. The first start needs internet access for images and model weights. No model account or API key is used. Small models may misclassify chat, particularly multilingual messages.

Check the footer for **AI connected** after a provider response passes validation. **AI starting** or **AI unavailable** means the app has no recent valid reply. The initial score does not wait for a model call. To stop this setup, run `docker compose -f compose.yaml -f compose.ai.yaml down`. For deployment steps, read [DEPLOY.md](DEPLOY.md).

## Quick start with Docker

From this directory with Docker Desktop running, use

```sh
docker compose up --build
```

Open [the match centre](http://localhost:8080). Open [health](http://localhost:8080/api/health) to check the API. Stop with Ctrl+C. The named volume keeps the match, users and messages across restarts.

For Python 3.12 without Docker, use

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python server.py
```

Python reads exported environment variables. Compose reads a local `.env`. No client build step is needed.

## Test logins

| Access | How to test |
| --- | --- |
| Guest | Open the [public demo](https://krikbuzz-live-uem6.onrender.com/) in a private window. Wait for **LIVE** and a score change. Open Scorecard or ask “Who is the top scorer?” without signing in. |
| Fan | Select **Sign in → New here? Create an account**. Use a unique email, display name and a new password of at least eight characters. Sign out and sign back in with those details. There is no shared public account. |
| Admin | For local testing only, set a new `ADMIN_EMAIL` and a random `ADMIN_PASSWORD` in the ignored `.env` before starting Compose. Generate a password with `openssl rand -hex 16`. Use the login endpoint with that pair. There is no default admin password. |

For a repeatable login test without creating a public account, run the following from the project root with the Python dependencies installed.

```sh
python -m unittest discover -s tests -p test_api.py -v
```

The isolated fixture in [test_api.py](tests/test_api.py) signs up `fan@example.org` with `test-pass-123` in a temporary database. It checks role enforcement, login and logout. Those test credentials are never seeded into the demo.

## Feature status

| Area | Implementation and limits |
| --- | --- |
| Accounts and roles | Fan signup, bearer sessions, logout and server-side admin checks |
| Live match | T20 simulator, legal-ball scoring, persistent deliveries and ordered WebSocket replay. The free host pauses when idle. |
| Predictions and leaderboard | One points-only pick per fan per over. Server locks at the first delivery and settles the result at over end. |
| Fan chat | Live messages, five per ten seconds per fan, local filters and model moderation |
| Commentary and Ask | Background commentary and verified answer choices. Questions outside supported current-innings facts receive a refusal. |
| Mobile and offline | Responsive views, saved scorecard, voice input where supported and wicket alerts while the page is open. No closed-browser push. |
| Extensions | Three recorded highlights per completed innings when available. The optional Redis profile demonstrates two local hubs. Render runs one primary. |

## Try it

1. Filter the feed to boundaries, then switch to Scorecard. Wides add runs without advancing the over.
2. Use Sign in → Create an account. Pick the number of runs in the displayed over. A tap saves the pick immediately. The leaderboard updates after the over. Points have no cash value and there are no prizes or stakes.
3. Send a chat message in one tab and watch the second tab. The sixth message within ten seconds is rejected.
4. Ask “Who is the top scorer?”, “How many sixes?”, “What happened on the last ball?” or “Runs in the last over?” Answers refer to the current innings. Ask for the weather to check refusal.
5. After the first online visit, turn off the network and reload. The last saved scorecard stays readable. Wait for a few deliveries, then restore connectivity. The catch-up message shows deliveries, runs and wickets since the last saved score. Wides count as deliveries and extras, without advancing the legal ball count.
6. Try the microphone in a browser with speech recognition. The bell enables in-tab wicket alerts and optional system notifications while the page stays open. Closed-browser Web Push is outside this build.

## Optional hosted model

Copy `.env.example` to `.env` for Compose. Set `LLM_API_KEY`, `LLM_MODEL` and the complete chat-completions endpoint in `LLM_URL`. Restart the service. For direct Python runs, export the same variables before starting the server. Never put credentials in the frontend, Git or submission text.

The default endpoint uses the OpenAI-compatible chat-completions format. Configure any compatible provider and model that returns a text message in `choices[0].message.content`. The footer reports recent valid model responses. Check for archived balls with `source="model"`, send a harmless chat message and ask a supported question after deployment.

| Feature | Configured provider | Without any provider |
| --- | --- | --- |
| Commentary | Asynchronous selection among ball-specific sentences | Immediate deterministic line |
| Ask | Choice among verified answer variants and refusal | Same stored facts and refusal rules |
| Chat | Local filter followed by a model decision. Outages return 503 | Local pattern filter only |
| Innings recap | Model selects three distinct recorded highlights | Deterministic ranked facts |

With a hosted provider, at 2.5 seconds per delivery, continuous generation can issue roughly 34,560 commentary requests per day, plus recaps, questions and chat. Review quotas and cost before leaving it on. The server sends ball facts, questions or chat text to the configured provider. It never includes account credentials in prompts. The opening 52 deliveries are local fixture history. Live generation starts with the next ball.

The local Ollama profile uses a JSON schema with a bounded list of choice IDs. The backend validates each ID before mapping it to an approved sentence. A real deployment still needs verification against the selected model.

## Environment

| Name | Default or behavior |
| --- | --- |
| PORT | 8080 for the primary |
| HOST | 0.0.0.0 |
| DB_PATH | data/match.db locally, /data/match.db in Docker |
| ADMIN_EMAIL, ADMIN_PASSWORD | Optional bootstrap. Use a fresh email and a secret of at least 12 characters before first startup. Existing users are never promoted. |
| KRIK_PORT | Host port for Compose, default 8080 |
| DATABASE_URL | Optional PostgreSQL connection string for Render or direct Python with the PostgreSQL driver. Takes precedence over DB_PATH. |
| LLM_API_KEY | Optional hosted model key. Docker uses bundled FLAN by default. Direct Python without a configured model uses deterministic fallbacks. |
| FLAN_MODEL_DIR | Docker sets /opt/flan. Local Python needs model weights and inference dependencies for this mode. |
| LLM_TRANSPORT | ollama selects the Ollama profile. off disables bundled FLAN. |
| LLM_URL, LLM_MODEL | See .env.example |
| REDIS_URL | Unset in standalone mode. The cluster override configures it. |

Fan passwords must be at least eight characters. Bearer sessions last seven days, and logout revokes the token. Treat the admin credentials as secrets. No admin account is created by default.

## Contract

The simulator owns match ID `demo`. In this table M means `/api/matches/demo`. All bodies are JSON. Use `Authorization: Bearer <token>` for protected routes.

| Request | Input and result |
| --- | --- |
| GET /api/health | {"status":"ok"} |
| POST /api/auth/signup | email, name, password → token, user |
| POST /api/auth/login | email, password → token, user |
| POST /api/auth/logout | Revokes the current token |
| GET /api/matches | matches array with id, seq, state, next |
| GET M/centre | Current innings, scorecard, chat, leaderboard, summary and the signed-in fan’s picks |
| GET M/balls?since=52 | Every ball after 52 in ascending order, inside balls |
| GET /ws?matchId=demo&since=52 | WebSocket upgrade. JSON events include type and ball events include integer seq |
| POST M/predictions | Signed in. innings and over are one-based integers. bucket is "0-5", "6-10" or "11+". Optional game guards against stale loops. |
| GET M/leaderboard | game and leaderboard, ordered by points, exact picks and user ID |
| POST M/chat | Signed in. text up to 280 characters |
| POST M/ask | question up to 240 characters → answer, source and seq |
| POST M/simulate | Admin only. Advances the demo by one random delivery. |

The WebSocket also carries chat, leaderboard, commentary and summary events. Filter by `type` before reading a ball. Add `&view=centre` for a scorecard snapshot after replay and after each new ball. The client gets its initial cursor from the centre endpoint. Loading all history with zero grows more expensive over time.

Invalid input returns 400, missing authentication 401, forbidden role 403, unknown match 404, late or duplicate pick 409, abusive chat 422, rate limit 429 and unavailable configured moderation 503.

## Checks

```sh
python -m unittest discover -s tests -v
node tests/client.mjs
python tests/fanout.py --url http://127.0.0.1:8080 --clients 50 --balls 12
```

The first two commands use isolated fixtures. The JavaScript check needs Node 20+ and Python on PATH. The third requires the running server and excludes events during connection setup. It measures server event timestamp to client receipt. Synchronize both clocks for a remote test. A loopback run is recorded in [evidence/localhost.json](evidence/localhost.json).

The browser check uses a disposable test account and a fresh demo. Run it against a local test instance.

```sh
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
```

To test only guest access on the public site, run `python tests/guest.py` after installing Playwright and Chromium. It uses a fresh mobile browser context, waits for a live score update and opens both scorecard tables. It creates no accounts or messages. You can also run [Public demo guest check](https://github.com/mayankraj033/Krikbuzz-Live/actions/workflows/public-demo.yml) manually.

## AI usage log

| Date (IST) | Work and AI assistance |
| --- | --- |
| 21 Dec 2026 | Mayank supplied the brief and created the GitHub repository. ChatGPT/Codex generated substantial parts of the simulator, API, UI, tests, Docker setup, documentation and GitHub workflows and helped publish the code. |
| 22 Dec 2026 | Mayank set up the Render service and connected Render and Neon. ChatGPT/Codex helped integrate bundled FLAN and PostgreSQL, check WebSocket delivery and replay, and prepare documentation and a signed-out browser check. |
| 23 Dec 2026 | ChatGPT/Codex updated the browser to keep replay and saved scores consistent, added a catch-up message and expanded tests for interrupted connections and offline reloads. |
| 24 Dec 2026 | ChatGPT/Codex added a regression test verifying that one fan hitting the chat limit leaves other fans free to post. |

The app uses models separately at runtime for commentary, answer selection, moderation and highlights. See [the model guardrails](ARCHITECTURE.md#how-does-ai-avoid-invented-numbers) for the validation rules. The development log records assistance and does not certify individual authorship or review of every line.

## Optional Redis profile

```sh
docker compose -f compose.yaml -f compose.cluster.yaml up --build
```

Open [the balanced endpoint](http://localhost:8090). Port 8080 remains the direct primary. Port 8090 distributes WebSocket connections between the two processes. Both need the same local volume. Only the primary writes. Run the fan-out script with port 8090 to test both hubs. The GitHub workflow runs the Redis, browser and load checks on push.

See [ARCHITECTURE.md](ARCHITECTURE.md) for ordering, locking, model guardrails and scaling. [DEPLOY.md](DEPLOY.md) contains the release instructions.
