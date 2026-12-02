import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "containers/samba/samba-agent"))
from policy import INHERIT, INHERITED, MODIFY, READ, Problem, ace, path, plan

ALICE = "S-1-5-21-9-8-7-1001"
BOB = "S-1-5-21-9-8-7-1002"


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.target = ("shared", "target")
        self.file = (*self.target, "report.docx")
        self.entries = {
            (): (True, []),
            ("shared",): (True, []),
            self.target: (True, [ace(ALICE, MODIFY, INHERIT)]),
            self.file: (False, [ace(ALICE, MODIFY, INHERITED), ace(BOB, READ)]),
        }

    def test_file_grant_creates_non_inheriting_traverse(self):
        changes, grants, _ = plan(self.entries, {ALICE, BOB}, {})
        self.assertIn(ace(BOB, READ), changes[self.target])
        self.assertIn(ace(BOB, READ), changes[("shared",)])
        self.assertIn(ace(ALICE, MODIFY, INHERITED), self.entries[self.file][1])
        self.assertEqual(len(grants), 2)

    def test_revoke_keeps_unrelated_grants(self):
        changes, grants, _ = plan(self.entries, {ALICE, BOB}, {}, {(self.target, ALICE): None})
        self.assertNotIn(ace(ALICE, MODIFY, INHERIT), changes[self.target])
        self.assertEqual(changes[self.file], [ace(BOB, READ)])
        self.assertEqual([row["sid"] for row in grants], [BOB])

    def test_home_is_not_a_grant_and_survives_reconcile(self):
        home = ("alice",)
        home_file = (*home, "photo.jpg")
        entries = {
            (): (True, [ace(ALICE, READ)]),
            home: (True, [ace(ALICE, MODIFY, INHERIT)]),
            home_file: (False, [ace(ALICE, MODIFY, INHERITED)]),
        }
        self.assertEqual(plan(entries, {ALICE}, {home: ALICE}), ({}, [], []))

    def test_rename_rebuilds_traverse_at_destination(self):
        old = ("old",)
        new = ("new",)
        target = (*new, "target")
        entries = {
            (): (True, [ace(ALICE, READ)]),
            old: (True, [ace(ALICE, READ)]),
            new: (True, []),
            target: (True, [ace(ALICE, READ, INHERIT)]),
        }
        changes, grants, _ = plan(entries, {ALICE}, {})
        self.assertEqual(changes[old], [])
        self.assertEqual(changes[new], [ace(ALICE, READ)])
        self.assertEqual(grants[0]["path"], "new/target")

    def test_scrub_removes_explicit_and_inherited_entries(self):
        changes, grants, _ = plan(self.entries, {BOB}, {}, scrub={ALICE})
        self.assertFalse(any(entry[0] == ALICE for entries in changes.values() for entry in entries))
        self.assertEqual([row["sid"] for row in grants], [BOB])

    def test_path_rejects_escape_and_smb_aliases(self):
        for value in ("../escape", "/absolute", "foo\\bar", "foo:stream", "foo /a", "CON.txt", "a//b"):
            with self.subTest(value=value), self.assertRaises(Problem):
                path(value)
        self.assertEqual(path("Проекты/Q4 2026"), ("Проекты", "Q4 2026"))


if __name__ == "__main__":
    unittest.main()
