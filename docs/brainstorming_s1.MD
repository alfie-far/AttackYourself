. The architectural hypothesis
I would split the system into three distinct levels.
Level 0 — Deterministic perception and control
Normalisation, event classification, activation policies, scope enforcement, validation and budgets. No LLM required for ordinary operations.
Level 1 — Lightweight cognitive coordinator
A small, potentially quantised in-memory language model handles question decomposition, evidence organisation, retrieval planning, routine decisions and requests for deeper reasoning.
Level 2 — Deep investigative reasoner
A more capable Bedrock model handles difficult causal reasoning, competing hypotheses, subtle IAM semantics, contradictory evidence and complex investigative planning.
The lightweight coordinator would not be a less expen

The lightweight coordinator would not be a less expensive replacement for the deep model. It would be responsible for deciding which cognitive work needs deeper reasoning and preparing the relevant context for it.
But I wouldn't allow the coordinator to be the sole judge of whether deeper reasoning is necessary. A misjudgement there could cause the investigator to confidently overlook a significant security finding.
The independent controller must retain the ability to force escalation, override a model's proposed completion or terminate an episode.
This makes the central research question measurable:
Can a small model plus selective deep reasoning investigate as accurately as an always-on large model, at lower cost and with better operational discipline?



2. The investigation workflow I would design
Our current implementation is essentially a sequence of model decisions:
HYPOTHESISE → OBSERVE → REVISE → CONCLUDE
That's a useful primitive, but a proper Investigation Unit needs richer behaviour. For example, one observation may support three competing hypotheses, and retrieving the right documentation may be more useful than immediately calling another AWS API.
I would introduce a Question Agenda and an Inquiry Planner inside each bounded episode.


The interesting difference is that the investigator no longer has to proceed through one predetermined cognitive sequence. It maintains an evolving set of questions and chooses what information to acquire next.
Example: our Lambda/S3 laboratory
Suppose the investigator sees that Lambda A uses Role B, and Role B has an identity-based Allow for s3:GetObject.
The Inquiry Planner could create a question agenda:
The investigator might resolve the first question cheaply. It might need the deep model for the fourth. It might legitimately terminate inconclusively if it cannot establish the necessary request context.
The unit should optimise for reducing relevant uncertainty, not for producing the greatest number of tool calls or the quickest confident answer.
That principle is already present in docs/architecture/AGENTIC-COGNITION.md; I'd make it operational in the new design.


RAG should be an evidence-retrieval architecture, not just vector search
This is probably the most consequential architectural decision.
I would not dump every World observation, AWS policy and previous episode into one vector database and call that the investigator's memory.
We need different retrieval mechanisms because the information has different meanings and guarantees.
For example, when investigating IAM effective access, a query like “Which current policy statements apply to this exact role and object?” needs precise resource relationships and policy details. Embedding similarity alone would be the wrong primary mechanism.
But a question like “How does a permissions boundary interact with a resource-based policy for an assumed role?” is well suited to reference-document retrieval.
And “Have previous investigations encountered this type of contradictory policy evidence?” belongs to episodic memory.
Amazon Bedrock Knowledge Bases supports retrieval with metadata filtering and reranking, while AgentCore Memory offers semantic and episodic memory capabilities. Both are possible adapters, but they solve different problems.


dependent controller must retain the ability to force escalation, override a model's proposed completion or terminate an episode.
This makes the central research question measurable:
Can a small model plus selective deep reasoning investigate as accurately as an always-on large model, at lower cost and with better operational discipline?
2. The investigation workflow I would design
Our current implementation is essentially a sequence of model decisions:
HYPOTHESISE → OBSERVE → REVISE → CONCLUDE
That's a useful primitive, but a proper Investigation Unit needs richer behaviour. For example, one observation may support three competing hypotheses, and retrieving the right documentation may be more useful than immediately calling another AWS API.
I would introduce a Question Agenda and an Inquiry Planner inside each bounded episode.
Investigation Mandate
Question, World snapshot, permitted scope, budgets
Context Assembly
Current observations, relevant knowledge, previous experience
Inquiry Planner / Lightweight Coordinator
What is unknown? Which inquiry would distinguish competing explanations?
Evidence Acquisition
RAG and authorised read-only tools
Deep Reasoning
Competing hypotheses and complex interpretation
Epistemic Update + Independent Validation
What changed in our understanding? Which claims are actually supported?
Continue, Escalate, Defer or Terminate
Governed by evidence sufficiency and episode limits
The interesting difference is that the investigator no longer has to proceed through one predetermined cognitive sequence. It maintains an evolving set of questions and chooses what information to acquire next.
Example: our Lambda/S3 laboratory
Suppose the investigator sees that Lambda A uses Role B, and Role B has an identity-based Allow for s3:GetObject.
The Inquiry Planner could create a question agenda:
The investigator might resolve the first question cheaply. It might need the deep model for the fourth. It might legitimately terminate inconclusively if it cannot establish the necessary request context.
The unit should optimise for reducing relevant uncertainty, not for producing the greatest number of tool calls or the quickest confident answer.
That principle is already present in docs/architecture/AGENTIC-COGNITION.md; I'd make it operational in the new design.
3. RAG should be an evidence-retrieval architecture, not just vector search
This is probably the most consequential architectural decision.
I would not dump every World observation, AWS policy and previous episode into one vector database and call that the investigator's memory.
We need different retrieval mechanisms because the information has different meanings and guarantees.
For example, when investigating IAM effective access, a query like “Which current policy statements apply to this exact role and object?” needs precise resource relationships and policy details. Embedding similarity alone would be the wrong primary mechanism.
But a question like “How does a permissions boundary interact with a resource-based policy for an assumed role?” is well suited to reference-document retrieval.
And “Have previous investigations encountered this type of contradictory policy evidence?” belongs to episodic memory.
Amazon Bedrock Knowledge Bases supports retrieval with metadata filtering and reranking, while AgentCore Memory offers semantic and episodic memory capabilities. Both are possible adapters, but they solve different problems. ￼
My proposed RAG pipeline
Two important details:
Retrieval must be World-aware. A previous policy from yesterday is not evidence of the effective permissions today. The system needs to preserve provenance, revision, effective time and source completeness.
Context assembly must preserve traceability. A compact summary supplied to an LLM should retain references to the original source observations. Otherwise compaction could quietly convert an uncertain interpretation into an apparently authoritative fact.
For a first implementation, I'd start with a simple repository-local knowledge corpus and structured World queries. We can introduce a managed vector index when actual retrieval complexity justifies it.
4. The compact in-memory model: a cognitive dispatcher
There are two related ideas worth distinguishing.
Model compression means using a smaller model, often with quantised weights, so it can run efficiently in RAM.
Context compaction means reducing the information supplied to a model while preserving relevant knowledge and references.
I'd investigate both, but they belong to different layers.
For the compact model, imagine a 1B–3B parameter instruction model, potentially quantised to 4-bit weights. The exact memory and latency depend on the model, its runtime and its context size.
Its job would be deliberately narrow.
Small model — coordinator
Routine cognitive operations
Classify the information need
Draft retrieval queries
Select relevant observations
Propose the next inquiry
Produce compact evidence briefs
Request escalation
Large model — investigator
High-complexity reasoning
Compare competing explanations
Interpret interacting constraints
Resolve contradictions
Evaluate causal relationships
Identify missing falsifiers
Propose evidence-qualified conclusions
Research into tool-call model routing provides some support for experimenting with this division. Microsoft's 2026 Switchcraft work reported substantial cost reductions using a specialised lightweight router, although its benchmark results are not proof that the same approach will work for security investigations. ￼
What should trigger escalation?
I'd initially use an explicit routing policy combining deterministic signals with recommendations from the small model.
For example, escalate when newly acquired evidence contradicts a supported hypothesis, when several independent IAM constraints interact, when an important evidence gap cannot be resolved, or when the consequences of an incorrect conclusion exceed the permitted risk threshold.
The coordinator could emit something like:
This would be an application-defined proposal, not an instruction granting the model any additional AWS authority.
The controller would validate the request and check the remaining cost, scope and time budgets.
Where would the small model run?
I'd compare three deployment approaches.
AWS has published examples of running quantised small language models with llama.cpp in Lambda containers, but it's a workload that needs careful memory and latency benchmarking. ￼
I'd prototype the logical coordinator with a small Bedrock model first, then replace the model adapter with a genuinely local in-memory SLM.
That way we can measure the value of hierarchical cognition before investing in model-serving infrastructure.
Also, Bedrock Intelligent Prompt Routing is worth studying as a comparison, but its documented routing is model-family-oriented and does not use our application-specific investigation outcomes. It would not replace our evidence-aware escalation policy. ￼
5. Context engineering: what the larger mind should actually receive
I wouldn't send the deep investigator the full event history.
I'd construct a bounded Investigation Context Package containing the mandate, active hypotheses, known contradictions, relevant evidence references, unresolved questions and remaining budgets.
For example:
The larger model can request the actual underlying evidence if the brief is insufficient. It shouldn't be forced to reason from a lossy summary.
This suggests three complementary techniques:
Selection: retrieve only relevant evidence.
Compaction: summarise narrative context without changing authoritative state.
Rehydration: retrieve original observations and documents on demand.
The governing rule would be: compact explanations, never silently compact away the evidence needed to validate a conclusion.
6. Persistent memory and the cognitive feedback loop
I'd treat memory as a separate research track, not something we automatically turn on.
We already distinguish the Journal from AgentCore Memory. I'd extend that distinction:
The fascinating possibility is that our small coordinator could retrieve lessons from previous investigations and use them to improve question selection.
But a memory saying “checking bucket policy was useful last time” is a strategy hint, not a reason to assume the bucket policy is relevant or unchanged in the present World.
I'd also avoid allowing the small model to continuously rewrite its own procedural guidance based on its unverified conclusions. Any adaptation should be versioned and independently evaluated.
7. How we prove this architecture is worthwhile
Before BMAD turns this into epics, we should establish the central experiment.
Run the same frozen Worlds and investigation mandates under three cognitive strategies:
We should also vary retrieval independently: structured evidence only, structured evidence plus reference RAG, and then episodic memory.
Otherwise, if the hierarchical system performs better, we won't know whether the improvement came from model routing, RAG or memory.
Our core measurements should be correctness against independently established outcomes, unsupported assertion rate, safe-stop behaviour, cost per successful investigation, latency, token consumption and tool-call efficiency.
8. What I'd bring to BMAD first
I wouldn't ask Codex to implement the complete architecture yet.
I'd first produce a proposal named:
Investigation Cognitive Kernel — Technical Design v0.1
Its deliverables would be:
This gives BMAD enough structure to turn the agreed architecture into coherent epics and small implementation stories, while preserving room to experiment.
The existing docs/architecture/INVESTIGATION-EPISODES.md and docs/architecture/AGENTIC-COGNITION.md should be our starting point, not replaced by another set of competing concepts



