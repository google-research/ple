"""ple_core: the shared core of our PLE harness, built by all 10 members.

Each sub-module has one owner (see README.md and .github/CODEOWNERS):

    types.py, bridge.py, model_client.py   P1  Platform
    loop.py                                P2 + P10  reference agent loop
    readers/                               P3  Document readers
    playbooks/                             P4  Discipline playbooks
    (eval_tools/ at the repo root)         P5  Eval tooling
    context.py                             P6  Context & budget
    tools/                                 P7  Engineering tools
    verify/                                P8  Verifier
    writers/                               P9  Deliverable writer

The function names and arguments each part gives the others are fixed by
tests/test_contracts.py. Change a contract only with agreement from everyone
who calls it.
"""

__version__ = "0.1.0"
