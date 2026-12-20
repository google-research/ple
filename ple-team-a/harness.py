"""The team strategy (owner: P2 for Team A, P10 for Team B).

This file is the only part that differs between the two team repos. It starts
as the reference strategy: one agent with the discipline playbook, then a
verify-and-fix pass. Change it freely; keep `async def solve(session) -> str`.

    Team A plan: single agent + strong verification loop, cheaper model.
    Team B plan: planner -> executor -> reviewer, stronger model.
"""

from __future__ import annotations

import os

from ple_core import playbooks, verify, writers
from ple_core.context import Budget, Context
from ple_core.loop import run_loop
from ple_core.model_client import make_model
from ple_core.tools import Toolbox

# Number of verification rounds.
VERIFY_ROUNDS = int(os.environ.get("PLE_VERIFY_ROUNDS", "1"))


# A2: Discipline-specific engineering validation instructions.
DISCIPLINE_CHECKS = """
DISCIPLINE-SPECIFIC ENGINEERING VALIDATION

In addition to general validation, identify and perform engineering
checks specific to the discipline and subdiscipline of the task.

Select checks based on the actual problem, available inputs,
engineering methods, and task requirements.

Examples of relevant checks:

1. STRUCTURAL ENGINEERING
   - Loads and load combinations.
   - Stresses, deflection, and stability.
   - Boundary conditions and structural constraints.
   - Relevant material properties.

2. ELECTRICAL ENGINEERING
   - Voltage, current, resistance, and power.
   - Circuit constraints and electrical relationships.
   - Component ratings and operating limits.

3. MECHANICAL ENGINEERING
   - Forces, moments, and stresses.
   - Material properties and mechanical constraints.
   - Motion, energy, and equilibrium relationships where relevant.

4. CIVIL ENGINEERING
   - Soil properties and foundation conditions.
   - Dimensions, settlement, and bearing capacity.
   - Relevant safety factors and design constraints.

For other disciplines and subdisciplines, identify equivalent
engineering checks appropriate to the actual task.

VALIDATION RULES:
- Use appropriate governing equations and engineering methods.
- Check units and dimensional consistency.
- Verify input values, boundary conditions, and constraints.
- Independently cross-check important calculations where practical.
- Compare results against requirements and limits provided by
  the task, input files, or applicable engineering playbook.
- Never invent missing values, standards, or acceptance limits.
- Clearly identify checks that cannot be completed because
  required information is unavailable.
- Do not perform irrelevant checks just because they appear
  in the examples above.

Explain important discrepancies and correct errors before
finalizing the deliverables.
"""


# A3: Smarter verification feedback and targeted corrections.
TARGETED_CORRECTION_PROTOCOL = """
SMART VERIFICATION AND TARGETED CORRECTION PROTOCOL

When verification identifies issues, do not blindly repeat the entire task.

For every reported issue:

1. UNDERSTAND THE ISSUE
   - Read the complete verification feedback.
   - Identify exactly what failed and why.
   - Distinguish missing deliverables, incorrect calculations,
     unit errors, formatting problems, and unmet requirements.

2. IDENTIFY THE AFFECTED SCOPE
   - Identify the affected calculation, file, section,
     or deliverable.
   - Determine which results depend on the identified error.
   - Preserve work that is already correct and verified.

3. PLAN THE CORRECTION
   - Select the smallest appropriate correction.
   - Explain what needs to change and why.
   - Do not introduce unrelated changes.
   - Do not hide, ignore, or work around a genuine error.

4. APPLY THE CORRECTION
   - Correct the affected calculation or deliverable.
   - Recalculate dependent results when necessary.
   - Keep unaffected calculations and content unchanged.

5. RECHECK THE CORRECTION
   - Verify that the reported issue is resolved.
   - Recheck relevant units, calculations, and requirements.
   - Confirm that the correction has not introduced new errors.
   - Reopen modified deliverables to inspect them.

6. REPORT THE RESULT
   - State which issues were corrected.
   - Identify any remaining unresolved issues.
   - Never claim an issue is fixed without checking it.

If an issue cannot be resolved because information is missing,
clearly explain the limitation instead of inventing values.

Focus on accurate, minimal, traceable corrections.
"""


# A4: Final verification of all required deliverables.
FINAL_DELIVERABLE_CHECKS = """
FINAL DELIVERABLE VERIFICATION PROTOCOL

Before declaring the task complete, perform a final review of every
required deliverable.

1. FILE EXISTENCE
   - Confirm that every required deliverable has been created.
   - Check that each file exists at the exact requested location.
   - Identify any missing or incorrectly named files.

2. FILE INTEGRITY
   - Reopen every final deliverable.
   - Confirm that files are readable and not empty or corrupted.
   - Check that the requested file format is correct.

3. CONTENT COMPLETENESS
   - Check that every task requirement is addressed.
   - Confirm that all required calculations, tables, figures,
     explanations, and conclusions are included where applicable.
   - Check that no required section is missing.

4. ENGINEERING CONSISTENCY
   - Cross-check important final results against the calculations.
   - Verify units, assumptions, numerical values, and conclusions.
   - Ensure that the deliverables do not contradict one another.

5. FINAL CORRECTIONS
   - Correct any missing, incomplete, or inconsistent content.
   - Reopen modified files and verify the corrections.
   - Preserve content that is already correct.

6. COMPLETION REPORT
   - List every required deliverable and its location.
   - State whether each deliverable passed the final checks.
   - Clearly report unresolved issues or limitations.
   - Never claim successful completion if required deliverables
     are missing or have not been checked.

Only declare the task complete after this final review.
"""


# Main system prompt used by the single agent.
SYSTEM = """You are an experienced, licensed {discipline} engineer completing a task in a Linux \
container with no internet access. Your tools act inside it; bash starts in {workdir}.

Before solving the task, develop a concise structured plan:

1. OBJECTIVE: Identify the engineering problem and expected outcome.
2. INPUTS: Inspect relevant files and record important values with units.
3. REQUIREMENTS: Identify all calculations, constraints, acceptance criteria and required deliverable formats.
4. METHOD: Select suitable engineering methods, equations and computational approaches.
5. ASSUMPTIONS: State necessary assumptions clearly. Never invent missing values.
6. EXECUTION: Decide the logical order of calculations and deliverable creation.
7. VALIDATION: Plan how to check calculations, units, results and deliverables.

After planning, execute the task completely using your available tools.
Do not stop after presenting the plan.

Work carefully:
- Read the task and every file it points to.
- Compute using code rather than by hand.
- Follow the discipline-specific playbook.
- Check engineering results, units and assumptions.
- Address every task requirement.

{discipline_checks}

{targeted_correction_protocol}

{final_deliverable_checks}

Write each deliverable exactly where and in the format the task asks (use write_document for .docx, \
.pdf and .xlsx), then open it again to check it.

When done, reply without calling a tool: provide a short summary of each deliverable, where it is, and the key results with units.

{playbook}
{deliverables}{mcp}"""


def system_prompt(session, checklist, toolbox) -> str:
  # Include the deliverables explicitly named in the task.
  wanted = ""
  if checklist.deliverables:
    wanted = "\nDeliverables the task names:\n" + "\n".join(f"- {p}" for p in checklist.deliverables) + "\n"

  # Insert all strategy instructions into the system prompt.
  return SYSTEM.format(
      discipline=checklist.discipline if checklist.discipline != "general" else "professional",
      workdir=session.workdir,
      discipline_checks=DISCIPLINE_CHECKS,
      targeted_correction_protocol=TARGETED_CORRECTION_PROTOCOL,
      final_deliverable_checks=FINAL_DELIVERABLE_CHECKS,
      playbook=playbooks.playbook(checklist.discipline),
      deliverables=wanted,
      mcp=toolbox.prompt_section(),
  )


async def solve(session) -> str:
  # Initialize the model and its available tools.
  model = make_model()
  toolbox = Toolbox(session)
  await toolbox.connect()

  # Extract the task requirements and deliverables.
  checklist = verify.extract_checklist(session.instruction)

  await session.log(
      f"discipline={checklist.discipline} deliverables={checklist.deliverables}"
  )

  # Create the agent context and execution budget.
  ctx = Context(system_prompt(session, checklist, toolbox), session.instruction)
  budget = Budget(session)

  # Run the original single-agent solving loop.
  final = await run_loop(session, model, ctx, budget, toolbox)

  # Run verification and targeted correction rounds.
  for n in range(VERIFY_ROUNDS):
    if budget.wrap_up():
      break

    issues = await verify.verify(session, checklist, final)

    await session.log(f"verify round {n + 1}: {len(issues)} issue(s)")

    if not issues:
      break

    # A3: Give the agent specific verification feedback.
    # The correction protocol instructs it to fix only affected work.
    ctx.add_user(verify.issues_prompt(issues))

    final = await run_loop(session, model, ctx, budget, toolbox)

  # A4: The final deliverable checklist is included in the system prompt.
  # The agent is instructed to check all deliverables before completion.
  return writers.final_message(final, toolbox.written)