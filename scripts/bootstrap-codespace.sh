#!/usr/bin/env bash
set -eo pipefail

cd "$(git rev-parse --show-toplevel)"
investigation="AttackYourself/packages/investigation"

# The investigation package requires Node.js 22 or newer.
if ! node -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 22 ? 0 : 1)' 2>/dev/null; then
  nvm_script="${NVM_DIR:-$HOME/.nvm}/nvm.sh"
  if [[ ! -s "$nvm_script" ]]; then
    echo "Install Node.js 22 or newer, then rerun this script." >&2
    exit 1
  fi
  source "$nvm_script"
  nvm install 22
  nvm use 22
fi

npm ci --include=optional
npm --prefix "$investigation" ci --include=optional

test -f .agents/skills/bmad-agent-architect/SKILL.md || {
  echo "Winston's skill is missing. Check that this branch contains PR #15." >&2
  exit 1
}

./node_modules/.bin/codex --version
npm --prefix "$investigation" run demo:successor
