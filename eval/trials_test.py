# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Tests for Harbor trial discovery."""

import json
import pathlib
import tempfile
import unittest

from eval import run


class TrialsByTaskTest(unittest.TestCase):

  def test_unfinished_trial_does_not_hide_completed_trial(self):
    with tempfile.TemporaryDirectory() as tmp:
      job = pathlib.Path(tmp)
      completed = job / "demo__a"
      unfinished = job / "demo__b"
      for trial in (completed, unfinished):
        trial.mkdir()
        (trial / "config.json").write_text(
            json.dumps({"task": {"path": "tasks/demo"}}), encoding="utf-8"
        )
      self.assertEqual(run.trials_by_task(job), {})
      (completed / "result.json").write_text("{}", encoding="utf-8")
      self.assertEqual(run.trials_by_task(job), {"demo": completed})


if __name__ == "__main__":
  unittest.main()
