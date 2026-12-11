import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

INSTALLER = Path(__file__).resolve().parents[1] / "autoinstall.sh"

UPGRADE = r"""
source "$1"
STATE=$2
ENV_FILE=$STATE/.env
LOCAL=true
[[ ! -f $STATE/published-release ]] || LOCAL=false

release_images() {
    IMAGE_SAMBA=netstorage-local/samba:new
    IMAGE_API=netstorage-local/api:new
    IMAGE_WEB=netstorage-local/web:new
}

source_file() {
    cp "$STATE/candidate.json" "$2"
}

compose_at() {
    local environment=$1 config=$2 action=$3 version=old
    shift 3
    if grep -Fqx 'IMAGE_API=netstorage-local/api:new' "$environment"; then version=new; fi
    if [[ $action == config ]]; then
        cat "$config"
        return
    fi
    printf '%s %s %s\n' "$version" "$action" "$*" >> "$STATE/events"
    if [[ $action == pull && -f $STATE/fail-pull ]]; then
        return 1
    fi
    if [[ $action == up && $version == new && -f $STATE/fail-startup ]]; then
        python3 - "$STATE/db/netstorage.sqlite" <<'PY'
import sqlite3
import sys
with sqlite3.connect(sys.argv[1]) as db:
    db.execute("UPDATE fixture SET value='failed migration'")
PY
        return 1
    fi
}

upgrade
"""


@unittest.skipUnless(shutil.which("jq") and shutil.which("bash"), "requires Bash and jq")
class InstallerUpgradeTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name)
        self.database = self.state / "db/netstorage.sqlite"
        self.database.parent.mkdir()
        with sqlite3.connect(self.database) as db:
            db.execute("CREATE TABLE fixture(value TEXT)")
            db.execute("INSERT INTO fixture VALUES ('preserved')")
        (self.state / "data/storage").mkdir(parents=True)
        (self.state / "data/.volume-id").write_text("fixture-volume\n")
        (self.state / "data/storage/report.txt").write_text("stored file")
        self.env = self.state / ".env"
        self.original_env = (
            "VOLUME_ID=fixture-volume\nIMAGE_API=old-api\n"
            "IMAGE_STUNNEL=old-tunnel\nSTUNNEL_PORT=8445\n"
            "IMAGE_3XUI=old-xui\nXUI_BIND_IP=192.0.2.20\nXUI_PANEL_PORT=12053\n"
            "WG_EASY_PANEL_PORT=22053\n"
        )
        self.env.write_text(self.original_env)
        self.config = self.state / "docker-compose.yml"
        self.candidate = self.state / "candidate.json"
        self.original_config = self.compose_config(self.state / "samba-state/users", "old")
        self.config.write_text(self.original_config)
        self.candidate.write_text(self.compose_config(self.state / "samba-state/users", "new"))

    def compose_config(self, samba_users, version):
        def bind(source, target):
            return {"type": "bind", "source": str(source), "target": target}

        return json.dumps({
            "name": version,
            "services": {
                "api": {"volumes": [bind(self.database.parent, "/app/data")]},
                "samba": {"volumes": [
                    bind(self.state / "data", "/data"),
                    bind(self.state / "samba-state/etc", "/etc/samba"),
                    bind(self.state / "samba-state/lib", "/var/lib/samba"),
                    bind(samba_users, "/var/lib/netstorage-users"),
                ]},
                ("3xui" if version == "old" else "wg-easy"): {},
            },
        })

    def run_upgrade(self):
        return subprocess.run(
            ["bash", "-c", UPGRADE, "test-upgrade", INSTALLER, self.state],
            capture_output=True, text=True, timeout=15,
        )

    def assert_original_data(self):
        with sqlite3.connect(self.database) as db:
            self.assertEqual(db.execute("SELECT value FROM fixture").fetchall(), [("preserved",)])
        self.assertEqual((self.state / "data/storage/report.txt").read_text(), "stored file")

    def test_upgrades_in_place(self):
        result = self.run_upgrade()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("VOLUME_ID=fixture-volume", self.env.read_text())
        self.assertIn("IMAGE_API=netstorage-local/api:new", self.env.read_text())
        self.assertNotIn("STUNNEL", self.env.read_text())
        self.assertNotIn("XUI", self.env.read_text())
        self.assertIn("WG_EASY_BIND_IP=192.0.2.20\n", self.env.read_text())
        self.assertIn("WG_EASY_PANEL_PORT=22053\n", self.env.read_text())
        self.assertEqual(self.config.read_text(), self.candidate.read_text())
        self.assertEqual(len(list(self.state.glob("backups/update-*/netstorage.sqlite"))), 1)
        events = (self.state / "events").read_text()
        self.assertIn("new pull wg-easy\nold stop web api\nnew up ", events)
        self.assertIn("--no-build --pull never --wait --wait-timeout 180 --remove-orphans", events)
        self.assert_original_data()

    def test_published_upgrade_pulls_all_candidate_images(self):
        (self.state / "published-release").touch()
        self.env.write_text(self.original_env.replace("WG_EASY_PANEL_PORT=22053\n", ""))
        result = self.run_upgrade()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("WG_EASY_PANEL_PORT=12053\n", self.env.read_text())
        self.assertIn("new pull \nold stop web api\nnew up ", (self.state / "events").read_text())

    def test_keeps_old_installation_when_image_pull_fails(self):
        (self.state / "fail-pull").touch()
        result = self.run_upgrade()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.env.read_text(), self.original_env)
        self.assertEqual(self.config.read_text(), self.original_config)
        self.assertEqual((self.state / "events").read_text(), "new pull wg-easy\n")
        self.assert_original_data()

    def test_refuses_to_change_samba_identity_path_before_stopping(self):
        self.candidate.write_text(self.compose_config(self.state / "different-users", "new"))
        result = self.run_upgrade()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("different NetStorage storage path", result.stderr)
        self.assertEqual(self.env.read_text(), self.original_env)
        self.assertEqual(self.config.read_text(), self.original_config)
        self.assertFalse((self.state / "events").exists())
        self.assert_original_data()

    def test_restores_configuration_and_database_after_failed_startup(self):
        (self.state / "fail-startup").touch()
        result = self.run_upgrade()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("The previous installation is running", result.stderr)
        self.assertEqual(self.env.read_text(), self.original_env)
        self.assertEqual(self.config.read_text(), self.original_config)
        self.assertIn("old up ", (self.state / "events").read_text())
        self.assert_original_data()
