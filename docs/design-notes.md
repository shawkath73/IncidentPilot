# Design notes and interview questions

**Why a human approval step?** Automated remediation can break production (for example blocking a public
website). The agent proposes and explains; a person approves. The audit log records who did what and when.

**Why a deterministic re-scan?** An LLM saying "fixed" is not evidence. The same check that found the problem
must pass afterwards. This mirrors the execution-verified design of my Code Agent project.

**How is the agent kept safe?** Allowlisted tools only; arguments must name exactly the resource in the finding;
invalid plans are rejected before anything runs; `escalate_to_human` is always available; the sandbox refuses to
create AWS clients unless the mock is active and uses fake credentials.

**Why RAG here?** Policies are specific to the organisation (the intentional public bucket). The model cannot
know them, so retrieval supplies them at decision time instead of fine-tuning.

**Why test keyword vs vector retrieval?** To check that embeddings earn their cost rather than assume it.

**What fails if Gemini or the database is down?** Retrieval failure is caught and logged and planning continues
without documents (flagged). Planner failure returns `plan_failed`. Nothing is applied without approval.

**What would change for real AWS?** Read-only scan role plus a separate, narrowly scoped fix role, per-action
approvals with identity, persisted audit log, retries and idempotency, dry-run mode, and rate limiting per user.

**Known weak spots:** in-memory state, tiny corpus, no auth, single worker, simulated environment.
