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

"""Offline checks for task downloads and staging on different filesystems."""

import pathlib
import tempfile
import types
import unittest
from unittest import mock

from eval import run


class TaskPathsTest(unittest.TestCase):

  def setUp(self):
    tmp = tempfile.TemporaryDirectory()
    self.addCleanup(tmp.cleanup)
    self.root = pathlib.Path(tmp.name)
    self.pin = ("test/tasks", "a" * 40)
    self.cache = self.root / run.TASKS_CACHE / self.pin[1]
    self.task = self.cache / "tasks" / "example"
    self.marker = self.cache / ".finished" / "example"
    self._download()

  def _download(self, **unused_kwargs):
    self.task.mkdir(parents=True, exist_ok=True)
    (self.task / "task.toml").write_text(
        '[metadata]\ngrading = "checks"\n', encoding="utf-8"
    )
    (self.task / "Outline.txt").write_text("v2", encoding="utf-8")

  def _resolve(self, *paths, offline=False):
    tree = [types.SimpleNamespace(path=p) for p in paths]
    with (
        mock.patch.object(run.stack, "cache_root", return_value=self.root),
        mock.patch("huggingface_hub.snapshot_download", self._download),
        mock.patch("huggingface_hub.get_cached_repo_tree", return_value=tree),
    ):
      if offline:
        with mock.patch.object(
            run, "latest_revision", side_effect=run.HubUnreachable("offline")
        ):
          return run.resolve_tasks(["example"], None, {})
      return run.resolve_tasks(["example"], None, {}, pin=self.pin)

  def test_collapsed_download_never_marked_finished(self):
    with self.assertRaisesRegex(run.TasksError, "outline.txt"):
      self._resolve(
          "tasks/example/task.toml",
          "tasks/example/Outline.txt",
          "tasks/example/outline.txt",
      )
    self.assertFalse(self.marker.exists())

  def test_legacy_marker_cannot_bypass_validation(self):
    self.marker.parent.mkdir()
    self.marker.touch()
    self.assertFalse(run._usable(self.cache, "example"))
    paths = (
        "tasks/example/task.toml",
        "tasks/example/Outline.txt",
        "tasks/example/outline.txt",
    )
    with self.assertRaises(run.TasksError):
      self._resolve(*paths)
    with self.assertRaises(run.HubUnreachable):
      self._resolve(*paths, offline=True)

  def test_manifest_must_cover_selected_task(self):
    with self.assertRaisesRegex(run.TasksError, "task.toml"):
      self._resolve("tasks/example-other/task.toml")
    self.assertFalse(self.marker.exists())

  def test_intact_legacy_task_reused_without_downloading(self):
    self.marker.parent.mkdir()
    self.marker.touch()
    paths = (
        "tasks/example/task.toml",
        "tasks/example/Outline.txt",
        "tasks/other/outline.txt",
    )
    with mock.patch.object(self, "_download") as download:
      self.assertEqual(
          self._resolve(*paths, offline=True), {"example": self.task}
      )
      found = self._resolve(*paths)
      download.assert_not_called()
    self.assertEqual(found["example"], self.task)
    self.assertTrue(run._usable(self.cache, "example"))

  def test_staging_checks_destination_before_replacing_task(self):
    dest = self.root / "out" / "tasks"
    old = dest / "example"
    old.mkdir(parents=True)
    (old / "keep").touch()
    # Model a case-sensitive source and a case-insensitive destination.
    tree = [(str(self.task), [], ["task.toml", "Outline.txt", "outline.txt"])]
    touch = pathlib.Path.touch

    def insensitive_touch(path, *args, **kwargs):
      return touch(path.with_name(path.name.lower()), *args, **kwargs)

    with (
        mock.patch.object(run.os, "walk", return_value=tree),
        mock.patch.object(pathlib.Path, "touch", insensitive_touch),
        self.assertRaisesRegex(run.TasksError, "collide"),
    ):
      run.stage_tasks({"example": self.task}, dest, None)
    self.assertTrue((old / "keep").is_file())

  def test_staging_keeps_distinct_directories_and_skips_bytecode(self):
    (self.task / "sub").mkdir()
    (self.task / "sub" / "outline.txt").touch()
    (self.task / "__pycache__").mkdir()
    dest = self.root / "out" / "tasks"
    with mock.patch.object(tempfile, "TemporaryDirectory") as probe:
      task = run.stage_tasks({"example": self.task}, dest, None)["example"]
      probe.assert_not_called()
    self.assertTrue((task / "Outline.txt").is_file())
    self.assertTrue((task / "sub" / "outline.txt").is_file())
    self.assertFalse((task / "__pycache__").exists())


if __name__ == "__main__":
  unittest.main()
