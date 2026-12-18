# ple-core

The shared core of our harness for **Physical-Engineering's Last Exam (PLE)**, built by all 10 members of our DIAT winter-internship group. Each of our two Kaggle teams builds its own repo (`ple-team-a`, `ple-team-b`) on top of this core and adds its own agent strategy.

The core is meant to be **public**, with the link posted on the competition forum, because teams may not share code privately.

## How it fits together

```
 Evaluator ──WebSocket──► serve.py ──► harness.solve(session)          (team repo: P2 / P10)
                                         │
              playbooks (P4) ──► system prompt        verify (P8) ──► fix round
                                         │                  ▲
                         loop.run_loop ◄─┴─► model_client (P1) ──► LLM
                           │      ▲
               context (P6)│      │ tool results
                           ▼      │
                     tools.Toolbox (P7) ── readers (P3), writers (P9), units, MCP
                           │
                       bridge (P1) = taskbridge.Session ──► task container
```

`ple_core/taskbridge.py` is the official kit's protocol code (Apache-2.0, unchanged). Everything else is ours.

## Who owns what

| Part | Owner (team) | Files | Contract (fixed by `tests/test_contracts.py`) |
|---|---|---|---|
| P1 Platform | Piyush (A) | `ple_core/bridge.py`, `model_client.py`, `types.py`, `template/serve.py`, `scripts/`, `.github/` (repo root) | `Bridge` methods · `ModelClient.chat(bridge, messages, tools)` |
| P2 Strategy (Team B) | Sumit (B) | `template/harness.py` → `ple-team-b/harness.py`, `ple_core/loop.py` | `solve(session) -> str` · `run_loop(...)` |
| P3 Document readers | Roshni (A) | `ple_core/readers/` | `parse_bytes(name, data)` · `read_doc(bridge, path)` → `Doc` |
| P4 Playbooks | Sania (B) | `ple_core/playbooks/` | `detect_discipline(text)` · `playbook(discipline)` |
| P5 Eval tooling | Harshit (A) | `eval_tools/` | `collect.py`, `plots.py`, `failure_labels.csv` |
| P6 Context & budget | Ishika (B) | `ple_core/context.py` | `Context.add/render/shrink` · `Budget.left/wrap_up` |
| P7 Engineering tools | Ashmitha (B) | `ple_core/tools/` | `Toolbox.specs` · `Toolbox.call(name, args)` |
| P8 Verifier | Vansh (A) | `ple_core/verify/` | `extract_checklist(text)` · `verify(bridge, checklist, final)` → `[Issue]` |
| P9 Deliverable writer | Aalikhya (B) | `ple_core/writers/` | `render(path, md)` · `write(bridge, path, md)` · `final_message(...)` |
| P10 Strategy (Team A) | Gazal (A) | `ple-team-a/harness.py`, `ple_core/loop.py` | `solve(session) -> str` |

**Team A** = our registered Kaggle team: Piyush, Harshit, Gazal, Roshni, Vansh. **Team B** = Sumit, Sania, Ishika, Ashmitha, Aalikhya. Every part lives in the shared core and is used by both teams; only `harness.py` and the writeup are team-specific.

Every part already has working starter code. Your job is to make your part better, not to start from an empty file. Each module's docstring lists ideas.

## Quick start (no Docker, no API key, no cost)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q                      # 21 tests: contracts, each part, end-to-end
python examples/dry_run.py     # runs serve.py over the real WebSocket protocol on a toy task
```

The dry run starts the real `serve.py`, connects a fake evaluator (`examples/fake_evaluator.py`) and uses a scripted model (`ple_core/testing.py`), so you can test your part end to end in seconds.

To try a **real model** for free, use a Google AI Studio key (local runs only; never commit it):

```bash
export OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
export OPENAI_API_KEY=<your AI Studio key>
export MODEL_NAME=<a Gemini model id>
python examples/dry_run.py --live
```

## Real evaluation (official kit)

Needs Docker and [uv](https://docs.astral.sh/uv/). In a clone of [google-research/ple](https://github.com/google-research/ple):

```bash
uv run python -m kit check ../ple-team-a          # build, smoke test, protocol + MCP checks
uv run python eval/run.py ../ple-team-a --tasks <id>,<id>
```

See `eval_tools/README.md` for turning runs into the writeup figures.

## Team repos

```bash
python scripts/make_team_repo.py ../ple-team-a --name ple-team-a --verify-rounds 2   # once
python scripts/sync_core.py ../ple-team-a                                            # after core changes
```

Never edit `ple_core/` inside a team repo; change it here by pull request, then sync.

## Rules we must not break

- Never read the dev-set graders, reference files or our own `artifacts/` from the harness, and never branch on a specific task.
- `artifacts/` are produced only by `eval/run.py` with the model named in `submission.yaml`. Never edit them by hand.
- No API keys in any repo. The harness talks only to the model endpoint (no web search, no other hosts).

## License

Apache-2.0 (see `LICENSE`).
