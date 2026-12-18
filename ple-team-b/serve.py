"""Entry point the evaluator starts (owner: P1).

Starts the kit's WebSocket server on $PORT; each task is handed to
harness.solve(session), and taskbridge always sends `done` (or `error`).
"""

import harness
from ple_core import taskbridge

if __name__ == "__main__":
  taskbridge.run(harness.solve)
