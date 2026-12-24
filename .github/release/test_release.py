"""Exercise release decisions without GitHub credentials or writes."""

import json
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
    @patch.object(plan, "target", return_value=(PREVIOUS, VERSION))
    @patch.object(plan, "run")
    def test_check_and_weekly_agree(self, run, target):
        for mode in ("check", "weekly"):
            for path, decision in [("docs/test.md", "skipped"), ("src/unknown", "manual")]:
                run.return_value = path + "\0"
                self.assertEqual(plan.plan(mode, "", SHA)["decision"], decision)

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

    def test_check_cannot_publish(self):
        with self.assertRaisesRegex(ValueError, "Invalid release request"):
            publish.publish("check", "", SHA, VERSION, PREVIOUS)

    @patch.object(publish, "target", return_value=(PREVIOUS, VERSION))
    @patch.object(publish, "run", return_value=BASE)
    @patch.object(publish, "output")
    def test_weekly_skips_if_main_advanced(self, output, run, target):
        publish.publish("weekly", "", SHA, VERSION, PREVIOUS)
        self.assertEqual(output.call_args.kwargs["decision"], "skipped")
        run.assert_called_once()

    def test_reject_changed_tag_or_asset(self):
        with patch.object(publish, "run", return_value=BASE):
            with self.assertRaisesRegex(ValueError, "Tag target changed"):
                publish.verify_tag(VERSION, SHA)
        draft = {"isDraft": True, "targetCommitish": SHA, "body": "notes",
                 "assets": [{"name": "file", "digest": "old"}]}
        with patch.object(publish, "run", return_value=json.dumps(draft)):
            with self.assertRaisesRegex(ValueError, "uploaded assets"):
                publish.verify_draft(VERSION, SHA, "notes", {"file": "new"})

    def test_compatible_versions(self):
        self.assertTrue(impact.compatible("1.1.0", "1.2.0", False))
        for version in ("0.9.9", "2.0.0", "1.1.1-rc.1"):
            self.assertFalse(impact.compatible("1.1.0", version, False))
        self.assertFalse(impact.compatible("0.1.0", "0.2.0", False))
        self.assertFalse(impact.compatible("1.1.0", "1.2.0", True))
