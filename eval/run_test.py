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

"""Tests for the local evaluator."""

import hashlib
import pathlib
import tempfile
import unittest
from unittest import mock

from eval import run


class TaskImageTest(unittest.TestCase):

  def test_mode_change_invalidates_image_but_preserves_manifest(self):
    with tempfile.TemporaryDirectory() as tmp:
      task = pathlib.Path(tmp)
      env = task / "environment"
      env.mkdir()
      script = env / "start.sh"
      script.write_bytes(b"#!/bin/sh\n")
      script.chmod(0o644)
      digest = hashlib.sha256(script.read_bytes()).hexdigest()
      manifest = hashlib.sha256(f"{digest}  start.sh\n".encode()).hexdigest()

      with (
          mock.patch.object(run.build, "locked"),
          mock.patch.object(run.stack, "cache_root", return_value=task),
          mock.patch.object(run, "_built", side_effect=lambda t, e, tag: tag),
      ):
        first = run.task_image(task)
        self.assertEqual(first, run.task_image(task))
        self.assertEqual(run.tree_sha256(env), manifest)
        script.chmod(0o755)
        self.assertNotEqual(first, run.task_image(task))
        self.assertEqual(run.tree_sha256(env), manifest)


if __name__ == "__main__":
  unittest.main()
