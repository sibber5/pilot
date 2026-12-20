# Failure, Blocker, & Human-Input Handling Protocol

## 1. The Autonomous Boundary & Action Reversibility Taxonomy
The workflow operates autonomously end-to-end for all reversible, non-destructive actions. Manual code review gates and human review bottlenecks are replaced by an adversarial 4-gate multi-agent verification system. A human is engaged strictly under formal Human-in-the-Loop (HITL) approval gates determined by operational reversibility, subjective domain ambiguity, or missing business context.

### 1.1 Taxonomy of Action Reversibility
Grounded in empirical verification and safety research ([`docs/agent_architecture/verification_and_safeguards.md`](../../docs/agent_architecture/verification_and_safeguards.md#L181-L200), Section 3.1), all agent tool invocations and workflow operations are partitioned into three explicit operational tiers:

| Operational Tier | Definition & Blast Radius | Approval Policy | Concrete Operations |
| :--- | :--- | :--- | :--- |
| **Tier 1: Autonomous (Reversible)** | Operations with zero blast radius outside the local agent workspace; trivial rollback via Git worktree discard. | **100% Autonomous.** Execute without human interruption or confirmation modals. | Reading files, searching AST indices, creating local scratch files, running non-destructive reproduction and regression tests, generating atomic Git commits on isolated local integration/feature branches (`workflow/candidate-fixes`). |
| **Tier 2: Conditional Gate (Medium Risk)** | Actions that consume significant compute, modify shared project configuration, or install external dependencies. | **Automated Validation & Non-Blocking Notification.** Validated via static analysis; logs audit event. | Installing project dependencies from official registries (`npm install`, `pip install`, `dotnet add`), updating shared build files (`CMakeLists.txt`, `pom.xml`, `package.json`), running external doc queries. |
| **Tier 3: Mandatory Escalation (Irreversible / High Risk)** | Actions with external side effects, destructive filesystem operations, or baseline production impact. | **Hard Pause & Mandatory Human Approval.** Runtime serializes state and halts until interactive human decision. | Fast-forward merging into `main`/default branch, pushing to remote Git branches (`git push`), deleting files/directories outside active worktree (`rm -rf`), mutating databases, transmitting API keys or credentials over external network. |

### 1.2 HITL Decision Tree for Software Engineering Agents
```
Does the proposed action modify files outside the current worktree?
│
├──► YES ──► [ESCALATE: Require Human Approval (Tier 3)]
│
└──► NO
     │
     Is the proposed action deleting files or dropping database tables?
     │
     ├──► YES ──► [ESCALATE: Require Human Approval (Tier 3)]
     │
     └──► NO
          │
          Does the action involve external network traffic or credential usage?
          │
          ├──► YES ──► [ESCALATE: Require Human Approval (Tier 3)]
          │
          └──► NO
               │
               Are reproduction tests verified and passing?
               │
               ├──► NO ──► [REJECT: Return to Verifier/Implementer Loop]
               │
               └──► YES ──► Does action commit to local integration branch?
                            │
                            ├──► YES ──► [EXECUTE AUTONOMOUSLY (Tier 1)]
                            │
                            └──► NO (Merge to main / push remote) ──► [ESCALATE: Require Human Approval (Tier 3)]
```

---

## 2. Tri-State Verification Outcomes
Every finding evaluated during Stage 2 is strictly classified into exactly one of three deterministic states:
- **`CONFIRMED`:** Deterministic reproduction proof established (`exit 1` on unpatched code, `exit 0` post-patch via reproduction script or test runner). Advances autonomously to planning/implementation.
- **`UNVERIFIED`:** Reproduction fails to trigger the issue, symptoms are non-deterministic, or proposed performance optimizations demonstrate no measurable benefit. The item is permanently dropped from implementation, recorded in the Unverified Tombstone Registry to prevent redundant re-auditing, and documented in the final report.
- **`BLOCKED`:** Reproduction cannot execute due to missing external dependencies, inaccessible private networks, missing API credentials, or unresolvable environment constraints. Execution on this specific item pauses to query the user for the missing context.

---

## 3. Strict Human-Input Gating Criteria
Execution pauses to ask the user exclusively under these four non-negotiable conditions:
1. **Tier 3 Irreversible Operations:** Merging approved changes into `main`/default branch, pushing commits to a remote origin, or executing destructive file/table deletions.
2. **Subjective Judgment / Non-Objective Decisions:** Tradeoffs between conflicting user-facing behaviors, design aesthetics, or product preferences where no testable objective standard exists.
3. **Missing Required Context (`BLOCKED` Findings):** Unstated business requirements, missing API keys, inaccessible database credentials, or ambiguous specifications. *Agents must never guess or speculate.*
4. **Explicit User Confirmation Requests:** Actions where the user explicitly initiated the run with flags demanding manual confirmation gates.

---

## 4. State-Managed Pause-and-Resume Protocol
When a human query or Tier 3 escalation is triggered:
1. **Interception & Serialization:** The active agent pauses, and the complete execution snapshot (state memory, AST map, active finding ID, step index, pending tool arguments) is serialized to durable file-based storage (`.workflow_state.json`).
2. **Context Delivery Payload:** A structured question modal (e.g. `ask_question` in Antigravity CLI, `ask_user` in OpenCode and Codex, `AskUserQuestion` in Claude Code) is presented to the user with the exact decision point, context, technical trade-offs, and actionable options conforming to the `HumanEscalationPayload` JSON Schema.
3. **Resumption Handling:**
   - **User Approved / Option Selected:** Orchestrator injects the user's decision into the serialized checkpoint and resumes the agent loop without losing prior progress.
   - **User Rejected / Cancelled:** Finding state transitions to `REJECTED_BY_USER`. The item is permanently dropped from the active queue, rationale is logged in the iteration audit report, and remaining independent pipeline tasks resume execution.

### 4.1 Non-Interactive & CI Pipeline Escalation Rule
When executing in automated non-interactive environments (e.g. GitHub Actions, headless CI/CD runners, or whenever `CI=true` / `--no-interaction` / `-NonInteractive` flags are present):
- Interactive modals (`ask_question`, `ask_user`) are strictly bypassed to prevent indefinite CI pipeline hangs.
- Tier 3 actions (merging to default branch, pushing to remote origin) are marked as pending merge recommendations on branch `workflow/candidate-fixes`.
- Findings requiring missing context (`BLOCKED`) or subjective decisions are recorded with status `STATUS_BLOCKED_IN_CI` in `.workflow_state.json` and emitted in the step summary. The workflow proceeds cleanly to completion without blocking stdin.

---

## 5. Human Escalation Payload JSON Schema Contract
<output_contract>
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "HumanEscalationPayload",
  "type": "object",
  "properties": {
    "escalation_id": { "type": "string" },
    "timestamp": { "type": "string", "format": "date-time" },
    "agent_role": {
      "type": "string",
      "enum": ["Orchestrator", "Sub-Orchestrator", "Auditor", "Auditor Synthesizer", "Verifier", "Planner", "Implementer", "Reviewer"]
    },
    "tier": { "type": "string", "enum": ["TIER_2_CONDITIONAL", "TIER_3_MANDATORY"] },
    "escalation_category": {
      "type": "string",
      "enum": [
        "DEFAULT_BRANCH_MERGE_APPROVAL",
        "REMOTE_PUSH_APPROVAL",
        "SUBJECTIVE_ARCHITECTURAL_DECISION",
        "MISSING_BUSINESS_CONTEXT",
        "MISSING_ENVIRONMENT_CREDENTIALS",
        "DESTRUCTIVE_FILESYSTEM_OPERATION"
      ]
    },
    "finding_id": { "type": ["string", "null"] },
    "decision_context": { "type": "string" },
    "actionable_options": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "option_id": { "type": "string" },
          "label": { "type": "string" },
          "technical_tradeoff": { "type": "string" },
          "is_recommended": { "type": "boolean" }
        },
        "required": ["option_id", "label", "technical_tradeoff", "is_recommended"],
        "additionalProperties": false
      },
      "minItems": 2
    },
    "serialized_state_checkpoint_uri": { "type": "string" }
  },
  "required": [
    "escalation_id",
    "timestamp",
    "agent_role",
    "tier",
    "escalation_category",
    "finding_id",
    "decision_context",
    "actionable_options",
    "serialized_state_checkpoint_uri"
  ],
  "additionalProperties": false
}
```
</output_contract>
