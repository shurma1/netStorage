import re
from collections import Counter, defaultdict
from dataclasses import dataclass

READ = 0x1200A9
MODIFY = 0x1301BF
FULL = 0x1F01FF
READ_CONTROL = 0x20000
OWNER_RIGHTS = "S-1-3-4"
SYSTEM = "S-1-5-18"
ALLOWED = 0
DENIED = 1
WRITE_ACCESS = MODIFY & ~READ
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


@dataclass(frozen=True)
class AccessRule:
    allow: int = 0
    deny: int = 0


def source_grant(entry, directory):
    _, kind, flags, mask = entry
    if kind != ALLOWED:
        return False
    return (directory and flags == INHERIT and mask in (READ, MODIFY)) or (
        not directory and flags == 0 and mask == READ
    )


def source_restriction(entry, directory):
    _, kind, flags, mask = entry
    return directory and kind == DENIED and (
        (mask == WRITE_ACCESS and flags in (CI, INHERIT)) or (mask == FULL and flags == INHERIT)
    )


def folder_access(aces):
    allowed = defaultdict(int)
    denied = defaultdict(int)
    direct = defaultdict(AccessRule)
    for ace_entry in aces:
        sid, kind, flags, mask = ace_entry
        if flags & INHERIT_ONLY:
            continue
        if kind == DENIED:
            denied[sid] |= mask & ~allowed.get(sid, 0)
            if source_restriction(ace_entry, True):
                direct[sid] = AccessRule(direct[sid].allow, mask)
            continue
        # A non-inheriting READ entry on a folder permits traversal to a grant below it.
        if kind != ALLOWED or (flags == 0 and mask == READ):
            continue
        if mask not in (READ, MODIFY, FULL):
            continue
        allowed[sid] |= mask & ~denied.get(sid, 0)
        if source_grant(ace_entry, True):
            direct[sid] = AccessRule(max(direct[sid].allow, mask), direct[sid].deny)

    def level(mask):
        if mask & MODIFY == MODIFY:
            return "rw"
        if mask & READ == READ:
            return "ro"
        return "none"

    result = []
    for sid in dict.fromkeys((*allowed, *direct)):
        access = level(allowed[sid] & ~denied[sid])
        rule = direct[sid]
        if access == "none" and not rule.deny:
            continue
        result.append({"sid": sid, "access": access,
                       "direct_access": level(rule.allow) if rule.allow or rule.deny else None,
                       "overrides_parent": bool(rule.deny)})
    return result


def plan(entries, users, overrides=None, scrub=(), *, recursive=()):
    """Derive traversal and inherited user ACEs from explicit ACEs on disk."""
    users = set(users)
    scrub = set(scrub)
    overrides = overrides or {}
    explicit = defaultdict(lambda: defaultdict(AccessRule))
    traverse = defaultdict(set)
    reset_descendants = defaultdict(set)
    for location, sid in recursive:
        reset_descendants[location].add(sid)
    drift = []
    for location, (directory, aces) in entries.items():
        reset_sids = set().union(*(reset_descendants.get(location[:depth], ())
                                   for depth in range(len(location)))) if reset_descendants else ()
        for entry in aces:
            sid = entry[0]
            if sid in reset_sids:
                continue
            if location and sid in users and source_grant(entry, directory):
                previous = explicit[location][sid]
                explicit[location][sid] = AccessRule(max(entry[3], previous.allow), previous.deny)
            elif location and sid in users and source_restriction(entry, directory):
                previous = explicit[location][sid]
                explicit[location][sid] = AccessRule(previous.allow, max(entry[3], previous.deny))
            elif sid in users and entry[2] == 0 and entry[3] != READ:
                drift.append("/".join(location))
    for (location, sid), rule in overrides.items():
        if rule is None:
            explicit[location].pop(sid, None)
        else:
            explicit[location][sid] = rule

    for location, grants in explicit.items():
        for sid, rule in grants.items():
            if rule.allow:
                for depth in range(len(location)):
                    traverse[location[:depth]].add(sid)

    inherited = {}
    counts = Counter()
    changes = {}
    managed = users | scrub
    for location, (directory, current) in entries.items():
        own = explicit.get(location, {})
        applicable = [
            (sid, kind, mask, origin) for sid, kind, mask, origin in inherited.get(location[:-1], ())
            if sid not in own or (kind == ALLOWED and not own[sid].deny)
        ]
        base = [
            entry for entry in current
            if entry[0] not in managed
        ]
        for sid, kind, _, origin in applicable:
            if kind == ALLOWED:
                counts[origin, sid] += 1
        flags = INHERIT if directory else 0
        inherited_permissions = {(kind, sid, mask) for sid, kind, mask, _ in applicable}
        # A deny-write ACE projected onto a file can suppress its POSIX read ACL.
        # The folder's read-only rule already replaces the inherited write grant.
        inherited_aces = [
            (sid, kind, INHERITED | (CI if kind == DENIED and mask == WRITE_ACCESS else flags), mask)
            for kind, sid, mask in sorted(inherited_permissions, reverse=True)
            if directory or kind != DENIED or mask != WRITE_ACCESS
        ]
        traversers = (traverse.get(location, set()) | (users if not location else set())) - own.keys()
        traversers -= {sid for sid, _, _, _ in applicable}
        updated = (
            [(sid, DENIED, CI if rule.deny == WRITE_ACCESS else flags, rule.deny)
             for sid, rule in sorted(own.items()) if rule.deny]
            + [entry for entry in base if not entry[2] & INHERITED]
            + [ace(sid, READ) for sid in sorted(traversers)]
            + [ace(sid, rule.allow, flags) for sid, rule in sorted(own.items()) if rule.allow]
            + [entry for entry in base if entry[2] & INHERITED]
            + inherited_aces
        )
        if directory:
            additional = [(sid, DENIED, rule.deny, location) for sid, rule in own.items() if rule.deny]
            additional += [(sid, ALLOWED, rule.allow, location) for sid, rule in own.items() if rule.allow]
            inherited[location] = [*applicable, *additional]
        if Counter(updated) != Counter(current):
            changes[location] = updated

    grants = [
        {"sid": sid, "path": "/".join(location),
         "scope": "folder" if entries[location][0] else "file",
         "access": "rw" if rule.allow == MODIFY else "ro",
         "propagated_count": counts[location, sid]}
        for location, grants in explicit.items()
        for sid, rule in grants.items() if rule.allow
    ]
    return changes, grants, sorted(set(drift))
