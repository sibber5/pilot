# Prompt Engineering Research & LLM Capabilities for Coding Agents

This document compiles empirical research, architectural principles, and engineering specifications for prompting frontier Large Language Models (LLMs) and reasoning models within autonomous software engineering systems.

---

## 1. Frontier Reasoning Models vs. Standard Instruction Models

The emergence of models with native reinforcement-learned reasoning and extended thinking alongside standard high-capability instruction and coding models establishes a fundamental bifurcation in prompt architecture.

### 1.1 The Paradigm Shift in Prompting

| Dimension | Legacy Non-Thinking / Standard Instruction Mode | Native Reasoning / Adaptive Thinking Mode |
| :--- | :--- | :--- |
| **Primary Mechanism** | Single-pass autoregressive generation conditioned directly on prompt context and system instructions. | Internal reasoning / adaptive thinking tokens generated prior to final output and controlled via runtime effort parameters. |
| **Reasoning Depth Control** | Optional brief, structured deliberation (e.g., concise `<scratchpad>` trace for multi-step logic) when native thinking is unavailable. | Steer depth via runtime controls (`output_config.effort`, `reasoning.effort`, `thinkingConfig`) instead of forcing `"think step by step"` or bloated CoT templates. At lower effort on complex tasks, brief nudges (*"Think carefully through the problem"*) can help without micromanaging steps. |
| **Instruction Style & Tone** | Concise, direct, concrete instructions paired with brief rationale (*"because..."*). Avoid bloated persona framing and aggressive ALL-CAPS emphasis. | Same literal clarity: concise, direct instructions with brief rationale (*"because..."*). Avoid bloated personas, repetitive shouting, and ALL-CAPS directives (`CRITICAL`, `MUST`, `NEVER`), which cause literal **overtriggering** on newer Claude and frontier models. |
| **Few-Shot Examples** | 3–5 diverse XML `<example>` blocks to clarify format, edge cases, and domain conventions. | 3–5 diverse XML `<example>` blocks remain helpful for target output shape and edge-case boundaries; avoid redundant or overly narrow examples that bias reasoning rather than applying a blanket anti-few-shot rule. |
| **API Role Hierarchy** | `system` $\rightarrow$ `user` $\rightarrow$ `assistant` | `developer` (OpenAI Responses API) or `system` (Anthropic) $\rightarrow$ `user` $\rightarrow$ `assistant`; avoid legacy Assistant Prefills (deprecated/removed on Claude 4.6+ / 5.x, returning HTTP `400`) in favor of native Structured Outputs. |

*Sources (verified 2026-12-20): OpenAI [Reasoning](https://developers.openai.com/api/docs/guides/reasoning) & [Prompting](https://developers.openai.com/api/docs/guides/prompting) guides; Anthropic [Thinking Overview](https://platform.claude.com/docs/en/build-with-claude/thinking), [Steering Thinking](https://platform.claude.com/docs/en/build-with-claude/thinking-steering-and-cost), [Extended Thinking](https://platform.claude.com/docs/en/build-with-claude/extended-thinking), & [Prompting Best Practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices); Google [Gemini Thinking](https://aistudio.google.com/docs/thinking) & [Prompting Strategies](https://aistudio.google.com/docs/prompting-strategies); [DeepSeek API Documentation](https://api-docs.deepseek.com/) & DeepSeek-V4 Technical Report [arXiv:2606.19348](https://arxiv.org/abs/2606.19348).*

> **Lifecycle Note (verified 2026-12-20):** Per Anthropic [Model Deprecations](https://platform.claude.com/docs/en/about-claude/model-deprecations), on Anthropic-operated platforms Claude 3.7 Sonnet (`2026-02-19`), Claude 3.5 Haiku (`2026-02-19`), Claude 3 Haiku (`2026-04-20`), Sonnet 4 & Opus 4 (`2026-06-15`), Opus 4.1 (`2026-08-05`), and Sonnet 4.5 (`2026-11-30`) are retired, and Opus 4.5 is deprecated (retiring `2027-01-22`). Partner-managed clouds may maintain independent retirement schedules. Architecture guidance below targets current adaptive-thinking and native-reasoning model generations.

### 1.2 Boundary Delineation & Semantic Delimiters

Models can suffer from semantic ambiguity when user data, file contents, tool outputs, and instructions share the same unstructured text stream. This ambiguity increases instruction-drift and exposes the agent to prompt injection.

#### Empirical Delimiter Standards
1. **XML Tags (Anthropic Guidance):** Anthropic recommends XML tags such as `<instructions>`, `<context>`, `<example>`, and `<code_diff>` because Claude parses them cleanly as explicit semantic boundaries rather than arbitrary text.
   - *Rule:* Always use matching closing tags (`<tag>...</tag>`).
   - *Rule:* Isolate untrusted codebase content inside explicit wrapper tags (e.g., `<file_content path="src/main.py">...</file_content>`).
2. **Markdown Headers, Triple Quotes & XML Delimiters (OpenAI Guidance):** OpenAI models parse Markdown headings (`### Instruction`, `### Context`), triple quotes (`"""`), and XML-style tags as clear structural breaks.

> **Security Boundary Caveat (verified 2026-12-20):** Per Anthropic's [Mitigate Jailbreaks](https://platform.claude.com/docs/en/test-and-evaluate/strengthen-guardrails/mitigate-jailbreaks) guidance, XML tags and `<![CDATA[...]]>` wrappers are **semantic delimiters**, **not** standalone security boundaries against prompt injection. Always layer them with explicit untrusted-data directives, delimiter escaping (e.g., neutralizing embedded closing tags or `]]>`), and least-privilege tool scoping enforced outside the prompt (see §4.2).

#### Standard Delimiter Hierarchy for Coding Agents
```xml
<system_contract>
  <!-- Core agent identity, invariant permissions, and output protocol -->
</system_contract>

<task_definition>
  <!-- Scoped goal, issue statement, and explicit acceptance criteria -->
</task_definition>

<codebase_context>
  <!-- File trees, AST definitions, and relevant file contents -->
  <file path="lib/core.py">
    <![CDATA[
    # Raw file source
    ]]>
  </file>
</codebase_context>

<operational_constraints>
  <!-- Scoped boundaries, token ceilings, and rationale-backed directives -->
</operational_constraints>
```

### 1.3 Anti-Pattern: Hardcoded Model Names in Prompts vs. Capability-Based Conditioning

A prevalent anti-pattern in agentic prompt engineering is conditioning behavioral instructions on specific model brand names or version identifiers (e.g., *"If you are Model X do A; if you are Model Y do B"*). Empirical research on situational awareness and instruction-following demonstrates why this degrades execution reliability:

1. **Lack of Intrinsic Self-Identification:**
   LLMs do not intrinsically know their release names or version numbers from weights alone; model names are outer system-prompt labels. When models sit behind abstraction gateways, proxy routers, or local runtimes, internal identity diverges from hardcoded prompt strings.
2. **Attention Bleed & Semantic Priming:**
   Transformers do not branch code; self-attention attends across all prompt tokens. Listing conflicting directives for different models (e.g., *"Model A: do not output scratchpad; Model B: always output scratchpad"*) introduces competing token activations into the context window, causing attention bleed and erratic schema compliance.
3. **Prompt Rot & Unlisted Model Failure:**
   Model version strings rot rapidly across rapid release cycles. When an unlisted model (e.g., open-source models, local fine-tunes, or next-generation releases) ingests the prompt, it encounters undefined conditional branches, forcing it to guess which persona to assume.

#### Production Architecture Standard: Capability-Based Directives
Runtime system prompts and agent instructions must condition behavior strictly on **functional capabilities and active runtime modes**, never on vendor brand names:
- **Correct (Capability-Driven):** *"When operating with native internal reasoning / adaptive thinking and native Structured Outputs enabled: steer depth via runtime effort parameters and emit schema-constrained JSON directly without conversational preamble or `<scratchpad>` blocks. When operating in a legacy non-thinking mode without Structured Outputs: use a concise `<scratchpad>` block before emitting tool commands or the final payload."*
- **Incorrect (Brand-Tied Anti-Pattern):** *"If executing under Model X, do A; if executing under Model Y, do B."*

---

## 2. Context Window Dynamics & Degradation

While modern frontier models offer context windows from 128k to 2M+ tokens, effective operational recall and reasoning capacity degrade substantially as contexts expand.

### 2.1 The "Lost in the Middle" Phenomenon

Long-context degradation follows a U-shaped positional recall curve (see also **MECW**, Paulsen, updated April 2026, and **Context Rot**, Xia et al., [arXiv:2606.29718](https://arxiv.org/abs/2606.29718), June/Oct 2026):

```
Performance
  ▲
1.0│  ██                                        ██
   │  ██                                        ██
   │  ████                                    ████
   │    ████                                ████
0.5│      ████                            ████
   │        ██████                    ██████
   │            ████████████████████████
0.0└───────────────────────────────────────────────►
   Start of Context     Middle of Context    End of Context
     (Primacy Bias)                           (Recency Bias)
```

#### Key Empirical Findings:
1. **Primacy & Recency Superiority:** Accuracy is highest when critical information or task directives are located at the absolute beginning (primacy) or the absolute end (recency) of the context window.
2. **Central Degradation:** When relevant facts or task directives are buried in the middle of a long context, retrieval performance drops sharply due to attention dilution from irrelevant tokens. Never rely solely on context position for safety-critical invariants—enforce hard boundaries mechanically outside the prompt (see §4.2).
3. **Context Length Scaling Penalty:** As the total token count of the context window increases, the depth and breadth of the middle degradation zone expand proportionally.

### 2.2 Attention Dilution & "Context Rot" in Multi-Turn Trajectories

In software engineering agents, execution history accumulates tool call records, terminal outputs, file dumps, and compiler errors. Modern vendor engineering research highlights two compounding failure modes and the context-engineering practices that counter them (verified 2026-12-20):

- **Context Rot, MECW, & Context Anxiety:** As trajectories accumulate noise, real-world efficacy degrades well below advertised context-window limits—formalized as the **Maximum Effective Context Window (MECW)** (Paulsen, updated April 2026). Long-horizon **Context Rot** research (Xia et al., [arXiv:2606.29718](https://arxiv.org/abs/2606.29718), June/Oct 2026) further documents failure modes such as **premature termination**, while long-running agent sessions on earlier model generations also exhibited **Context Anxiety**—prematurely wrapping up work or taking shortcuts as perceived context pressure rose (a behavior largely mitigated in newer frontier models, allowing lighter harnesses over time; Anthropic [Harness Design for Long-Running Apps](https://www.anthropic.com/research/harness-design-long-running-apps)).
- **Noise Saturation:** Unfiltered terminal outputs (e.g., verbose test suite logs, 1,000-line package installation traces) act as distractors that displace signal from core task instructions.
- **Just-in-Time Retrieval:** Keep lightweight identifiers (file paths, queries, symbol names) in context and load targeted slices dynamically via `glob`, `ripgrep`, or AST queries instead of dumping full files upfront (Anthropic [Effective Context Engineering for AI Agents](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)).
- **Progressive Disclosure (`SKILL.md` & Dynamic Tool Search):** Keep always-loaded instructions lean (e.g., an ~100-line `AGENTS.md` map per OpenAI [Harness Engineering](https://openai.com/index/harness-engineering/), Feb 2026) and load specialized procedures on demand via the `SKILL.md` open standard. For large tool and [MCP (`2026-07-28`)](https://modelcontextprotocol.io/specification/2026-07-28) catalogs, use dynamic tool search (such as Anthropic's Tool Search Tool) to discover schemas on demand instead of preloading every tool definition into the prompt prefix.
- **Programmatic Tool Calling / Code Execution with MCP:** Execute scripts in a sandboxed runtime to orchestrate multi-tool calls, loops, and filtering locally so only distilled final outputs enter the context window (Anthropic [Code Execution with MCP](https://www.anthropic.com/research/code-execution-with-mcp)).
- **Server-Side Context Clearing & Compaction:** Shed stale turns automatically via provider APIs instead of letting raw execution logs saturate the window:
  - **Anthropic ([Context Editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)):** Server-side clearing of stale tool results (`clear_tool_uses` strategy) and old reasoning blocks (`clear_thinking` strategy), paired with threshold-triggered history summarization/compaction. **Cache Trade-off:** Modifying or clearing prior tool results or thinking blocks **invalidates the prompt cache prefix from the modified point forward**, forcing a cache rewrite; pair clearing with minimum-clearance thresholds (e.g., `clear_at_least`) or retain thinking blocks when cache stability outweighs token savings.
  - **OpenAI Responses API ([Compaction](https://developers.openai.com/api/docs/guides/compaction)):** Server-side threshold-triggered history compaction, producing opaque encrypted state items (`encrypted_content`) that preserve reasoning continuity across long sessions and re-emitting active configuration updates (such as `reasoning.effort` and text format) immediately after compaction.
- **Clean Context Resets & Subagent Isolation:** For multi-stage pipelines or severe context bloat, prefer clean **Context Resets**—starting fresh sessions seeded from structured file artifacts (such as `.agent_harness/` scripts, JSON handoff payloads, and progress files) or threshold-triggered history summarization/compaction—and delegate noisy exploration to isolated subagents with fresh context windows (Anthropic [Effective Harnesses for Long-Running Agents](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents)).

### 2.3 Prompt Caching Mechanics & Cost/Latency Optimization

Prompt caching leverages hardware-level Key-Value (KV) cache reuse across sequential API calls. Understanding provider-specific cache semantics is critical for designing low-latency, cost-effective agent loops.

#### Anthropic Prompt Caching Architecture
- **Hierarchical Prefix Matching:** Cache keys are formed strictly from the byte-level prefix of the request evaluated in order:
  $$\text{Tools} \longrightarrow \text{System Prompt} \longrightarrow \text{Messages}$$
  with a **20-block lookback window** when matching prior cached entries (in long trajectories using only a single trailing breakpoint, growing >20 blocks past the last cached entry silently drops hits to zero unless anchored with rolling breakpoints).
- **Cache Modes (`cache_control`):** Supports **automatic caching** via a top-level `cache_control` field in addition to up to **4 explicit block-level breakpoints** (`{"type": "ephemeral"}`, optionally with `"ttl": "1h"`) per request.
- **Invalidation Invariant & Mid-Conversation Updates:** A single modified character, whitespace variation, or reordered tool definition at token position $N$ invalidates the cache for all tokens $M \ge N$, and changing `output_config.effort` (other than matching the model default) or thinking config invalidates message-level cache blocks (and on some models system/tool caches as well). On supported newer models (e.g., Opus 4.8+ / Claude 5.x), declare candidate tools upfront in the static `tools` array and append **mid-conversation `role: "system"` messages** (including **`tool_addition` / `tool_removal` blocks**) inside `messages` to adjust instructions or tool availability **without invalidating the cached prefix**.
- **Economic & Performance Impact (verified 2026-12-20, [Anthropic Prompt Caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)):**
  - **Cache Read Discount:** **$0.1\times$** base input cost (90% discount) on standard tiers, and **$0.05\times$** (95% discount) on Claude 5.5 tiers (Opus 5.5, Sonnet 5.5).
  - **Cache Write Premium & TTL Options:** Default **5-minute TTL** ($1.25\times$ base input write cost, refreshed on read) and **1-hour extended TTL** ($2\times$ base input write cost).
  - **Time to First Token (TTFT):** Substantially reduces prefill latency for long cached prefixes.
  - **Thresholds:** Minimum cacheable prefix length is model-dependent (`512` tokens on Claude 5/5.5-class models up to `1,024`–`4,096` tokens on 4.x tiers); shorter prefixes silently skip caching.

#### OpenAI Prompt Caching Architecture
- **Automatic Prefix Caching:** Matches identical prefixes $\ge 1,024$ tokens (128-token increments on pre-GPT-5.6 models; GPT-5.6+ aligns on message/block boundaries and supports `prompt_cache_options` / up to 4 `prompt_cache_breakpoint` markers) automatically without manual breakpoint placement, keeping static content first and dynamic turns last.
- **Cache Read Discount:** Model-tier dependent (up to **95%** discount on current tiers, e.g., 75%–95%; supersedes legacy flat 50% pricing).
- **Cache Invalidators:** Changing `reasoning.effort`, `text.verbosity`, structured-output schemas (`text.format`), or tool definitions/ordering (`tools`, `tool_choice`) can invalidate the cached prefix. Keep them constant across turns—use mid-conversation `configuration_update` items (on supported models) to adjust reasoning effort without breaking the prefix, and use `allowed_tools` or `tool_choice: "none"` instead of mutating the `tools` array.
- **Routing, Retention & Diagnostics (verified 2026-12-20, [OpenAI Prompt Caching](https://developers.openai.com/api/docs/guides/prompt-caching)):** Supports `prompt_cache_key` for routing affinity, TTL options via `prompt_cache_options.ttl` (`30m` default at 1.25× write, `12h` extended at 2.5× write; legacy `prompt_cache_retention` `in_memory` / `24h` is deprecated on GPT-5.6+), up to ~80% latency reduction, hit inspection via `prompt_tokens_details.cached_tokens` (Chat Completions) or `input_tokens_details.cached_tokens` (Responses API, alongside `cache_write_tokens` on GPT-5.6+), the **Prompt Caching Dashboard** (hit-rate tracking and alerts), and Prompt Cache Diagnostics (e.g., `comparison_response_id` in `prompt_cache_options`).

#### Google Gemini & DeepSeek Prefix Caching
- **Google Gemini ([Context Caching](https://aistudio.google.com/docs/caching), verified 2026-12-20):** Supports **Implicit Caching** (automatic by default with no storage fee; 75% discount on Gemini 2, 90% on Gemini 2.5/3, and 95% on Gemini 4+ tiers; Gemini 4 bills cache **writes at $1.25\times$** base input rate starting **January 12, 2027** for a predictable minimum 5-minute TTL) and **Explicit Caching** for manual TTL control (**Gemini 2.5 and Gemini 3 only**; Gemini 4 uses implicit caching exclusively). Minimum token floors are model-dependent (`1,024`–`2,048` tokens on Gemini 2.5; **`4,096` tokens** on Gemini 3/4). Requires stable left-to-right prefix ordering; verify hits via `cachedContentTokenCount` / `usage.total_cached_tokens`.
- **DeepSeek ([API Docs](https://api-docs.deepseek.com/), verified 2026-12-20):** Automatic **Context Caching on Disk** from token `0` in **64-token storage/matching units** (no manual breakpoints; fixed token intervals for long inputs) on active V4 models (`deepseek-v4-pro` / `DeepSeek-V4-Pro-0813`, `deepseek-flash` / `DeepSeek-V4.1-Flash-1214`).

#### Architectural Prompt Ordering Rule
To maximize cache hit rates across agent turns:
```
┌─────────────────────────────────────────────────────────────┐
│ 1. Static Tool Definitions & Schemas (Never change)        │ ──► [Cached Prefix]
├─────────────────────────────────────────────────────────────┤
│ 2. System Instructions & Operational Contracts             │ ──► [Cached Prefix]
├─────────────────────────────────────────────────────────────┤
│ 3. Repository Architectural Map & Symbol Index             │ ──► [Cached Prefix Breakpoint]
├─────────────────────────────────────────────────────────────┤
│ 4. Issue Description & Acceptance Criteria                 │ ──► [Semi-Static]
├─────────────────────────────────────────────────────────────┤
│ 5. Rolling Agent Trajectory (Dynamic turns; compacted)     │ ──► [Volatile - Appended at end]
└─────────────────────────────────────────────────────────────┘
```

---

## 3. Output Structuring: Raw Markdown vs. Schema Enforcement vs. DSLs

Software development workflows require reliable parsing of agent actions. Choosing the wrong output serialization format introduces tool execution failures, schema drift, or excessive inference overhead.

### 3.1 Structural Comparison

| Dimension | Raw Markdown / Freeform Text | Strict JSON Schema | Native Tool-Call Patching | DSL / Portable Editblocks (Fallback) |
| :--- | :--- | :--- | :--- | :--- |
| **Mechanism** | Standard probabilistic sampling. | Grammar-based Constrained Decoding (CFG / FSM token logit masking). | Structured provider-native edit tools (for example, structured diff-patch tools like OpenAI's [`apply_patch`](https://developers.openai.com/api/docs/guides/tools-apply-patch) without line-count headers, or string-replacement editor tools like Anthropic's `str_replace`) paired with sandboxed [`shell`](https://developers.openai.com/api/docs/guides/tools-shell) execution. | Compact text anchors (`<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`) parsed via custom regex / state machine. |
| **Syntactic Reliability** | Low. Prone to markdown syntax errors, missing fence tags, and unescaped characters. | **Schema-enforced.** Constrained decoding guarantees syntactically valid JSON matching the compiled schema (semantic correctness still requires validation). | **High.** Structured tool schemas eliminate fragile unified-diff line-count headers. | Moderate to high when paired with exact anchor matching and deterministic post-apply checks. |
| **Schema Key Hallucination** | Frequent under long contexts or complex instructions. | **Prevented at decode time.** Tokens outside the compiled grammar receive logit score $-\infty$. | Constrained by tool definition schema (patch hunks still validated against target file state). | Low; bounded by minimal anchor syntax. |
| **First-Request Latency** | Immediate (zero pre-computation). | Moderate initial latency penalty (schema compilation into grammar automaton; typically cached thereafter). | Low (built-in tool definitions). | Immediate. |
| **Token Efficiency** | Verbose (markdown headers, conversational padding). | Verbose (repeated JSON keys, escaped quotes, structured boilerplate). | **High.** Sends targeted edits or diffs rather than full-file rewrites. | **High.** Eliminates formatting overhead and minimizes token consumption. |
| **Best Used For** | Human-facing explanations, high-level audit summaries, code reviews. | Structured inter-agent handoffs, automated tool invocations, state updates. | Primary code-edit transport when the runtime exposes native patch or editor tools. | Portable code-edit fallback across heterogeneous runtimes without native patch tools. |

### 3.2 The Constrained Decoding Engine Pipeline

Native schema-enforced structured outputs across frontier providers—including [Anthropic Claude Structured Outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) (`output_config.format`), [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) (`strict: true`), and [Google Gemini Structured Output](https://aistudio.google.com/docs/structured-output) (`response_schema` / `response_json_schema` with JSON Schema, Pydantic, and Zod via `google-genai`)—as well as modern open-source inference engines (e.g., `XGrammar`, `Outlines`, `llama.cpp` GBNF) enforce schema compliance at the sampling loop (verified 2026-12-20):

$$\text{JSON Schema / Pydantic} \xrightarrow{\text{Compile}} \text{Context-Free Grammar (CFG)} \xrightarrow{\text{Map}} \text{Automaton States} \xrightarrow{\text{Logit Mask}} \text{Next Token Distribution}$$

1. **Schema Pre-Compilation:** The JSON schema is converted into a pushdown automaton (or finite state machine for regular expressions).
2. **Logit Interception:** At token step $t$, the automaton evaluates the active state and generates an allowed token mask from the tokenizer vocabulary.
3. **Mask Application:** Disallowed token logits are set to $-\infty$, preventing the model from emitting trailing commas, invalid types, or unexpected keys.
4. **State Transition:** The sampled token advances the automaton to state $S_{t+1}$.

#### Migrating Away from Assistant Prefills
Legacy prompting patterns frequently pre-populated an `assistant` message (e.g., starting with `{` or `<output>`) to force JSON formatting or steer continuations. Starting with Claude 4.6 and later (4.7+ / 5.x), **assistant message prefills are deprecated and removed** (returning HTTP `400`, and incompatible with `output_config.format`); conversations must end with a `user` message (Anthropic [Prompting Best Practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices), verified 2026-12-20):
- Use native **Structured Outputs** (`output_config.format`, `strict: true`, `response_schema` / `response_json_schema`) to guarantee valid JSON instead of prefill JSON hacks.
- Place continuation, hydration, or state-resume cues in **user turns** or **structured tool payloads** rather than synthetic assistant turns.

### 3.3 Inter-Agent Handoff Schema Design

For communication between pipeline stages (e.g., from Auditor to Verifier, or from Verifier to Planner), schemas must be strictly defined to prevent missing data.

#### Production JSON Schema Contract (Pydantic Specification)
```python
from typing import List, Literal, Optional
from pydantic import BaseModel, Field

class ReproductionCommand(BaseModel):
    command: str = Field(description="Exact executable command line string")
    cwd: str = Field(description="Relative working directory path")
    expected_exit_code: int = Field(description="Expected exit code demonstrating failure")
    expected_output_substring: str = Field(description="Substring in stdout/stderr confirming reproduction")

class VerifiedFinding(BaseModel):
    finding_id: str = Field(description="Unique deterministic ID (e.g., AUD-001)")
    category: Literal["bug", "unexpected_behavior", "unhandled_edge_case", "performance_bottleneck"]
    target_files: List[str] = Field(description="Non-empty list of file paths involved (enforce length >= 1 in application validation)")
    target_symbols: List[str] = Field(description="Non-empty list of classes, methods, or functions implicated (enforce length >= 1 in application validation)")
    root_cause_analysis: str = Field(description="Technical explanation of the fault mechanism")
    acceptance_criteria: str = Field(description="Explicit criteria required to confirm defect resolution")
    reproduction: ReproductionCommand
    confidence_score: float = Field(description="Verification certainty score in [0.0, 1.0] (enforce range in application validation)")

class UnverifiedFinding(BaseModel):
    finding_id: str = Field(description="Unique deterministic ID")
    failure_reason: str = Field(description="Reason why reproduction could not trigger the defect")
    attempts_made: int = Field(description="Count of reproduction attempts executed")

class BlockedFinding(BaseModel):
    finding_id: str = Field(description="Unique deterministic ID")
    blocker_category: Literal["MISSING_CREDENTIALS", "MISSING_DEPENDENCY", "NETWORK_ISOLATION", "ENVIRONMENT_ERROR"]
    description: str = Field(description="Detailed explanation of the blocker")
    required_user_input: str = Field(description="Specific input or credential requested from the user")

class SmokeCheck(BaseModel):
    command: str = Field(description="Smoke or compilation command")
    cwd: str = Field(description="Working directory")
    expected_exit_code: int = Field(description="Expected exit code")

class P2PBaseline(BaseModel):
    command: str = Field(description="Regression suite execution command")
    total_tests: int = Field(description="Total tests evaluated in baseline")
    passed_tests: int = Field(description="Tests passing in baseline")
    pre_existing_failures: List[str] = Field(description="List of test names already failing prior to patch")

class VerifierHandoffPayload(BaseModel):
    report_id: str = Field(description="Deterministic report execution identifier")
    environment_checksum: str = Field(description="SHA256 checksum of environment state")
    baseline_smoke_check: Optional[SmokeCheck] = Field(default=None, description="Smoke or compilation check")
    p2p_baseline_results: Optional[P2PBaseline] = Field(default=None, description="Regression baseline results")
    verified_findings: List[VerifiedFinding]
    unverified_findings: List[UnverifiedFinding]
    blocked_findings: List[BlockedFinding]
```

> **Strict JSON Schema Portability Note (verified 2026-12-20):** Both [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) (`strict: true`, via the Responses API `client.responses.parse(..., text_format=...)` or Chat Completions) and [Anthropic Structured Outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) (`output_config.format`) require `additionalProperties: false` on every object, and guarantee structural JSON Schema adherence only—semantic accuracy remains prompt-dependent and still requires validation. OpenAI further requires every property in `required` (representing optional fields such as `baseline_smoke_check` and `p2p_baseline_results` as nullable / `null` types rather than omitted keys) and does **not** support `minItems`, `maxItems`, `minimum`, or `maximum`. Anthropic rejects unsupported keywords with HTTP `400`, including `minimum`, `maximum`, `multipleOf`, `minLength`, `maxLength`, `maxItems`, and `minItems > 1` (only `minItems` of `0` or `1` is supported). Avoid Pydantic's `min_items=1` (also deprecated in Pydantic v2 in favor of `min_length`) or `ge=0.0, le=1.0` in wire schemas; enforce length and numeric bounds in post-parse application validators (e.g., Pydantic `@field_validator` after decoding) and prompt instructions.

---

## 4. Instruction-Following Fidelity & Constraint Enforcement

### 4.1 Literal Instruction Following & Overtriggering

Modern frontier Claude and OpenAI models follow instructions **literally** (verified 2026-12-20). The primary operational failure modes are:

1. **Literal Overtriggering from Aggressive Phrasing:** Repeating hard prohibitions in ALL-CAPS (`CRITICAL`, `MUST`, `NEVER`) or duplicating them at both the beginning and end of a prompt causes modern models to over-index—triggering unnecessary refusals, hesitant stalls, or rigid workarounds instead of calibrated engineering judgment.
2. **Over-Restrictive Negative Filtering:** Broad exclusion directives (e.g., *"only report X; never mention Y"*) cause literal omission of valid defects, adjacent risks, and edge cases during audit and verification passes.
3. **Prompt-Only Enforcement Limits:** Even literal models are probabilistic under complex multi-constraint tasks and untrusted repository inputs. Prompt text should communicate *intent and rationale*, never serve as the sole enforcement mechanism for non-negotiable invariants.

### 4.2 Techniques for Enforcing Hard Constraints

Combine calm, literal prompting with deterministic mechanical enforcement outside the prompt (Anthropic [Prompting Best Practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices); OpenAI [Harness Engineering](https://openai.com/index/harness-engineering/), Feb 2026):

#### 1. Calm, Literal Instructions with Rationale (*"because..."*)
State scope once, plainly, and explain why the boundary exists so literal models generalize accurately without overtriggering:
- **Over-aggressive (Overtriggers):** *"CRITICAL: NEVER, UNDER ANY CIRCUMSTANCES, TOUCH `tests/test_auth.py`!"* (repeated at prompt start and end).
- **Calm, Rationale-Backed:** *"Limit edits to `src/parser.py` because verification relies on the unmodified baseline suite in `tests/test_auth.py`. If another file requires modification, stop and report the required change."*

#### 2. Report-Then-Filter Over Restrictive Negative Filters
For audits, reviews, and defect discovery, avoid sweeping negative rules that suppress borderline findings prematurely. Instruct the agent to report structured candidate findings with evidence, then apply deterministic filtering and severity thresholds downstream (e.g., in the Synthesizer or decision engine).

#### 3. Deterministic Mechanical Enforcement (Defense in Depth)
Enforce non-negotiable invariants outside the prompt so compliance does not depend on probabilistic attention:
- **Lifecycle Hooks:** Enforce invariants with deterministic lifecycle hooks (pre-tool interception, post-tool validation, and stage/subagent exit gates) that return actionable `stderr` diagnostics so the agent can correct its course. **Explicitly configure hooks to fail closed**—many agent runtimes default to **fail-open**, treating hook crashes, timeouts, or invalid output as non-blocking.
- **Permission Policies:** Gate tools, file paths, and shell commands with explicit tool permission policies (allow/ask/deny, where explicit deny rules take precedence over ask and allow rules) enforced by the runtime.
- **OS / Container Sandboxing:** Run commands inside OS-level process sandboxing (e.g., Seatbelt or `bubblewrap`-style isolation) as an honest-mistake guard against accidental damage, or hardened containers/microVMs when executing untrusted or potentially malicious repositories. **Scope Limit:** OS-level process sandboxing isolates **shell/terminal execution only**; built-in host file tools, local MCP servers, and hooks execute outside the OS sandbox with full host-user permissions unless separately gated by permission policies or hooks, and runtimes may fall back unsandboxed if sandbox setup fails unless configured to fail unavailable.
- **Mechanical Repo Constraints & GC Agents:** Codify architectural boundaries and forbidden patterns with custom linters, structural tests, and CI sensors returning actionable `stderr`, complemented by recurring garbage-collection (GC) agents that remediate drift over time.

---

## 5. Structured Scratchpads & Chain-of-Thought Isolation

**Primary Production Pattern:** On modern adaptive-thinking and native-reasoning models, **do not** force `<scratchpad>...</scratchpad>` blocks or `<output>...</output>` tag scraping. Steer deliberation depth using runtime effort parameters (`output_config.effort`, `reasoning.effort`, `thinkingConfig`) and enforce final output shape via native **Structured Outputs** (`output_config.format`, `strict: true`, `response_schema` / `response_json_schema`). At lower effort levels on complex tasks, a brief nudge (*"Think carefully through the problem"*) can help without bloated CoT templates.

### 5.1 The Scratchpad Contract

Prompted `<scratchpad>...</scratchpad>` blocks are strictly a **legacy fallback for non-thinking models** that lack native reasoning tokens and/or native Structured Outputs.

- **Current Native Pattern (Preferred):** Configure runtime effort + native Structured Outputs schema directly (no `<scratchpad>` or `<output>` wrapper parsing).
- **Legacy Fallback Only (Non-Thinking Models):** When running on a model without native internal thinking or schema-constrained decoding, isolate brief deliberation inside `<scratchpad>...</scratchpad>` before emitting the final payload.

#### Production Prompt Template: Isolated Deliberation
> *Legacy fallback template — use only when native thinking / Structured Outputs are unavailable.*

```markdown
You are a Software Engineering Verification Agent.

### Operational Workflow:
1. Briefly verify your plan inside the <scratchpad> block:
   - State the hypothesis.
   - Trace the execution path through the relevant AST symbols.
   - Check that the proposed reproduction command avoids false positives.
   - Confirm proposed actions fit the assigned scope.
2. Once the scratchpad is closed, emit your final JSON payload inside the <output> block.

### Example Format:
<scratchpad>
[Brief reasoning and verification trace]
</scratchpad>
<output>
{
  "finding_id": "AUD-001",
  ...
}
</output>
```

### 5.2 Reasoning Token Budgeting
Match reasoning depth to task complexity using each provider's current runtime controls rather than forced chain-of-thought prompting (verified 2026-12-20):
- **High Effort / Budget:** Reserved for complex architectural audits, concurrent race-condition verification, and cross-module fault localization.
- **Low / Minimal Effort (or Disabled):** Suitable for deterministic lint fixes, single-function AST edits, and structured schema translation. At lower effort on complex tasks, brief nudges (*"Think carefully through the problem"*) can help without bloated CoT templates.

Provider-specific API surfaces (as of `2026-12-20`):
- **Anthropic ([Thinking](https://platform.claude.com/docs/en/build-with-claude/thinking), [Steering Thinking](https://platform.claude.com/docs/en/build-with-claude/thinking-steering-and-cost), [Extended Thinking](https://platform.claude.com/docs/en/build-with-claude/extended-thinking)):** Use **adaptive thinking** (`thinking: {"type": "adaptive"}`) paired with `output_config.effort` (`low`, `medium`, `high`, `xhigh`, `max`; `medium` is default on Opus/Haiku 5.5 and `high` on most other models, and not every model supporting `max` supports `xhigh`) on current-generation Claude models (4.6+ and newer). Manual `thinking: {"type": "enabled", "budget_tokens": N}` is **deprecated** on Claude 4.6 and **rejected (`400 error`)** on Claude 4.7+ / 5.x, and legacy interleaved-thinking beta headers are obsolete under adaptive thinking. See also [Model Deprecations](https://platform.claude.com/docs/en/about-claude/model-deprecations) (retired on Anthropic-operated platforms: 3.7 Sonnet `2026-02-19`, 3.5 Haiku `2026-02-19`, 3 Haiku `2026-04-20`, Sonnet 4 & Opus 4 `2026-06-15`, Opus 4.1 `2026-08-05`, Sonnet 4.5 `2026-11-30`; deprecated: Opus 4.5 retiring `2027-01-22`).
- **OpenAI ([Reasoning](https://developers.openai.com/api/docs/guides/reasoning)):** Use the Responses API with the `developer` role and `reasoning.effort` (`none`, `minimal`, `low`, `medium`, `high`, `xhigh` depending on model; not every model supports `none`) to steer internal reasoning depth without step-by-step prompting directives.
- **Google Gemini ([Thinking Mode](https://aistudio.google.com/docs/thinking)):** Configure `thinkingConfig` with `thinkingLevel` (`minimal`, `low`, `medium`, `high`, `xhigh` depending on model; preferred on newer models, and some models reject `minimal` with HTTP `400`) or `thinkingBudget` / `thinking_budget` (predominantly Gemini 2.5), plus `includeThoughts` / `include_thoughts`. Thought tokens bill at standard output rates (reported via `thoughtsTokenCount`) and interact with `maxOutputTokens` / `max_output_tokens`.
- **DeepSeek ([API Docs](https://api-docs.deepseek.com/), [DeepSeek-V4 arXiv:2606.19348](https://arxiv.org/abs/2606.19348)):** Use active V4 endpoints (`deepseek-v4-pro`, served by `DeepSeek-V4-Pro-0813`, or `deepseek-flash`, served by `DeepSeek-V4.1-Flash-1214`; 1M-token context, up to 384K output). Built-in Thinking Mode is **enabled by default** (high effort) and controlled via request parameters (`thinking.type` and `reasoning_effort` / `reasoning.effort`: `low` / `high` / `max`, or disabled) rather than separate model names; `temperature`, `presence_penalty`, and `frequency_penalty` are ignored while thinking mode is active.
