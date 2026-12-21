# <Title> — Team B

**Repo:** <GitHub URL> · **Commit:** `<40-char SHA>` · **Model:** `google-cloud/<id>` · **Judge:** <judge model>

<!-- Total ≤ 2,000 words. Each section has one owner; keep to its word budget. -->

## Headline (~100 words) — owner: Sumit (P2)

## Architecture + Fig 1 (~250 words) — owner: Aalikhya (P9)

Team B (`ple-team-b`) builds on `ple-core`, our shared, modular agent harness engineered for Physical-Engineering's Last Exam (PLE). Because Stage 2 executes each of the 56 hidden tasks inside an isolated container (2 CPUs, 4 GB RAM, read-only `/opt/harness`, no external web access or custom APIs) over a live WebSocket `taskbridge.Session`, our architecture decouples protocol plumbing, engineering reasoning, artifact synthesis, and self-verification behind strict module contracts enforced by `tests/test_contracts.py`:

1. **Orchestration & Budget (`serve.py`, `harness.py`, `loop.py`, `context.py`):** Incoming tasks enter `ple-team-b/serve.py` and dispatch to `harness.solve(session)` (configured in `submission.yaml`). On startup, `playbooks` identifies the discipline (structural, civil, electrical, or mechanical) and injects domain checks into the system prompt. `context.py` monitors token budgets and shrinks history cleanly so long-horizon investigations avoid early timeouts or truncation.
2. **Typed Engineering Tools (`tools.Toolbox`, `readers`):** Inside `run_loop`, the model calls typed tools over `taskbridge.py`—combining `readers/` for multi-file CAD/PDF ingestion, unit conversions, and MCP utilities—to ground calculations reproducibly rather than relying on fragile mental math.
3. **Deterministic Deliverable Writers (`writers/`):** PLE grades real engineering artifacts, not chat prose. Our `writers/` pipeline compiles Markdown and structured JSON specs into submission-ready `.docx`, `.pdf`, `.xlsx` (preserving live `=` formulas, numeric coercion, and PASS/FAIL styling), `.csv`, and IFC4 `.ifc` BIM models, embedding figures and sanitizing edge cases so deliverables never ship empty or corrupt.
4. **Pre-Submission Verification (`verify/`):** Before returning `writers.final_message()`, `extract_checklist` and `verify` inspect container outputs and trigger targeted fix rounds (`PLE_VERIFY_ROUNDS=1`) whenever any requirement fails.

![Fig 1: Team B and ple-core Harness Architecture](fig1_architecture.png)
*Fig 1: End-to-end execution flow inside the isolated PLE container—from the WebSocket evaluator and `ple-team-b/serve.py` through discipline playbooks, context-budgeted tool execution, multi-format deliverable writers, and pre-submission verification.*

## Insight and failure analysis + Fig 3 (~500 words) — owner: Ashmitha (P7)

## Task walkthrough vs. a licensed engineer (~450 words) — owner: Sania (P4)

Our agent approaches an engineering task through a structured workflow combining discipline-specific guidance, tool-assisted execution, deliverable generation and verification. A licensed engineer follows a similar broad process but brings professional experience, contextual judgment and responsibility that an automated system cannot independently provide.

**1. Understanding the task:** When a task arrives, the agent uses the P4 playbook module to identify its engineering discipline: structural, civil, electrical, mechanical or general. The `detect_discipline()` function uses keyword matching to classify the instruction. The `playbook()` function then combines the general checklist with the relevant discipline-specific checklist. These checklists provide domain-oriented reminders to guide the model while working on the task. A licensed engineer, in comparison, interprets the brief using professional education, project experience, applicable standards and knowledge of site-specific and client requirements.

**2. Execution and tool use:** The agent follows a Plan–Act–Observe loop. The model receives the conversation history and available tool specifications, decides what action to take, and invokes tools through the toolbox. Tool results are added to the conversation history so the model can use them in subsequent steps. This process repeats until the agent produces its final response. The `context.py` module maintains conversation and tool history, while the `Budget` component tracks remaining time and model turns. When the context becomes too large, older tool results can be shortened to make room for ongoing work. A human engineer performs comparable activities through calculations, engineering software, document reviews and coordination, applying professional judgment throughout.

**3. Deliverable generation:** Instead of returning only conversational text, the agent can turn Markdown content into requested files. The P9 writers module supports PDF generation using ReportLab, DOCX generation using `python-docx`, and XLSX generation using `openpyxl`. For Excel workbooks, Markdown headings create separate sheets, while tables and comma-separated content populate them. Other supported extensions are written as text. This makes the output easier to inspect and use in a project workflow. A licensed engineer would prepare or review similar reports and spreadsheets, checking their assumptions, calculations and presentation.

**4. Verification and limitations:** The P8 verifier checks whether requested deliverables exist, are non-empty and can be opened. It also checks whether PDF, DOCX and XLSX files contain text and whether the final response mentions the requested files. These are useful structural checks, but they do not establish that engineering calculations are correct, designs are safe or applicable codes have been satisfied.

Ultimately, the agent provides a repeatable, tool-assisted workflow that can reduce routine document-production effort. However, a licensed engineer remains essential for resolving ambiguity, validating assumptions, interpreting applicable codes, assessing safety and taking professional responsibility for engineering decisions. The agent is therefore best viewed as an assistant supporting engineering work, with consequential outputs requiring qualified human review.

## Cross-model comparison (~250 words) — owner: Sumit (P2)

| Model | Dev score | Tokens / task | Minutes / task |
|---|---|---|---|

## Efficiency + Fig 2 (~300 words) — owner: Ishika (P6)

In baseline runs, a single task burned roughly 4M input tokens. The starter `ple_core/context.py` caused much of that waste: once history passed `SOFT_LIMIT_CHARS`, it kept only the front of older tool outputs. That cut off Python tracebacks, final numbers, and summary tables sitting at the end. The agent forgot units, values, and file paths, so it kept re-reading the same large PDFs and spreadsheets.

Our P6 upgrade in `ple_core/context.py` fixes this in four ways without breaking existing callers:

1. **Pinned engineering memory:** `set_pinned()` and `pin_note()` keep key facts—file lists, deliverable paths, hard constraints, verified numbers, and the plan—inside the system prompt (index `0`). Neither `render()` nor `shrink()` drops them, and `len(render()) == len(messages)` holds.
2. **Cache-friendly head+tail compaction:** Below `SOFT_LIMIT_CHARS`, `render()` leaves old messages untouched so Claude and Gemini prompt caches stay warm. Above it, the newest 12 tool results stay verbatim, duplicate older outputs (even with different trailing time notes) collapse to a one-line link to the latest copy, and other long outputs keep their first 60% and last 40%.
3. **Pairing-safe emergency shrink:** On `ContextFull` (HTTP 400), `shrink()` collapses duplicates first and compacts results step by step without breaking `tool_calls` / `tool_call_id` pairs.
4. **Phase budgets and stall nudges:** `Budget.sub_budget()` slices time and turns across Planner, Executor, Reviewer, and Fix under the 6-hour clock. `record_usage()` totals tokens across phases, `note()` flags low turns, and `record_call()` nudges the agent after 3 identical failing calls.

![Fig 2: Mean dev score vs. tokens per task](fig2_score_vs_cost.png)
*Fig 2: Mean dev score vs. tokens per task (`[TBD: insert plot after VM evals]`). Baseline vs. P6 (8-task subset): `[TBD: score, tokens/task, min/task]`.*

## Judge and limitations (~150 words) — owner: Ishika (P6)

PLE grades deliverables from `0` to `1` across three modes: deterministic programmatic checks (`checks`), an LLM rubric judge (`rubric`), or both (`checks-judge`). To keep comparisons fair, Team B uses one fixed judge model (`[TBD: judge model]`), the same task subset, and the same `ple-core` commit across every ablation row.

Several practical limits still apply. Open-ended rubric scores can shift slightly between judge runs, so small differences on an 8-task subset should be treated carefully until confirmed on all 29 dev tasks. Inside the sandbox (2 CPUs, 4 GB RAM, no internet), the agent also cannot open commercial CAD or FEA software. Context compaction involves a real trade-off too: after `ContextFull`, very large spreadsheets or PDFs may still need a targeted re-read for omitted middle rows. Finally, our automated checks confirm files, units, and sanity bounds—they do not replace a licensed engineer's review or stamp.
