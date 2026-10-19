# Failure, Blocker, & Human-Input Handling Protocol

## 1. The Autonomous Boundary
The workflow operates autonomously end-to-end. Human review checkpoints, manual approvals, and human commit gates are strictly eliminated. A human is engaged *only* when an agent encounters a decision that is not purely objective, requires subjective judgment, needs additional context, or otherwise requires user input.

## 2. Tri-State Verification Outcomes
- **`CONFIRMED`:** Deterministic reproduction proof established (`exit 1` pre-patch, `exit 0` post-patch). Advances autonomously to planning/implementation.
- **`UNVERIFIED`:** Reproduction fails to trigger or is non-deterministic. Dropped from implementation without human intervention and cataloged in the final report.
- **`BLOCKED`:** Missing external dependencies, credentials, or unresolvable environment constraints. Pauses on this item and queries the user.

## 3. Strict Human-Input Gating Criteria
Execution pauses to ask the user exclusively under these conditions:
1. **Subjective Judgment / Non-Objective Decisions:** Tradeoffs between conflicting user-facing behaviors or product preferences where no testable objective standard exists.
2. **Missing Required Context:** Unstated business requirements, missing API keys, inaccessible database configurations, or ambiguous specifications. *Agents never guess.*
3. **Explicit User-Input Requests:** Actions where the user explicitly demanded interactive confirmation.

## 4. State-Managed Pause-and-Resume Protocol
When a human query is triggered:
1. **Interception & Serialization:** The active agent pauses, and the complete execution snapshot (state memory, AST map, active finding ID, step index) is serialized to durable storage (SQLite/JSON).
2. **Context Delivery Payload:** A structured question modal (`ask_question`) is presented to the user with the exact decision point, context, and actionable options.
3. **Resumption:** Upon user input, the Orchestrator injects the user's decision into the serialized checkpoint and resumes the agent loop without losing prior progress.
