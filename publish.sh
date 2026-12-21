#!/bin/bash
# This script is deliberately interactive. It never submits a contest entry.
set -euo pipefail
cd "$(dirname "$0")"
action="${1:-github}"
case "$action" in
  github|deploy|all) ;;
  *) echo 'Use bash publish.sh github, deploy or all'; exit 2;;
esac
test -d .git || { echo 'Please extract the complete archive, including .git.'; exit 1; }
if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
  echo 'Tracked files changed. Review and commit the intended changes before publishing.'
  exit 1
fi
if [[ "$(git branch --show-current)" != main ]]; then echo 'Switch to the project main branch first.'; exit 1; fi
if git ls-files | grep -Eq '(^|/)(\.env|.*\.pem|.*\.db|.*\.key)$'; then
  echo 'Sensitive files are tracked. Review repository history first.'
  exit 1
fi
export GH_HOST=github.com
if [[ "$action" == github || "$action" == all ]]; then
  command -v gh >/dev/null || { echo 'Run brew install gh first.'; exit 1; }
  gh auth status --hostname github.com >/dev/null 2>&1 || gh auth login --hostname github.com --web --git-protocol https --scopes workflow
  owner="$(gh api user --jq .login)"
  repo="$owner/Krikbuzz-Live"
  if git remote get-url origin >/dev/null 2>&1; then
    case "$(git remote get-url origin)" in
      "https://github.com/$repo"|"https://github.com/$repo.git"|"git@github.com:$repo.git") ;;
      *) echo 'A different origin already exists. Nothing was changed.'; exit 1;;
    esac
    if [[ "$(gh repo view "$repo" --json visibility --jq .visibility)" != PUBLIC ]]; then
      echo 'Existing repository is not public. Review it in GitHub first.'; exit 1
    fi
  else
    printf 'Create a PUBLIC repository at https://github.com/%s and publish all main branch commits? Type PUBLIC to proceed. ' "$repo"
    read -r permission
    [[ "$permission" == PUBLIC ]] || exit 1
    gh repo create "$repo" --public --source=. --remote=origin
  fi
  git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push -u origin main
  printf 'Repository https://github.com/%s\n' "$repo"
fi
if [[ "$action" == github ]]; then exit 0; fi
command -v railway >/dev/null || { echo 'Run brew install railway first.'; exit 1; }
command -v docker >/dev/null || { echo 'Install Docker Desktop for the verification step.'; exit 1; }
docker info >/dev/null || { echo 'Start Docker Desktop before deployment.'; exit 1; }
railway whoami || railway login
echo 'This creates two Railway services and a database volume. Hosting and CPU inference may incur ongoing charges.'
echo 'Review your account budget first. The model service stays private. The API receives a public HTTPS address.'
printf 'Type DEPLOY to proceed. '
read -r permission
[[ "$permission" == DEPLOY ]] || exit 1
# Keep linked state outside the Git working tree. Only committed sources are deployed.
state="$PWD/.git/krikbuzz-release"
if [[ ! -f "$state" ]]; then
  mktemp -d "$HOME/krikbuzz-release.XXXXXXXX" > "$state"
fi
stage="$(cat "$state")"
[[ "$stage" == "$HOME"/krikbuzz-release.* && -d "$stage" ]] || exit 1
mkdir -p "$stage/app"
git archive HEAD | tar -xf - -C "$stage/app"
cd "$stage/app"
if [[ ! -e ../project ]]; then
  railway init --name Krikbuzz-Live
  touch ../project
fi
railway status
if [[ ! -e ../api ]]; then
  railway add --service match-api
  touch ../api
fi
railway service match-api
if [[ ! -e ../volume ]]; then
  railway volume add --mount-path /data
  touch ../volume
fi
if [[ ! -e ../model ]]; then
  railway add --service match-model
  touch ../model
fi
railway service match-api
railway variable set --service match-api --skip-deploys PORT=8080 RAILWAY_RUN_UID=0 DB_PATH=/data/match.db LLM_TRANSPORT=ollama LLM_URL=http://match-model.railway.internal:11434/api/chat LLM_MODEL=qwen2.5:0.5b
railway up deploy/ollama --path-as-root --service match-model --ci
railway up --service match-api --ci
if [[ ! -s ../url ]]; then
  railway domain --service match-api --port 8080 --json > ../domain.json
  python3 - ../domain.json > ../url <<'PY'
import re,sys
from pathlib import Path
domains=set(re.findall(r'[a-z0-9-]+\.up\.railway\.app',Path(sys.argv[1]).read_text()))
if len(domains)!=1:
    sys.exit('Check the generated domain in the Railway dashboard.')
print('https://'+domains.pop())
PY
fi
url="$(cat ../url)"
echo "Testing $url"
docker build -t krikbuzz-checks:local .
docker run --rm --entrypoint python -v "$PWD/tests:/checks:ro" krikbuzz-checks:local /checks/verify_live.py "$url"
echo "Verified URL $url"
echo 'Confirm the services stay awake and storage persists through 31 January. No contest form has been submitted.'
