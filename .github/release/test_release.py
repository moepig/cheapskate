"""Exercise release decisions without GitHub credentials or writes."""

import unittest
from unittest.mock import patch

import impact
import plan
import publish

SHA = "a" * 40
BASE = "b" * 40
PREVIOUS = "v1.2.3"
VERSION = "v1.2.4"


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        for module in (plan, publish):
            self.enterContext(patch.object(module, "commit", side_effect=lambda ref: SHA if ref == "HEAD" else BASE))
            self.enterContext(patch.object(module, "ancestor", return_value=True))
            self.enterContext(patch.object(module, "history", return_value=({}, PREVIOUS, set(), {PREVIOUS})))
            self.enterContext(patch.object(module, "api", side_effect=AssertionError("Unexpected API call")))
            self.enterContext(patch.object(module, "run", side_effect=AssertionError("Unexpected command")))

    def test_check_and_weekly_agree(self):
        for mode in ("check", "weekly"):
            for path, decision in [(".github/workflows/test.yml", "skipped"), ("src/unknown", "manual")]:
                with self.subTest(mode=mode, path=path), patch.object(plan, "run", return_value=path + "\0"):
                    self.assertEqual(plan.plan(mode, "", SHA)["decision"], decision)
            with patch.object(plan, "run", return_value="deps"), patch.object(impact, "dependency_file", return_value=True), \
                    patch.object(plan, "dependency_source", return_value=True), \
                    patch.object(impact, "compare", return_value=("candidate", "safe")):
                result = plan.plan(mode, "", SHA)
                self.assertEqual((result["decision"], result["version"]), ("candidate", VERSION))

    def test_unfinished_release_blocks_new_version(self):
        plan.history.return_value = ({}, PREVIOUS, {"v2.0.0"}, {PREVIOUS})
        with self.assertRaisesRegex(ValueError, "unfinished releases"):
            plan.plan("weekly", "", SHA)

    def test_human_dependency_pr_requires_review(self):
        pr = {"merged_at": "today", "base": {"ref": "main"}, "user": {"login": "human"}}
        with patch.object(plan, "run", return_value=SHA), patch.object(plan, "pages", return_value=[pr]):
            self.assertFalse(plan.dependency_source(BASE, SHA, ["deps"]))

    def test_check_cannot_publish(self):
        with self.assertRaisesRegex(ValueError, "Invalid release request"):
            publish.publish("check", "", SHA, VERSION, PREVIOUS)

    def test_weekly_skips_if_main_advanced(self):
        with patch.object(publish, "api", return_value={"object": {"sha": "c" * 40}}) as api, \
                patch.object(publish, "output") as output:
            publish.publish("weekly", "", SHA, VERSION, PREVIOUS)
            self.assertEqual(output.call_args.kwargs["decision"], "skipped")
            api.assert_called_once_with("git/ref/heads/main")

    def test_reject_changed_tag_or_asset(self):
        with patch.object(publish, "api", return_value={"object": {"type": "commit", "sha": BASE}}):
            with self.assertRaisesRegex(ValueError, "Tag target changed"):
                publish.verify_tag(VERSION, SHA)
        with self.assertRaisesRegex(ValueError, "mismatched asset"):
            publish.verify_uploads({"assets": [{"name": "file", "digest": "old"}]}, {"file": "new"})

    def test_compatible_versions(self):
        self.assertTrue(impact.compatible("1.1.0", "1.2.0", False))
        for version in ("0.9.9", "2.0.0", "1.1.1-rc.1"):
            self.assertFalse(impact.compatible("1.1.0", version, False))
        self.assertFalse(impact.compatible("0.1.0", "0.2.0", False))
        self.assertFalse(impact.compatible("1.1.0", "1.2.0", True))
