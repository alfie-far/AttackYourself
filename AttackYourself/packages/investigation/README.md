# Investigation Episode 001 — The Misleading Permission

**Status:** executable offline research demonstration with a separate opt-in AWS permission lab.

**What this proves:** a synthetic World observation can be labelled cheaply, activate a *finite* investigation, produce concrete decisions and tool observations, revise a hypothesis on contradictory evidence, and terminate with a replayable journal. An interchangeable **scripted** strategy drives the decisions. **It does not prove autonomous LLM reasoning or genuine security control effectiveness.**

The [Lambda/S3 permission lab](lab/README.md) adds a separate operator-authorized path for real AWS configuration and an independent permission check. The commands below use synthetic fixtures.

## In-account AWS Investigation Unit

Deployable separately from AgentCore, the AWS unit consumes existing scoped CloudTrail request records around the clock, records daily findings and exports a findings stream. Its configuration, coverage and verification procedure are in the [AWS Investigation Unit guide](aws-runtime/README.md).

The independent `StackDescription` stack publishes an hourly, versioned S3 descriptor of direct Lambda functions and buckets in one selected CloudFormation stack. [Selection and reader instructions](aws-runtime/README.md#reading-a-cloudformation-stack-description)

The `HostedInvestigationDemo` stack checks a pinned synthetic alert snapshot after a reviewer signs the agent's proposed comparison. The case journal stores the prediction, approval and observed result for a fresh session. [How to read the six JSON files](../../../_bmad-output/solution-design-hosted-investigation/solution-design-hosted-investigation.md#reading-the-six-json-files) · [Packaging, binding and signed smoke procedure](hosted/README.md)

## Standing question across two World revisions

One synthetic question follows the order-worker Lambda execution role, `s3:GetObject` and the `lab-orders-example/*` object scope through two pinned policy revisions. Run it from this package with Node.js 22+. Choose a new trace directory with an existing parent.

```bash
mkdir -p .episodes
npm run demo:successor -- --out .episodes/standing-01
npm run replay:successor -- .episodes/standing-01
```

Revision 1 predicts denial under the fixture's SCP applicability assumption and cites both the identity Allow and SCP Deny. The revision notice leaves the seven-day reassessment date measured from closure intact. Confirmation that revision 2 removed that specific Deny opens one linked episode. The identity Allow persists, but the inventory covers only part of the policy boundary. The successor records the missing bucket policy coverage and request context and leaves effective access unresolved.

The executive allows three episodes across this World’s revisions and two source reads per episode, with a two-minute fixture deadline. The main sequence uses two episodes, four source reads and zero model calls. An early timer is declined. A due timer or a return fulfilling the recorded bucket-policy evidence request can open one successor, subject to the same budget. Matching the request requires its ID, question, revision, subject and pinned source record. The separate return fixture covers the bucket policy alone.

Each numbered JSON file publishes one hash-linked transition. Admission and the successor contract share an entry. A worker reserves and charges a source read before inquiry. A competing worker can see the reservation and leaves that read to its owner. A committed result records either the observation or the source failure. If recovery finds a reservation with an unknown outcome, it keeps the charge and closes that episode with its available evidence. An unavailable identity Allow leaves the denial prediction unresolved and the scoped Deny citation intact. To continue from the recorded fixture clock, including an admitted timer or evidence-return episode, use `npm run demo:successor -- --resume .episodes/standing-01`. Replay prints the recorded state from the trace directory alone. The experiment measures local lifecycle behavior under its authored clock and sources. Model quality and cost comparisons require a separate experiment.

## Lambda invocation boundary simulation

In this synthetic episode, the investigator asks whether an out-of-policy caller could start a Lambda-like handler and reach a harmless marker through the handler's fixture role. It reads the authored invocation policy, records a falsifiable prediction, then produces an approval request bound to the terminal journal hash. A separate offline runner evaluates the fixed caller and an approved-caller control.

From this package, use a fresh episode directory.

```bash
INVOCATION_RUN=.episodes/invocation-01
npm run lab:invocation -- investigate --out "$INVOCATION_RUN"
npm run replay -- "$INVOCATION_RUN/episode.jsonl"
```

The default investigation uses scripted decisions. To use Bedrock for the investigation, install the optional Bedrock SDK, configure your AWS inference credentials and append `--bedrock-model "$BEDROCK_MODEL_ID"` to the investigation command. This explicitly selects Bedrock to receive the two synthetic observations. Set `AWS_REGION` for inference if it differs from `ap-southeast-2`. The runner for the simulation itself uses an in-memory fixture and does not require AWS access.

Review `simulation-request.json` and the journal. When ready to approve the fixed simulation, supply the printed request digest in a second command.

```bash
npm run lab:invocation -- simulate --out "$INVOCATION_RUN" --approve '<printed digest>'
```

`simulation-result.json` reports whether invocation was accepted, the handler started, and the marker was reached for each caller. The runner checks its positive control before comparing the out-of-policy trace with the frozen prediction. The results show what happened under the authored fixture rules. A Bedrock run measures the model's decisions about those rules. A scripted run exercises the approval and replay workflow.

## First use (Node.js 22+, no dependencies or AWS account)

```bash
cd AttackYourself/packages/investigation
npm test
npm run demo
# Copy the printed journal path into:
npm run replay -- /path/to/episode.jsonl
```

`npm run demo` creates a new `.episodes/run-*/episode.jsonl` for each run. These untracked output directories are ignored by Git. You may choose an output path explicitly: `npm run demo -- --out /tmp/episode-001.jsonl`. An existing journal is **never overwritten**: remove or select a different path intentionally.

The demo shows all decisions in order, based on **recorded events** rather than a generated retrospective account. The normal run contains:

```text
01 episode.activated
02 episode.contextualised      [1 initial observation; no recalled memory]
03 episode.investigating
04 decision.proposed           HYPOTHESISE
05 hypothesis.recorded         revision 1: candidate
06 decision.proposed           OBSERVE
07 observation.requested       inspect_synthetic_scp
08 observation.received        obs-scp-deny-002
09 decision.proposed           REVISE
10 hypothesis.recorded         revision 2: rejected
11 decision.proposed           CONCLUDE
12 episode.concluding
13 episode.terminated          completed
```

The printed results include the actual decisions, evidence references, final status, tool-call count and confirmation that journal replay matches the live projection. **The default scripted demo makes no AWS calls, performs no Bedrock inference and runs no active probes.** The separate opt-in model demonstration can invoke Bedrock Converse but still uses only synthetic observation tools.

## Assertion-driven Bedrock investigations (optional)

The default `npm run demo` remains the offline scripted baseline. The new model-backed path uses the **same** Episode Controller and journal, with an optional **assertive loop** enforced for model demonstrations:

1. **Assert:** propose a candidate hypothesis and a specific condition that could falsify it.
2. **Probe:** request a permitted observation; the controller, not the model, validates the capability and records the response.
3. **Challenge:** revise the same proposition/falsifier against a newly acquired observation.
4. **Gate:** the controller prevents a premature `completed` outcome while hypotheses remain candidate/contested or lack acquired evidence.
5. **Conclude:** publish a bounded outcome, even if it is inconclusive; replay preserves the actual decisions and assertion checks.

The new journal events `assertion.checked` and `assertion.denied` show *why* a lifecycle transition passed or failed. These checks verify structural and procedural requirements, **not the semantic truth** of the underlying AWS claim.

### Offline model-port demonstration

`npm run demo:model-mock` uses a **deterministic mock, not a real LLM**. It makes four fixture decision calls and generates an independently replayable **16-event journal** including three assertion checks. No credentials, AWS SDK or cloud access are needed.

### Real Bedrock inference (explicit opt-in)

For live Bedrock inference, install optional AWS SDK support, configure an AWS identity authorised for the selected model and set the correct model ID or inference profile:

```bash
npm install
export AWS_REGION=ap-southeast-2
export BEDROCK_MODEL_ID='your-supported-model-or-inference-profile-id'
npm run demo:bedrock
```

Use `npm run demo:bedrock -- --structured` only if that model supports Bedrock Converse structured JSON outputs; the default path relies on explicit JSON instructions and strict local parsing. Bedrock calls incur model charges. The demo only releases a specifically authorised **synthetic World** to inference, and its only observation tool reads a static synthetic SCP fixture. It makes no real IAM/S3 calls. No AgentCore Runtime or AgentCore Memory service is involved yet.

The model may fail to complete the investigation or choose a poor action; the journal records that outcome. A passing mock test must not be presented as evidence of autonomous reasoning.

## Three cleanly separated responsibilities

| Component | File | What it does |
| --- | --- | --- |
| Cheap labelling | `src/labelling.mjs` | Deterministically classifies a sourced observation using a versioned, configurable ruleset. No inference about effective access. |
| Activation controller | `src/activation.mjs` | Matches the trigger label, suppresses duplicate activations within the controller, and produces a scoped episode mandate. |
| Episode controller | `src/episode.mjs` | Enforces World isolation, declared evidence, allowed tools, budgets, recorded decisions and terminal outcomes. The strategy can **propose**, never grant authority. |
| Strategy | `src/strategy.mjs` | An intentionally scripted, replaceable investigator using the data it sees, **not hidden fixture truth**. |
| Tool | `src/fixture-tools.mjs` | Read-only synthetic SCP observation, inaccessible without a permitted tool name and valid fixture scope. |
| Journal + replay | `src/journal.mjs` | Append-only hash-linked JSONL. Offline replay validates hashes and reconstructs state without running the investigator or tools. |
| Memory port | `src/memory.mjs` | Replaceable `recall(context)` interface. The default `NoMemory` returns no experiences. Memories are never accepted as supporting evidence by themselves. |

The fixture's identity-based `Allow` means **only that the synthetic statement declares an Allow**. The later *synthetic* SCP explicitly denies the same `s3:GetObject` action under a declared applicability assumption. The investigator rejects the original *possible-access* hypothesis for **those stated conditions**. A real AWS permission evaluation has many more dimensions. This is an epistemic correction demonstration, not an IAM evaluator.

### Journal versus memory

The journal is the authoritative record of the episode's actual decisions, observations and transitions. The memory port is a separate source of **contextual previous experience**, optionally retrievable before an episode. A future AgentCore Memory adapter can implement that port, but its summaries/reflections must not replace the journal, provide fresh evidence or grant permission. The episode contract is also independent of whatever AWS means by conversational “episodic memory”.

### Integrity and portability limits

- JSONL records have sequence numbers and SHA-256 predecessor hashes. This detects ordinary tampering/truncation and replay divergence, but **does not provide tamper-proof storage**: someone able to rewrite the entire file can recompute all hashes. Real deployments need trusted append-only storage/anchors.
- In-process trigger deduplication and journal `wx` file creation stop accidental repeats; this is **not distributed exactly-once delivery**. Persistent idempotency, transactional claims, queues and leases are future work.
- Controller deadline racing bounds the wait for a response, but JavaScript cannot forcibly stop a non-cooperating tool that ignores cancellation. Real connectors must enforce independent timeouts, IAM, resource scope and cancellation. The synthetic demo's only connector is read-only and synthetic.
- Source `kind`/timestamps are provenance **declarations**, not cryptographic attestation. Do not accept untrusted claims as verified AWS observations.
- The package is independent of the deployed `AdversaryAgent`. In the synthetic demo, `worldRef` refers to the same `lambda-descriptor-lab@1` educational World concept as the existing semantic-world example, but this experiment does not replace or import that existing module. A shared `world-core` extraction is future work.
- The local JSONL journal may include sensitive observations when using live adapters. Avoid real secrets and implement deliberate redaction, access controls and retention before connecting live sources.

## Test cases

`npm test` covers deterministic labels, trigger deduplication, event provenance, successful episode replay, denied tools, invalid hypotheses, cross-World leakage, decision/tool/time budgets, tool failures, invalid strategy output, journal overwrite prevention, optional memory isolation, and journal tampering/truncation.

## Next experiments

1. Evaluate the **model-backed** strategy on held-out synthetic Worlds with frozen observations; report unsupported assertions, decision costs, and correctness of hypothesis revision.
2. Add optional **AgentCore Memory** recall and compare investigator performance with and without memory on held-out Worlds. Never use recalled knowledge as current evidence.
3. Extract a reusable World SDK and develop streamed observation/activation adapters, using the independently governed AWS lab observations as a starting point.
4. Add signed/anchored journal persistence and controlled replay fixtures for independent evaluators.

Related architecture: `docs/architecture/INVESTIGATION-EPISODES.md`, `docs/architecture/SEMANTIC-WORLD-EXPERIMENT.md` and `docs/architecture/AGENTIC-COGNITION.md` (paths relative to the repository root).
