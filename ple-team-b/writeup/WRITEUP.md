# <Title> — Team B

**Repo:** <GitHub URL> · **Commit:** `<40-char SHA>` · **Model:** `google-cloud/<id>` · **Judge:** <judge model>

<!-- Total ≤ 2,000 words. Each section has one owner; keep to its word budget. -->

## Headline (~100 words) — owner: Sumit (P2)

## Architecture + Fig 1 (~250 words) — owner: Aalikhya (P9)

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

## Judge and limitations (~150 words) — owner: Ishika (P6)
