# Release checklist

## Render with Neon PostgreSQL

The public service is [Krikbuzz Live](https://krikbuzz-live-uem6.onrender.com/). Build the root Dockerfile from main. Select one free instance, keep the default command and use `/api/health` for health checks. The bundled FLAN-T5 model needs no external key. Model weights are downloaded during the image build.

1. Use a dedicated PostgreSQL database near the service. Apply `postgres.sql` as the owner and grant a separate app role read/write access to these tables and their sequences. For a new empty database the server can alternatively initialize the schema if its role has permission.
2. Store the PostgreSQL URI as `DATABASE_URL` in the service environment. Keep credentials out of source control and build logs. An unset URL uses the local SQLite path. Local SQLite files on the free web service are temporary.
3. Deploy the latest main commit. Check `/api/matches/demo/centre` for `storage=postgres` and `aiStatus=ready` after several deliveries. Run `python tests/verify_live.py https://krikbuzz-live-uem6.onrender.com` with the Python dependencies installed.
4. To exercise the restart test locally use a disposable PostgreSQL database, install `requirements-render.txt`, export `TEST_DATABASE_URL` and run `python -m unittest discover -s tests -v`. The test creates and removes its own schema. Set `TEST_FLAN_DIR` to a directory prepared with `python fetch_model.py /tmp/flan` for bundled inference tests.

A free instance can sleep when idle and pause deliveries. Watch the database storage and compute quotas. The historical replay endpoint returns the entire requested range, so always keep a cursor. There is no automatic deletion of archived deliveries.

## Alternative Mac shortcuts for Railway

Run these from the extracted project. The first command installs the two CLIs through Homebrew. The next commands are independent.

```sh
brew install gh railway
bash publish.sh github
bash publish.sh deploy
```

- The GitHub command opens a browser if you need to sign in. Read the account name and public destination before typing PUBLIC. It creates a fresh repository and pushes the committed main branch. If an earlier GitHub token lacks workflow access, use `gh auth refresh -h github.com -s workflow` and rerun the GitHub command.
- The deployment command requires a running Docker Desktop for the test container. It asks you to review billing before creating Railway resources. Type DEPLOY only if you agree to the hosting costs. It uses a public match-api service, a private match-model service and a persistent volume. The entrypoint prepares the mount then drops to UID 10001. There is no model API key. Only the match API needs a public domain. Model downloads can take time. Keep the private service private.
- The script uploads a snapshot of the committed branch. Later pushes do not automatically deploy. Reuse this extracted folder to deploy later changes. It remembers its staging path under .git/krikbuzz-release. If creation fails after Railway accepts a request, check your dashboard before retrying. Do not create duplicate services. The deployment step does not connect paid plans or guarantee an uptime period.
- The final check uses 50 WebSockets across 12 full deliveries and verifies reconnect order, the archived score and a model-backed answer. The fan-out clock must be synchronized. To retest without redeploying, run `python tests/verify_live.py https://YOUR_PUBLIC_HOST` with the project requirements installed.
- No contest form is submitted. Check your event’s AI assistance rules before making a personal declaration.

## Manual GitHub setup

The archive includes local Git history. Extract the whole directory including hidden files. Review the code and tests before making the project public. The contest asks for a new public repository created after 21 December 2026, 12 AM IST.

Create an empty repository named Krikbuzz-Live in your GitHub account without initializing extra files. From the extracted folder, replace YOUR_USERNAME with the real handle and run

```sh
git status
git log --oneline
git remote add origin https://github.com/YOUR_USERNAME/Krikbuzz-Live.git
git push -u origin main
```

Check that README.md, ARCHITECTURE.md, the workflow and the tests are visible. The example environment file is intentionally empty of secrets. Do not upload a real .env file, the database or credentials.

## Manual alternative with a hosted model

Use one always-on, WebSocket-capable Docker service bound to the repository. One replica must own the simulator. Do not scale the primary horizontally. The optional second hub is intended for a shared-volume Docker host.

1. Build the included Dockerfile. Keep its default start command. The server listens on 0.0.0.0 and uses the PORT environment variable.
2. Mount persistent storage at /data, writable by UID 10001. Set DB_PATH to /data/match.db. SQLite must also be able to create its WAL and shared-memory files in the same directory.
3. Set LLM_API_KEY, LLM_URL and LLM_MODEL in the host's secret settings. If admin access is required, set ADMIN_EMAIL and ADMIN_PASSWORD before first boot. Never send the admin password to public testers.
4. Enable HTTPS and WebSocket upgrades on /ws. Use /api/health as the health check. Disable idle sleep and keep the service funded through 31 January 2027. Monitor storage, quota and errors. A health check alone cannot prove that the simulator is advancing.
5. Open the public URL in a signed-out browser. Confirm that two consecutive score changes arrive and that your first delivery survives a restart. Check that the public feed contains model-sourced commentary and that the chat filter and question endpoint work.

## Verify before submitting

Use the actual public URL in place of the example below. Run load checks only against your own service. Compare results using a synchronized client clock.

```sh
export BASE_URL=https://YOUR_PUBLIC_HOST
curl -fsS "$BASE_URL/api/health"
curl -fsS "$BASE_URL/api/matches"
python tests/fanout.py --url "$BASE_URL" --clients 50 --balls 12
```

The included load result was collected on localhost. Rerun after deployment. Check the mobile page, reconnect, test account and AI output separately. Verify the browser and Redis workflow on your repository before relying on those checks.

## Three-line project description

Krikbuzz Live streams a simulated T20 with a mobile scorecard, ball-by-ball commentary and ordered replay after a disconnect.  
Fans can pick the next over’s run range, follow a live leaderboard and chat with rate limits and moderation.  
Ask the Match answers from recorded deliveries, with constrained AI responses, voice input and an offline scorecard.

