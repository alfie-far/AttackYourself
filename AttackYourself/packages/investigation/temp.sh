ADMIN_PROFILE=default
VERIFIER_PROFILE=ay-firstlab-verifier

aws configure set role_arn \
  arn:aws:iam::610034861450:role/ay-iam-lab-firstlab-verifier \
  --profile "$VERIFIER_PROFILE"

aws configure set source_profile "$ADMIN_PROFILE" \
  --profile "$VERIFIER_PROFILE"

  
SCOPE=(--account 610034861450 --region ap-southeast-2 --lab-id firstlab --scenario allowed)
MODEL=amazon.nova-pro-v1:0
OUT=".episodes/firstlab-allowed-$(date -u +%Y%m%dT%H%M%SZ)"

node lab/run.mjs investigate "${SCOPE[@]}" \
  --authorize investigate/610034861450/ap-southeast-2/firstlab/allowed \
  --observer-profile "$ADMIN_PROFILE" \
  --model-id "$MODEL" --release-model "$MODEL" \
  --out "$OUT" | tee "$OUT.investigation.json"

npm run replay -- "$OUT/episode.jsonl"