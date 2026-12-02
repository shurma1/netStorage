import re
from collections import Counter, defaultdict

READ = 0x1200A9
MODIFY = 0x1301BF
FULL = 0x1F01FF
READ_CONTROL = 0x20000
OWNER_RIGHTS = "S-1-3-4"
SYSTEM = "S-1-5-18"
ALLOWED = 0
OI = 1
CI = 2
INHERIT_ONLY = 8
INHERITED = 16
INHERIT = OI | CI
USERNAME = re.compile(r"[a-z][a-z0-9_-]{0,30}\Z")
INVALID_NAME = re.compile(r'[/\\:"<>|?*\x00-\x1f]')
DOS_NAMES = {"CON", "PRN", "AUX", "NUL"} | {
    f"{device}{digit}" for device in ("COM", "LPT") for digit in "123456789¹²³"
}


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def name(value):
    if (not isinstance(value, str) or not value or value.endswith((".", " "))
            or INVALID_NAME.search(value) or len(value.encode()) > 255
            or value.split(".")[0].upper() in DOS_NAMES):
        raise Problem(422, "Invalid SMB name")
    return value


def path(value):
    if not isinstance(value, str) or len(value) > 4000:
        raise Problem(422, "Invalid SMB path")
    return tuple(name(part) for part in value.split("/")) if value else ()


def username(value):
    if not isinstance(value, str) or not USERNAME.fullmatch(value) or value in {
        "root", "nobody", "netstorage", "netstorage-svc",
    }:
        raise Problem(422, "Invalid or reserved username")
    name(value)
    return value


def ace(sid, mask, flags=0):
    return sid, ALLOWED, flags, mask


def source_grant(entry, directory):
    _, kind, flags, mask = entry
    if kind != ALLOWED:
        return False
    return (directory and flags == INHERIT and mask in (READ, MODIFY)) or (
        not directory and flags == 0 and mask == READ
    )


def plan(entries, users, home_paths, overrides=None, scrub=()):
    """Derive traversal and inherited user ACEs from explicit ACEs on disk."""
    users = set(users)
    scrub = set(scrub)
    overrides = overrides or {}
    explicit = defaultdict(dict)
    traverse = defaultdict(set)
    drift = []
    for location, (directory, aces) in entries.items():
        for entry in aces:
            sid = entry[0]
            reserved = sid == home_paths.get(location)
            if location and sid in users and not reserved and source_grant(entry, directory):
                previous = explicit[location].get(sid)
                explicit[location][sid] = max(entry[3], previous or 0)
            elif sid in users and not reserved and entry[2] == 0 and entry[3] != READ:
                drift.append("/".join(location))
    for (location, sid), mask in overrides.items():
        if mask is None:
            explicit[location].pop(sid, None)
        else:
            explicit[location][sid] = mask

    for location, grants in explicit.items():
        for sid in grants:
            for depth in range(len(location)):
                traverse[location[:depth]].add(sid)

    inherited = {}
    counts = Counter()
    changes = {}
    managed = users | scrub
    for location, (directory, current) in entries.items():
        applicable = inherited.get(location[:-1], ()) if location else ()
        if not directory:
            applicable = [(sid, mask, origin) for sid, mask, origin in applicable]
        own = explicit.get(location, {})
        home = home_paths.get(location)
        base = [
            entry for entry in current
            if entry[0] not in managed
        ]
        for sid, mask, origin in applicable:
            counts[origin, sid] += 1
        inherited_aces = [ace(sid, mask, INHERITED | (INHERIT if directory else 0))
                          for sid, mask in sorted({(sid, mask) for sid, mask, _ in applicable})]
        traversers = (traverse.get(location, set()) | (users if not location else set())) - own.keys()
        traversers -= {sid for sid, _, _ in applicable}
        if home:
            traversers.discard(home)
        updated = (
            [entry for entry in base if not entry[2] & INHERITED]
            + [ace(sid, READ) for sid in sorted(traversers)]
            + ([ace(home, MODIFY, INHERIT)] if home else [])
            + [ace(sid, mask, INHERIT if directory else 0) for sid, mask in sorted(own.items())]
            + [entry for entry in base if entry[2] & INHERITED]
            + inherited_aces
        )
        if directory:
            additional = [(sid, mask, location) for sid, mask in own.items()]
            if home:
                additional.append((home, MODIFY, location))
            inherited[location] = [*applicable, *additional]
        if Counter(updated) != Counter(current):
            changes[location] = updated

    grants = [
        {"sid": sid, "path": "/".join(location),
         "scope": "folder" if entries[location][0] else "file",
         "access": "rw" if mask == MODIFY else "ro",
         "propagated_count": counts[location, sid]}
        for location, grants in explicit.items()
        for sid, mask in grants.items()
    ]
    return changes, grants, sorted(set(drift))
