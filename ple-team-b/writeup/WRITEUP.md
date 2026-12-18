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

## Cross-model comparison (~250 words) — owner: Sumit (P2)

| Model | Dev score | Tokens / task | Minutes / task |
|---|---|---|---|

## Efficiency + Fig 2 (~300 words) — owner: Ishika (P6)

## Judge and limitations (~150 words) — owner: Ishika (P6)
