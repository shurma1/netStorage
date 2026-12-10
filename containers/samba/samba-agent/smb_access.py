import ipaddress
import json
import logging
import os
import subprocess
import tempfile
import threading
from pathlib import Path

from policy import Problem

STATE = Path("/var/lib/netstorage-users/smb-allowlist.json")
LOCK = threading.Lock()
LOG = logging.getLogger(__name__)


def normalize(addresses):
    if not isinstance(addresses, list) or len(addresses) > 256:
        raise Problem(422, "Provide up to 256 individual IP addresses")
    result = []
    for value in addresses:
        if not isinstance(value, str) or "%" in value:
            raise Problem(422, "Invalid IP address")
        try:
            address = ipaddress.ip_address(value.strip())
        except ValueError as error:
            raise Problem(422, "Invalid IP address") from error
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        result.append(str(address))
    return list(dict.fromkeys(result))


def saved():
    try:
        return normalize(json.loads(STATE.read_text()))
    except FileNotFoundError:
        return []


def nft(commands):
    subprocess.run(["nft", "-f", "-"], input=commands, text=True, check=True, timeout=5)


def replace_sets(addresses):
    commands = []
    for version, name in ((4, "allowed_v4"), (6, "allowed_v6")):
        members = [value for value in addresses if ipaddress.ip_address(value).version == version]
        commands.append(f"flush set inet netstorage {name}")
        if members:
            commands.append(f"add element inet netstorage {name} {{ {', '.join(members)} }}")
    nft("\n".join(commands) + "\n")


def initialize():
    nft("""add table inet netstorage
delete table inet netstorage
table inet netstorage {
    set allowed_v4 { type ipv4_addr; }
    set allowed_v6 { type ipv6_addr; }
    chain smb_input {
        type filter hook input priority filter; policy accept;
        iifname "lo" accept
        tcp dport 445 ip saddr @allowed_v4 accept
        tcp dport 445 ip6 saddr @allowed_v6 accept
        tcp dport 445 reject with tcp reset
    }
}
""")
    replace_sets(saved())


def get():
    with LOCK:
        return saved()


def apply(addresses):
    addresses = normalize(addresses)
    with LOCK:
        previous = saved()
        # Prepare persistent state before changing the kernel and publish it only on success.
        with tempfile.NamedTemporaryFile(mode="w", dir=STATE.parent, delete=False) as pending:
            path = Path(pending.name)
            try:
                json.dump(addresses, pending)
                pending.flush()
                os.fsync(pending.fileno())
                # Both address families change in one nftables transaction.
                replace_sets(addresses)
                try:
                    path.replace(STATE)
                except OSError:
                    try:
                        replace_sets(previous)
                    except (OSError, subprocess.SubprocessError):
                        LOG.exception("Could not restore the SMB filter")
                        # Restart the agent and smbd together to reload the last saved rules.
                        os._exit(1)
                    raise
            finally:
                path.unlink(missing_ok=True)
    return addresses


if __name__ == "__main__":
    initialize()
