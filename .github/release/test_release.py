"""Exercise release decisions without GitHub credentials or writes."""

import unittest
from unittest.mock import patch

import impact
import plan

SHA = "a" * 40
BASE = "b" * 40
PREVIOUS = "v1.2.3"
VERSION = "v1.2.4"


class ReleaseTests(unittest.TestCase):
    @patch.object(plan, "target", return_value=(PREVIOUS, VERSION))
    @patch.object(plan, "run")
    def test_check_and_weekly_agree(self, run, target):
        for mode in ("check", "weekly"):
            for path, decision in [
                ("docs/test.md", "skipped"), ("Dockerfile", "skipped"), ("compose.yaml", "skipped"),
                ("src/unknown", "manual"), ("deploy/Dockerfile", "manual"),
            ]:
                with self.subTest(mode=mode, path=path):
                    run.return_value = path + "\0"
                    self.assertEqual(plan.plan(mode, "", SHA)["decision"], decision)

    @patch.object(plan, "target", return_value=(PREVIOUS, VERSION))
    @patch.object(plan, "dependency_source", return_value=True)
    @patch.object(impact, "compare", return_value=("candidate", "Compatible dependency update"))
    def test_local_docker_files_with_release_dependencies(self, compare, source, target):
        deps = ["go.mod", *impact.DOCKERFILES]
        diff = "\0".join(["Dockerfile", "compose.yaml", *deps, ""])
        with patch.object(plan, "run", return_value=diff):
            for mode in ("check", "weekly"):
                self.assertEqual(plan.plan(mode, "", SHA)["decision"], "candidate")
                source.assert_called_with("refs/tags/" + PREVIOUS, SHA, deps)
                compare.assert_called_with("refs/tags/" + PREVIOUS, SHA, deps)

    def test_dependency_only_update(self):
        def snapshot(version):
            return {"direct": []}, ("1.26.0", ""), {"example.org/test": version}

        for version, decision in [("1.1.0", "skipped"), ("1.2.0", "candidate"), ("2.0.0", "manual")]:
            with patch.object(impact, "snapshot", side_effect=[snapshot("1.1.0"), snapshot(version)]):
                self.assertEqual(impact.compare(BASE, SHA, ["go.mod", "go.sum"])[0], decision)

    def test_draft_blocks_publication(self):
        with patch.object(plan, "pages", return_value=[{"tag_name": VERSION, "draft": True}]):
            with self.assertRaisesRegex(ValueError, "draft"):
                plan.history()

    @patch.object(plan, "commit", return_value=SHA)
    @patch.object(plan.subprocess, "run")
    @patch.object(plan, "history", return_value=({}, PREVIOUS))
    def test_unpublished_tag_blocks_new_version(self, *_):
        with patch.object(plan, "run", return_value=PREVIOUS + "\n" + VERSION):
            with self.assertRaisesRegex(ValueError, "unpublished tag"):
                plan.plan("weekly", "", SHA)
            self.assertEqual(plan.plan("tag", VERSION, SHA)["decision"], "candidate")

    def test_human_dependency_pr_requires_review(self):
        pr = {"merged_at": "today", "base": {"ref": "main"}, "user": {"login": "human"}}
        with patch.object(plan, "run", return_value=SHA), patch.object(plan, "pages", return_value=[pr]):
            self.assertFalse(plan.dependency_source(BASE, SHA, ["deps"]))

    def test_check_cannot_tag(self):
        with self.assertRaisesRegex(ValueError, "Invalid publication request"):
            plan.verify("check", "", SHA, PREVIOUS, VERSION)

    @patch.object(plan, "target", return_value=(PREVIOUS, VERSION))
    def test_weekly_skips_if_main_advanced(self, target):
        with patch.object(plan, "commit", return_value=BASE):
            self.assertEqual(plan.verify("weekly", "", SHA, PREVIOUS, VERSION)["version"], "")

    def test_latest_only_for_highest_stable_version(self):
        for version, latest in [(VERSION, "true"), ("v1.2.2", "false"), ("v2.0.0-rc.1", "false")]:
            with patch.object(plan, "target", return_value=(PREVIOUS, version)):
                self.assertEqual(plan.verify("tag", version, SHA, PREVIOUS, version)["latest"], latest)
                with self.assertRaisesRegex(ValueError, "history changed"):
                    plan.verify("tag", version, SHA, "v1.0.0", version)

    def test_compatible_versions(self):
        self.assertTrue(impact.compatible("1.1.0", "1.2.0", False))
        for version in ("0.9.9", "2.0.0", "1.1.1-rc.1"):
            self.assertFalse(impact.compatible("1.1.0", version, False))
        self.assertFalse(impact.compatible("0.1.0", "0.2.0", False))
        self.assertFalse(impact.compatible("1.1.0", "1.2.0", True))
