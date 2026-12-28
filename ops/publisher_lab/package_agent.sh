#!/usr/bin/env bash
# Run after npm ci and npm run build in the agent package. Only the isolated entry goes in this ZIP.
set -euo pipefail
out=$(realpath "$1")
test ! -e "$out"
cd "$(dirname "$0")/../../AttackYourself/app/AdversaryAgent"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
build=(node_modules/.bin/esbuild --platform=node --target=node22 --bundle --minify)
"${build[@]}" publisher.ts --format=esm --outfile="$stage/index.js" \
  '--banner:js=import {createRequire} from "node:module";const require=createRequire(import.meta.url);'
# The AgentCore HTTP server dynamically requires these two plugins.
for mod in @fastify/sse @fastify/websocket; do
  "${build[@]}" "$(node -p "require.resolve('$mod')")" --format=cjs \
    --outfile="$stage/node_modules/$mod/index.js"
done
cd "$stage"
printf '%s\n' '{"type":"module"}' > package.json
zip -Xqr "$out" index.js package.json node_modules
