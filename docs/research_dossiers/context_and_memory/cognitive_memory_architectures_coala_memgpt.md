# Modern Agent Memory Architectures: Deterministic Context Anchors, Ephemeral Compaction, and Tombstone Registries

- **Source / Citation:** *"Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents — A Source-Code Study of Eleven Systems"*, Barbaste et al., Sept 2026 / [arXiv:2609.00006](https://arxiv.org/abs/2609.00006); *"Harness Engineering for Software Engineering via Modular Executable Dev-Primitives"*, Jin et al., Oct 2026 / [arXiv:2610.07832](https://arxiv.org/abs/2610.07832); Anthropic Frontier Documentation (Prompt Caching Specifications)
- **Core Category:** Context Engineering
- **Relevant Plugin Artifacts:** [`workflow.md:35`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L35), [`workflow.md:257-274`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L257-L274), [`workflow/protocols/iteration_model.md:40-65`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/iteration_model.md#L40-L65), [`skills/verify-and-fix/scripts/decision_engine.py:328-420`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py#L328-L420), [`skills/verify-and-fix/SKILL.md:214-236`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/SKILL.md#L214-L236)

## 1. Executive Summary
Early agent memory research focused heavily on complex vector databases (RAG) and speculative cognitive simulations. However, extensive source-code audits of coding agent harnesses (*Harness Engineering*, Barbaste et al., arXiv:2609.00006) revealed that modern tools (including Claude Code, Codex CLI, Google Antigravity CLI, and Aider) have completely abandoned vector databases for in-session memory. Vector retrieval introduces non-deterministic chunking, semantic hallucination, and high latency. Instead, modern agent harnesses implement **Deterministic File-Based Memory** and **Hierarchical Prompt Caching**: versioned root markdown contracts (`AGENTS.md`), AST-indexed file subgraphs, structured append-only state files (`.workflow_state.json`), and **State Delta Compaction**. In multi-iteration workflows, passing conversational tokens between rounds inevitably triggers attention dilution; isolating working memory and maintaining an **Unverified Tombstone Registry** eliminates repeat false positives across iteration rounds with zero token bloat.

## 2. Key Mechanisms and Principles

### 2.1 Deterministic Memory Hierarchy
Modern agent harnesses structure context across three deterministic, non-vectorized tiers:
1. **Static Invariant Memory (Root Markdown & System Contracts):** Versioned, repository-tracked markdown files (`AGENTS.md`, or harness-specific conventions like `CLAUDE.md`) containing inviolable operational rules, tool constraints, and boundary definitions. Cached at the prompt root.
2. **Semantic Structural Memory (AST & Symbol Index):** Concrete syntax trees parsed via Tree-sitter or compiled binaries into deterministic symbol graphs (`.agent_harness/ast_cache/`). Updated via file modification timestamps (`mtime`) and injected via token-budgeted markdown subgraphs (`<partition_ast_subgraph>`).
3. **Episodic Delta Memory (Durable State Store):** Checkpointed in `.workflow_state.json`. Tracks resolved finding IDs, cryptographic diff hashes, and the Unverified Tombstone Registry. Discards all raw conversational chatter, tool logs, and intermediate thinking tokens between phases.

```
                    ┌──────────────────────────────────────────────┐
                    │         Deterministic Memory Model           │
                    └───────────────────────┬──────────────────────┘
                                            │
               ┌────────────────────────────┼────────────────────────────┐
               ▼                            ▼                            ▼
     ┌──────────────────┐         ┌──────────────────┐         ┌──────────────────┐
     │ Invariant Memory │         │ Structural Memory│         │  Episodic Delta  │
     │  (`AGENTS.md`)   │         │ (AST Symbol Map) │         │(`.workflow_state`)│
     ├──────────────────┤         ├──────────────────┤         ├──────────────────┤
     │ • Strict rules   │         │ • Tree-sitter AST│         │ • Resolved IDs   │
     │ • Safe boundaries│         │ • Caller graphs  │         │ • Tombstone Reg. │
     │ • Cached prefix  │         │ • Token-budgeted │         │ • Patch Hashes   │
     └──────────────────┘         └──────────────────┘         └──────────────────┘
```

### 2.2 Byte-Order Stability & KV-Cache Economics
Modern frontier LLMs (Claude 3.7/Sonnet 4, GPT-5/o3, Gemini 2.5/3.0) enforce strict prefix matching for KV-cache reuse. Even a single whitespace or dynamic timestamp perturbation at token position $N$ destroys the cache for all subsequent tokens:
- **Cache Hit Savings:** 90% discount on input token cost; 85% drop in Time-to-First-Token (TTFT).
- **Prompt Order Invariant:** Prompts must strictly sequence from completely static tokens to dynamic turns:
  $$\text{Static Tools} \longrightarrow \text{System Contract} \longrightarrow \text{AST Subgraph} \left[\text{Cache Breakpoint}\right] \longrightarrow \text{Dynamic Task Turns}$$
- Volatile tokens (timestamps, randomized IDs, conversational dialogue) are strictly forbidden prior to the cache breakpoint.

### 2.3 Unverified Tombstone Signatures & Anti-Loop Suppression
A fatal flaw of early autonomous agents was repeating invalidated hypotheses across multiple iteration rounds (e.g., flagging intentional dead code as a critical bug in Round 1, proving it unverified, and re-flagging it in Round 2).
- **Cryptographic Tombstone Hash (from `decision_engine.py:333-354`):**
  $$\text{Key}_{\text{tombstone}} = \text{SHA256}(\text{NormPath}(f) \parallel \text{NormSymbol}(s) \parallel \text{NormCategory}(c))$$
- **Pre-Audit Suppression Gate:** At Stage 1 launch, the Auditor Synthesizer cross-references newly proposed candidates against the durable `unverified_tombstones` list, discarding matches instantly with zero LLM generation tokens.

### 2.4 Normalized Patch Canonicalization & Oscillation Detection
In multi-round bug fixing, agents often oscillate between two equivalent implementations (e.g., Round 1 replaces a loop with a list comprehension; Round 2 reverts the list comprehension to a loop).
- **Canonicalization:** Strips line numbers, git commit metadata, comments, and trailing whitespace:
  $$\text{Hash}_{\text{diff}} = \text{SHA256}(\text{Canonicalize}(\text{Diff}_N))$$
- **Cycle Detection:** If $\text{Hash}_{\text{diff}}(N) == \text{Hash}_{\text{diff}}(N-2)$, the loop detects a 2-cycle oscillation, immediately halts with `STATUS_OSCILLATION_DETECTED`, and rolls back.

## 3. Direct Relevance to the Harness Plugin & Workflow
The workflow already implements an advanced state machine checkpointing into `.workflow_state.json` ([`workflow/protocols/iteration_model.md:40-65`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/iteration_model.md#L40-L65)) and computing cryptographic signatures in `decision_engine.py` ([`skills/verify-and-fix/scripts/decision_engine.py:328-420`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py#L328-L420)). Applying empirical harness engineering research validates the architecture and highlights necessary modernizations:

1. **Rejection of Vector DB Dependencies:**
   The workflow's choice to rely on deterministic Tree-sitter AST symbol indexing rather than vector embeddings is directly validated by empirical harness studies. Vector retrieval is non-deterministic and unsuited for exact symbol dependency resolution.
2. **Preventing State Bloat in `.workflow_state.json`:**
   In long-running sessions, saving full diff text in state JSON degrades performance. The state machine must store cryptographic commit hashes and compact diff summaries.
3. **Enhancing Tombstone Granularity:**
   The tombstone hashing formula should incorporate the AST node kind (`ClassDef` vs. `FunctionDef` vs. `MethodDef`) to avoid false-positive tombstone masking.

## 4. Concrete Implementation Recommendations
- [ ] **`.workflow_state.json` ([schema](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/iteration_model.md#L50-L65)):** Restructure state schema into explicit `semantic_memory`, `episodic_memory`, and `working_state` partitions.
- [ ] **[`skills/verify-and-fix/scripts/decision_engine.py:333-354`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py#L333-L354):** Update `tombstone-hash` to ingest `--ast-kind` to prevent name collisions between classes and functions.
- [ ] **[`workflow/protocols/iteration_model.md:50-65`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/iteration_model.md#L50-L65):** Implement automatic compaction of `.workflow_state.json` when file size exceeds 256KB, pruning verbose diffs to commit hashes.

## 5. Comparative Trade-Offs

| Approach / Strategy | Strengths | Failure Modes / Costs | Recommended Context |
|---|---|---|---|
| **Vector DB / RAG Memory (Legacy RAG)** | Scales to gigabytes of natural language text. | Non-deterministic; chunking drops symbol context; high latency; hallucinations. | Outdated for code symbol resolution; acceptable for general doc QA. |
| **Conversational Token Carryover** | No explicit serialization code needed. | Quadratic token scaling ($O(N^2)$); rapid context window saturation; catastrophic context rot. | Single-turn, throwaway CLI commands. |
| **Deterministic File-Based Memory (Current Workflow)** | 100% reproducible; instant mtime invalidation; optimal KV-cache prefix stability; zero token bloat. | Requires structured schema management and file serialization hooks. | **Modern agent harnesses (Claude Code, Codex CLI, Antigravity CLI).** |
| **Graph Database Memory (Neo4j / Memgraph)** | Expressive graph traversals across enterprise codebases. | Heavy external daemon dependency; slow startup; unsuited for local ephemeral worktrees. | Multi-million line legacy monorepo governance. |
