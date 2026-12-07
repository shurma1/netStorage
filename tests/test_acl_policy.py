import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "containers/samba/samba-agent"))
from policy import CI, DENIED, FULL, INHERIT, INHERITED, INHERIT_ONLY, MODIFY, READ, WRITE_ACCESS, AccessRule, Problem, ace, folder_access, path, plan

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
        changes, grants, _ = plan(self.entries, {ALICE, BOB})
        self.assertIn(ace(BOB, READ), changes[self.target])
        self.assertIn(ace(BOB, READ), changes[("shared",)])
        self.assertIn(ace(ALICE, MODIFY, INHERITED), self.entries[self.file][1])
        self.assertEqual(len(grants), 2)

    def test_revoke_keeps_unrelated_grants(self):
        changes, grants, _ = plan(self.entries, {ALICE, BOB}, {(self.target, ALICE): None})
        self.assertNotIn(ace(ALICE, MODIFY, INHERIT), changes[self.target])
        self.assertEqual(changes[self.file], [ace(BOB, READ)])
        self.assertEqual([row["sid"] for row in grants], [BOB])

    def test_existing_home_grant_is_preserved_and_can_be_revoked(self):
        folder = ("alice",)
        photo = (*folder, "photo.jpg")
        entries = {
            (): (True, [ace(ALICE, READ)]),
            folder: (True, [ace(ALICE, MODIFY, INHERIT)]),
            photo: (False, [ace(ALICE, MODIFY, INHERITED)]),
        }
        changes, grants, drift = plan(entries, {ALICE})
        self.assertEqual((changes, drift), ({}, []))
        self.assertEqual(grants, [{"sid": ALICE, "path": "alice", "scope": "folder", "access": "rw",
                                   "propagated_count": 1}])
        changes, grants, _ = plan(entries, {ALICE}, {(folder, ALICE): None})
        self.assertEqual(changes, {folder: [], photo: []})
        self.assertEqual(grants, [])

    def test_directory_name_does_not_create_grants(self):
        entries = {(): (True, [ace(ALICE, READ)]), ("alice",): (True, [])}
        self.assertEqual(plan(entries, {ALICE}), ({}, [], []))

    def test_folder_access_combines_permissions_and_omits_traversal(self):
        access = folder_access([
            ace(ALICE, READ, INHERIT),
            ace(ALICE, MODIFY, INHERITED | INHERIT),
            ace(ALICE, READ, INHERITED | INHERIT),
            ace(BOB, READ),
            ace(BOB, MODIFY, INHERIT | INHERIT_ONLY),
        ])
        self.assertEqual(access, [{"sid": ALICE, "access": "rw", "direct_access": "ro", "overrides_parent": False}])

    def test_folder_access_distinguishes_direct_and_inherited_entries(self):
        access = folder_access([ace(ALICE, MODIFY, INHERIT), ace(BOB, READ, INHERITED | INHERIT)])
        self.assertEqual(access, [{"sid": ALICE, "access": "rw", "direct_access": "rw", "overrides_parent": False},
                                  {"sid": BOB, "access": "ro", "direct_access": None, "overrides_parent": False}])

    def test_child_restriction_overrides_only_the_selected_user(self):
        child = (*self.target, "child")
        grandchild = (*child, "deep")
        sibling = (*self.target, "sibling")
        document = (*child, "readme.txt")
        self.entries[self.target][1].append(ace(BOB, READ, INHERIT))
        for folder in (child, grandchild, sibling):
            self.entries[folder] = (True, [ace(ALICE, MODIFY, INHERITED | INHERIT), ace(BOB, READ, INHERITED | INHERIT)])
        self.entries[document] = (False, [ace(ALICE, MODIFY, INHERITED), ace(BOB, READ, INHERITED)])
        for rule, expected in ((AccessRule(READ, WRITE_ACCESS), "ro"), (AccessRule(deny=FULL), "none")):
            with self.subTest(expected=expected):
                users = {ALICE, BOB}
                changes, _, _ = plan(self.entries, users, {(child, ALICE): rule})
                self.assertNotIn(sibling, changes)
                self.assertIn(ace(ALICE, MODIFY, INHERIT), self.entries[self.target][1])
                deny_flags = CI if rule.deny == WRITE_ACCESS else INHERIT
                self.assertIn((ALICE, DENIED, deny_flags, rule.deny), changes[child])
                self.assertIn((ALICE, DENIED, INHERITED | deny_flags, rule.deny), changes[grandchild])
                file_ace = ace(ALICE, READ, INHERITED) if expected == "ro" else (ALICE, DENIED, INHERITED, FULL)
                self.assertIn(file_ace, changes[document])
                self.assertNotIn((ALICE, DENIED, INHERITED, WRITE_ACCESS), changes[document])
                self.assertIn(ace(BOB, READ, INHERITED | INHERIT), changes[child])
                self.assertEqual(next(item for item in folder_access(changes[child]) if item["sid"] == ALICE),
                                 {"sid": ALICE, "access": expected, "direct_access": expected, "overrides_parent": True})
                actual = {location: (directory, changes.get(location, aces)) for location, (directory, aces) in self.entries.items()}
                self.assertEqual(plan(actual, users)[0], {})
                restored, _, _ = plan(actual, users, {(child, ALICE): None})
                self.assertCountEqual(restored[child], self.entries[child][1])
                self.assertCountEqual(restored[grandchild], self.entries[grandchild][1])

    def test_recursive_change_replaces_only_the_users_explicit_descendant_rights(self):
        child = (*self.target, "child")
        document = (*child, "readme.txt")
        self.entries[child] = (True, [ace(ALICE, MODIFY, INHERIT), ace(BOB, MODIFY, INHERIT)])
        self.entries[document] = (False, [ace(ALICE, READ)])
        rule = {(self.target, ALICE): AccessRule(READ, WRITE_ACCESS)}

        changes, _, _ = plan(self.entries, {ALICE, BOB}, rule)
        self.assertIn(ace(ALICE, MODIFY, INHERIT), changes.get(child, self.entries[child][1]))

        changes, grants, _ = plan(self.entries, {ALICE, BOB}, rule, recursive=rule)
        self.assertIn(ace(ALICE, READ, INHERITED | INHERIT), changes[child])
        self.assertIn(ace(BOB, MODIFY, INHERIT), changes[child])
        self.assertIn(ace(ALICE, READ, INHERITED), changes[document])
        self.assertNotIn(ace(ALICE, MODIFY, INHERIT), changes[child])
        self.assertEqual([grant["path"] for grant in grants if grant["sid"] == ALICE], ["shared/target"])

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
        changes, grants, _ = plan(entries, {ALICE})
        self.assertEqual(changes[old], [])
        self.assertEqual(changes[new], [ace(ALICE, READ)])
        self.assertEqual(grants[0]["path"], "new/target")

    def test_scrub_removes_explicit_and_inherited_entries(self):
        changes, grants, _ = plan(self.entries, {BOB}, scrub={ALICE})
        self.assertFalse(any(entry[0] == ALICE for entries in changes.values() for entry in entries))
        self.assertEqual([row["sid"] for row in grants], [BOB])

    def test_path_rejects_escape_and_smb_aliases(self):
        for value in ("../escape", "/absolute", "foo\\bar", "foo:stream", "foo /a", "CON.txt", "a//b"):
            with self.subTest(value=value), self.assertRaises(Problem):
                path(value)
        self.assertEqual(path("Проекты/Q4 2026"), ("Проекты", "Q4 2026"))


if __name__ == "__main__":
    unittest.main()
