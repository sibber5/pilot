# Prompt Engineering Research & LLM Capabilities for Coding Agents

This document compiles empirical research, architectural principles, and engineering specifications for prompting frontier Large Language Models (LLMs) and reasoning models within autonomous software engineering systems.

---

## 1. Frontier Reasoning Models vs. Standard Instruction Models

The emergence of models with native reinforcement-learned reasoning and extended thinking alongside standard high-capability instruction and coding models establishes a fundamental bifurcation in prompt architecture.

### 1.1 The Paradigm Shift in Prompting

| Dimension | Standard Instruction & Tool-Use Mode | Native Reasoning / Extended Thinking Mode |
| :--- | :--- | :--- |
| **Primary Mechanism** | Single-pass autoregressive generation conditioned directly on prompt context and system instructions. | Reinforcement Learning-tuned internal Chain-of-Thought (CoT) generation using private hidden reasoning tokens prior to final output. |
| **"Think Step by Step" Directive** | **Essential.** Dramatically improves performance on multi-step logic and code comprehension by allocating output tokens for intermediate reasoning. | **Harmful / Anti-Pattern.** Degrades performance or causes "thinking traps" by interfering with the model's native reinforcement-learned reasoning trajectory. |
| **Prompt Verbosity** | Benefits from rich persona framing, detailed operational instructions, and explicit reasoning steps. | Strongly favors concise, direct, constraint-focused instructions without extraneous persona or stylistic padding. |
| **Few-Shot Prompting** | Highly effective for in-context alignment, format enforcement, and domain-specific code styles. | Can over-constrain the model's internal exploration path; zero-shot prompts with strict target schemas generally outperform few-shot examples. |
| **API Role Hierarchy** | `system` $\rightarrow$ `user` $\rightarrow$ `assistant` | `developer` (or minimal `system`) $\rightarrow$ `user` $\rightarrow$ `assistant` |

*Sources: OpenAI Frontier Documentation [openai.com](https://openai.com); DeepSeek-R1 Technical Report [arXiv:2501.12948](https://arxiv.org/abs/2501.12948); Anthropic Frontier Model Documentation & Prompt Engineering Guide.*

### 1.2 Boundary Delineation & Semantic Delimiters

Models can suffer from semantic ambiguity when user data, file contents, tool outputs, and instructions share the same unstructured text stream. This vulnerability creates instruction-drift and exposes the agent to prompt injection.

#### Empirical Delimiter Standards
1. **XML Tags (Anthropic Specification):** Claude models are explicitly fine-tuned on XML-tagged data. Tags such as `<instructions>`, `<context>`, `<scratchpad>`, and `<code_diff>` serve as explicit semantic boundaries rather than arbitrary tokens.
   - *Rule:* Always use matching closing tags (`<tag>...</tag>`).
   - *Rule:* Isolate untrusted codebase content inside explicit wrapper tags (e.g., `<file_content path="src/main.py">...</file_content>`).
2. **Markdown Headers & Triple Quotes (OpenAI Specification):** OpenAI models parse markdown headings (`### Instruction`, `### Context`) and triple quotes (`"""`) as structural breaks.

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
  <!-- Negative boundaries, token ceilings, forbidden actions -->
</operational_constraints>
```

### 1.3 Anti-Pattern: Hardcoded Model Names in Prompts vs. Capability-Based Conditioning

A prevalent anti-pattern in agentic prompt engineering is conditioning behavioral instructions on specific model brand names or version identifiers (e.g., *"If you are Model X do A; if you are Model Y do B"*). Empirical research on situational awareness and instruction-following demonstrates why this degrades execution reliability:

1. **Lack of Intrinsic Self-Identification:**
   As established in AI situational awareness research (*"Me, Myself, and AI: The Situational Awareness Dataset (SAD) for LLMs"*, Laine et al., July 2024, [arXiv:2407.04694](https://arxiv.org/abs/2407.04694); *"I'm Spartacus, No, I'm Spartacus: Measuring and Understanding LLM Identity Confusion"*, Li et al., Nov 2024, [arXiv:2411.10683](https://arxiv.org/abs/2411.10683)), LLMs do not intrinsically "know" their release names or version numbers from pre-trained weights alone. Names are post-training labels applied via outer system prompts. When models sit behind abstraction gateways, proxy routers, or local runtimes, their internal identity often diverges from the strings hardcoded into prompts.
2. **Attention Bleed & Semantic Priming:**
   Transformers do not branch code; self-attention attends across all prompt tokens. Listing conflicting directives for different models (e.g., *"Model A: do not output scratchpad; Model B: always output scratchpad"*) introduces competing token activations into the context window, causing attention bleed and erratic schema compliance.
3. **Prompt Rot & Unlisted Model Failure:**
   Model version strings rot rapidly across rapid release cycles. When an unlisted model (e.g., open-source models, local fine-tunes, or next-generation releases) ingests the prompt, it encounters undefined conditional branches, forcing it to guess which persona to assume.

#### Production Architecture Standard: Capability-Based Directives
Runtime system prompts and agent instructions must condition behavior strictly on **functional capabilities and active runtime modes**, never on vendor brand names:
- **Correct (Capability-Driven):** *"When operating with native internal reasoning / extended thinking enabled: emit output directly inside `<output>` without conversational preamble. When operating in standard instruction mode (without native thinking): deliberate inside `<scratchpad>` before emitting tool commands."*
- **Incorrect (Brand-Tied Anti-Pattern):** *"If executing under Model X, do A; if executing under Model Y, do B."*

---

## 2. Context Window Dynamics & Degradation

While modern frontier models offer context windows from 128k to 2M+ tokens, effective operational recall and reasoning capacity degrade substantially as contexts expand.

### 2.1 The "Lost in the Middle" Phenomenon

Research by Liu et al. (2024, *Transactions of the ACL*, [arXiv:2307.03172](https://arxiv.org/abs/2307.03172)) demonstrates that LLM retrieval and reasoning follow a U-shaped performance curve:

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
2. **Central Degradation:** When relevant information or key negative constraints are placed in the middle of a long context, retrieval performance drops sharply, often falling below closed-book (zero-context) baselines due to attention dilution from irrelevant tokens.
3. **Context Length Scaling Penalty:** As the total token count of the context window increases, the depth and breadth of the middle degradation zone expand proportionally.

### 2.2 Attention Dilution & "Context Rot" in Multi-Turn Trajectories

In software engineering agents, execution history accumulates tool call records, terminal outputs, file dumps, and compiler errors. Empirical evaluations by Chroma and independent research reveal:
- **Shallow Long-Context Adaptation:** Models maintain robust instruction-following up to roughly 30% to 50% of their theoretical context limit before experiencing a non-linear drop in reasoning fidelity.
- **Noise Saturation:** Unfiltered terminal outputs (e.g., verbose test suite logs, 1,000-line package installation traces) act as cognitive distractors, displacing the activation weights of the core task instructions.

### 2.3 Prompt Caching Mechanics & Cost/Latency Optimization

Prompt caching leverages hardware-level Key-Value (KV) cache reuse across sequential API calls. Understanding provider-specific cache semantics is critical for designing low-latency, cost-effective agent loops.

#### Anthropic Prompt Caching Architecture
- **Hierarchical Prefix Matching:** Cache keys are formed strictly from the byte-level prefix of the request evaluated in order:
  $$\text{Tools} \longrightarrow \text{System Prompt} \longrightarrow \text{Messages}$$
- **Cache Breakpoints (`cache_control`):** Up to 4 explicit breakpoints (`{"type": "ephemeral"}`) can be declared per request.
- **Invalidation Invariant:** A single modified character, whitespace variation, or reordered tool definition at token position $N$ invalidates the cache for all tokens $M \ge N$.
- **Economic & Performance Impact:**
  - **Cache Read Discount:** Typically $0.1\times$ base input cost (a 90% discount on cached tokens).
  - **Cache Write Premium:** Typically $1.25\times$ base input cost.
  - **Time to First Token (TTFT):** Reduces prefill latency by up to 85% for long contexts.
  - **Thresholds:** Minimum 1,024 tokens for standard prefix caching architectures; default Time-to-Live (TTL) is 5 minutes, refreshed upon every cache read.

#### OpenAI Prompt Caching Architecture
- **Automatic Prefix Caching:** Matches identical prefixes $\ge 1,024$ tokens automatically without manual breakpoint placement.
- **Cache Read Discount:** 50% discount on cached input tokens.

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
│ 5. Rolling Agent Trajectory & Scratchpad (Dynamic turns)   │ ──► [Volatile - Appended at end]
└─────────────────────────────────────────────────────────────┘
```

---

## 3. Output Structuring: Raw Markdown vs. Schema Enforcement vs. DSLs

Software development workflows require reliable parsing of agent actions. Choosing the wrong output serialization format introduces tool execution failures, schema drift, or excessive inference overhead.

### 3.1 Structural Comparison

| Dimension | Raw Markdown / Freeform Text | Strict JSON Schema (`strict: true`) | Domain-Specific Language (DSL / Editblocks) |
| :--- | :--- | :--- | :--- |
| **Mechanism** | Standard probabilistic sampling. | Grammar-based Constrained Decoding (CFG / FSM token logit masking). | Compact text tokens parsed via custom regex / state machine. |
| **Syntactic Reliability** | Low (~80–90%). Prone to markdown syntax errors, missing fence tags, unescaped characters. | **Deterministic (100%).** Mathematically guaranteed adherence to schema rules. | High (~95–98%) when paired with strong token anchors. |
| **Schema Key Hallucination** | Frequent under long contexts or complex instructions. | **Zero.** Tokens outside the compiled grammar receive logit score $-\infty$. | Low; limited by simple DSL vocabulary. |
| **First-Request Latency** | Immediate (zero pre-computation). | Moderate initial latency penalty (schema compilation into grammar automaton). | Immediate. |
| **Token Efficiency** | Verbose (markdown headers, conversational padding). | Verbose (repeated JSON keys, escaped quotes, structured boilerplate). | **High.** Eliminates formatting overhead, minimizes token consumption. |
| **Best Used For** | Human-facing explanations, high-level audit summaries, code reviews. | Structured inter-agent handoffs, automated tool invocations, state updates. | Code edits (e.g., Aider search/replace blocks), file diff generation. |

### 3.2 The Constrained Decoding Engine Pipeline

OpenAI Structured Outputs and modern open-source inference engines (e.g., `XGrammar`, `Outlines`, `llama.cpp` GBNF) enforce schema compliance at the sampling loop:

$$\text{JSON Schema / Pydantic} \xrightarrow{\text{Compile}} \text{Context-Free Grammar (CFG)} \xrightarrow{\text{Map}} \text{Automaton States} \xrightarrow{\text{Logit Mask}} \text{Next Token Distribution}$$

1. **Schema Pre-Compilation:** The JSON schema is converted into a pushdown automaton (or finite state machine for regular expressions).
2. **Logit Interception:** At token step $t$, the automaton evaluates the active state and generates an allowed token mask from the tokenizer vocabulary.
3. **Mask Application:** Disallowed token logits are set to $-\infty$, preventing the model from emitting trailing commas, invalid types, or unexpected keys.
4. **State Transition:** The sampled token advances the automaton to state $S_{t+1}$.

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
    target_files: List[str] = Field(min_items=1, description="List of file paths involved")
    target_symbols: List[str] = Field(min_items=1, description="Classes, methods, or functions implicated")
    root_cause_analysis: str = Field(description="Technical explanation of the fault mechanism")
    acceptance_criteria: str = Field(description="Explicit criteria required to confirm defect resolution")
    reproduction: ReproductionCommand
    confidence_score: float = Field(ge=0.0, le=1.0, description="Verification certainty score")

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

---

## 4. Instruction-Following Fidelity & Constraint Enforcement

### 4.1 The Mechanics of Negation Neglect

LLMs frequently fail to adhere to negative constraints (e.g., *"Do not touch test files"*, *"Never modify the public API"*). Research on instruction-following benchmarks (IFEval, ManyIFEval) identifies the core drivers of this behavior:
1. **Token Attention Activation:** When a prompt mentions *"Do not edit `tests/test_auth.py`"*, the self-attention mechanism activates representations for `tests`, `test_auth`, and `edit`. The negative operator (`not`) has weaker contextual binding than the high-salience nouns.
2. **The "Pink Elephant" Bias:** Directing an autoregressive model toward what to avoid inevitably primes its probability distribution toward those exact semantic tokens.
3. **Multi-Constraint Degradation:** Research demonstrates that instruction-following compliance degrades non-linearly as the number of simultaneous constraints increases.

### 4.2 Techniques for Enforcing Hard Constraints

To achieve deterministic compliance with negative rules without triggering refusal behaviors:

#### 1. Positive Behavioral Reformulation
Convert every negative boundary into an exclusive positive directive:
- **Negative (Failure-Prone):** *"Do not modify any file except `src/parser.py`."*
- **Positive Reformulation:** *"Limit all file write operations strictly to `src/parser.py`. If any other file requires modification, immediately abort and emit an escalation flag."*

#### 2. Structural Isolation of Invariants
Place hard negative constraints in an explicit `<invariants>` block located at the **very beginning** and repeated in concise bullet points at the **very end** of the prompt (leveraging primacy and recency biases).

#### 3. Execution Wrapper Gating
Never rely on prompt instructions alone for critical constraints. Implement programmatic pre-execution hooks in the agent harness that validate tool arguments before running them (e.g., intercepting file edits to forbidden paths before disk I/O).

---

## 5. Structured Scratchpads & Chain-of-Thought Isolation

For models operating in standard instruction mode (without native internal thinking), enforcing an isolated scratchpad prevents reasoning tokens from polluting tool-call payloads or final output interfaces.

### 5.1 The Scratchpad Contract
Instruct the model to execute a mandatory deliberation step inside `<scratchpad>...</scratchpad>` tags before producing tool calls or structured JSON.

#### Production Prompt Template: Isolated Deliberation
```markdown
You are a Software Engineering Verification Agent.

### Operational Workflow:
1. Conduct your step-by-step reasoning inside the <scratchpad> block:
   - State the hypothesis.
   - Trace the execution path through the relevant AST symbols.
   - Verify that your proposed reproduction command does not produce false positives.
   - Check all proposed actions against the operational constraints.
2. Once the scratchpad is closed, output your final result strictly within the <output> block.

### Example Format:
<scratchpad>
[Private reasoning and verification trace]
</scratchpad>
<output>
{
  "finding_id": "AUD-001",
  ...
}
</output>
```

### 5.2 Reasoning Token Budgeting
When using models with adjustable reasoning budgets (such as configurable extended thinking or reasoning effort parameters):
- **High Budget (10k+ reasoning tokens):** Reserved for complex architectural audits, concurrent race-condition verification, and cross-module fault localization.
- **Low/Zero Budget:** Suitable for deterministic lint fixes, single-function AST edits, and structured schema translation.
