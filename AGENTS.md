# Repository guidance

The product thesis and architecture are in
[`docs/PRODUCT-VISION.md`](./docs/PRODUCT-VISION.md) and
[`docs/REFERENCE-ARCHITECTURE.md`](./docs/REFERENCE-ARCHITECTURE.md).
Use [`docs/domain/GLOSSARY.md`](./docs/domain/GLOSSARY.md) for canonical terms;
World, cognition and plan designs are in [`docs/architecture/`](./docs/architecture/).
Do not mistake these proposals for implemented services. The development lifecycle
principles are in [`docs/SDLC.md`](./docs/SDLC.md). Treat these as intent and
direction; do not describe planned components as implemented. The repository
status and useful commands are summarized in [`README.MD`](./README.MD).

For work under [`AttackYourself/`](./AttackYourself/), also follow its
[`AGENTS.md`](./AttackYourself/AGENTS.md), which contains detailed AgentCore
configuration and infrastructure guidance.

## Architecture and safety

- Keep the model's role separate from the execution boundary: the model may
  propose actions, but only explicitly exposed, narrowly scoped tools may act.
- Do not add generic shell, AWS CLI, or unrestricted AWS SDK access as an
  attack capability. Prefer purpose-built tools with validated inputs and
  least-privilege identities.
- Do not deploy, modify AWS resources, or run adversarial security actions
  against live targets without explicit user authorization and a clearly
  scoped target. Prefer isolated, tagged simulation resources.
- Treat policy enforcement, authorization, validation, and deployment gates
  as deterministic controls. Model output is not authorization.
- Keep assessment claims tied to execution results and preserved evidence;
  distinguish observed behavior from hypotheses and avoid unsupported
  aggregate scores.
- Never add credentials or other secrets to tracked files. Use the existing
  ignored local environment files where needed.

## Development and verification

- The repository has no root package manifest. Work from the relevant package
  directory; do not install dependencies at the repository root.
- For agent changes, run `npm ci` and `npm run build` from
  `AttackYourself/app/AdversaryAgent/`.
- For CDK changes, run `npm ci`, `npm test`, and `npm run build` from
  `AttackYourself/agentcore/cdk/`.
- For AgentCore JSON changes, read the matching definitions under
  `AttackYourself/agentcore/.llm-context/` and run `agentcore validate` from
  `AttackYourself/`.
- Prefer small, reviewable changes. Update relevant docs and tests alongside
  behavior changes; deterministic checks are authoritative for correctness
  and policy.

## Commit workflow

- When the user requests repository changes, you may commit the completed
  work, push a task branch and open or update a PR against `main` without
  asking for separate approval. Follow any instructions to use a different
  base branch, keep the work local or provide only a patch.
- This permission covers the requested work through PR review. It does
  not authorise merging, pushing directly to `main` or deploying.
- The user may explicitly delegate a merge and its deployment together
  for a defined task and AWS target. Check the reviewed commit, required
  approvals and passing checks before merging. For the inventory collector,
  follow the [release guide](./ops/observer/README.md). Verify the AWS result
  independently before calling the task complete. Keep any corrective PRs
  within the delegation. Never bypass branch protections or infer permission
  to change IAM, workflows or infrastructure from a code release.
- Before committing, inspect the full worktree and index, review the exact
  diff, and run the relevant checks. Commit only changes within the stated
  scope that belong to the current task.
- Never use `git add -A` or include unrelated, pre-existing, or unrequested
  changes. If unrelated or pre-existing changes are staged, do not commit;
  ask the user to resolve the index first.
- Use one focused [Conventional Commit](https://www.conventionalcommits.org/)
  subject in `type(scope): imperative summary` form, such as
  `docs(agent): document commit workflow`. Do not amend commits unless
  explicitly requested.
- Include the repository's required co-author trailer in commit messages.

<!-- bmad:context -->
<!-- Verified 2026-12-02 against 4c36cb1. Managed by bmad-project-context. Keep handwritten guidance outside these markers. -->

## BMad development workflow

- Before changing behaviour, use the smallest spec that captures the intended
  outcome, scope, constraints and verifiable acceptance criteria. Reuse the
  existing story or request when it already covers them.
- Link to the relevant architecture and glossary entries. Check the spec
  against current code and tests, and surface unresolved conflicts before
  implementing the affected behaviour.
- For BMad implementation of a bounded story, use `bmad-build`. Run the
  applicable repository checks and report which acceptance criteria were
  verified and which still need evidence.
- Use the output directory configured in `_bmad/config.toml` for BMad planning
  artefacts.
- Apply the Architecture and safety and Commit workflow rules above to BMad
  steps that call for deployment, changes to AWS resources, commits or PRs.

<!-- /bmad:context -->
