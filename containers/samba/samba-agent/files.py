import errno
import os
import stat
from contextlib import contextmanager
from functools import cache

from samba import NTSTATUSError, credentials, ntstatus
from samba.dcerpc import security, xattr
from samba.ndr import ndr_unpack
from samba.samba3 import libsmb_samba_internal, param

from policy import Problem, folder_access, name, path

ROOT = "/data/storage"
DIR = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
OPEN = os.O_NOFOLLOW | os.O_NONBLOCK | os.O_RDONLY


@contextmanager
def opened(location, flags=OPEN):
    fd = os.open(ROOT, DIR)
    try:
        for index, part in enumerate(location):
            next_fd = os.open(part, DIR if index < len(location) - 1 else flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        yield fd
    except (FileNotFoundError, NotADirectoryError) as error:
        raise Problem(404, "Path not found") from error
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise Problem(422, "Symbolic links are unavailable") from error
        raise
    finally:
        os.close(fd)


def smb_path(location):
    return "\\".join(location)


def is_directory(location):
    with opened(location) as fd:
        return stat.S_ISDIR(os.fstat(fd).st_mode)


def descriptor_aces(descriptor):
    return [(str(ace.trustee), ace.type, ace.flags, ace.access_mask)
            for ace in descriptor.dacl.aces] if descriptor.dacl else []


def smb_connect():
    context = param.get_context()
    context.load("/etc/samba/smb.conf")
    creds = credentials.Credentials()
    creds.guess(context)
    creds.set_username("netstorage-svc")
    creds.set_domain("NETSTORAGE")
    creds.set_password(os.environ["SVC_SMB_PASSWORD"])
    creds.set_kerberos_state(credentials.DONT_USE_KERBEROS)
    conn = libsmb_samba_internal.Conn("127.0.0.1", "svc-admin", context, creds)
    return conn


def read_acl(conn, location):
    return conn.get_acl(smb_path(location), security.SECINFO_OWNER | security.SECINFO_GROUP | security.SECINFO_DACL)


def set_acl(conn, location, descriptors, *, owner=None):
    target = smb_path(location)
    current = read_acl(conn, location)
    if current.dacl is None:
        current.dacl = security.acl()
        current.dacl.revision = 2
    aces = []
    for sid, kind, flags, mask in descriptors:
        entry = security.ace()
        entry.trustee = security.dom_sid(sid)
        entry.type, entry.flags, entry.access_mask = kind, flags, mask
        aces.append(entry)
    current.dacl.num_aces = len(aces)
    current.dacl.aces = aces
    current.type |= security.SEC_DESC_DACL_PRESENT | security.SEC_DESC_DACL_AUTO_INHERITED
    current.type &= ~security.SEC_DESC_DACL_PROTECTED
    flags = security.SECINFO_DACL
    if owner:
        current.owner_sid = security.dom_sid(owner)
        flags |= security.SECINFO_OWNER
    conn.set_acl(target, current, flags)


def stored_descriptor(fd, location, connect):
    try:
        blob = os.getxattr(fd, "security.NTACL")
    except OSError as error:
        if error.errno not in (errno.ENODATA, errno.ENOTSUP):
            raise
        return read_acl(connect(), location)
    record = ndr_unpack(xattr.NTACL, blob)
    return record.info if record.version == 1 else record.info.sd


def children(fd):
    with os.scandir(fd) as content:
        for entry in content:
            try:
                name(entry.name)
                st = entry.stat(follow_symlinks=False)
            except (FileNotFoundError, Problem):
                continue
            if stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode):
                yield entry.name, st


def snapshot(conn):
    entries = {}
    pending = [()]

    def connect():
        return conn

    while pending:
        location = pending.pop()
        try:
            with opened(location) as fd:
                directory = stat.S_ISDIR(os.fstat(fd).st_mode)
                entries[location] = directory, descriptor_aces(stored_descriptor(fd, location, connect))
                if directory:
                    pending.extend(location + (child,) for child, _ in children(fd))
        except Problem as error:
            if error.status != 404:
                raise
        except NTSTATUSError as error:
            if error.args[0] not in (
                ntstatus.NT_STATUS_OBJECT_NAME_NOT_FOUND, ntstatus.NT_STATUS_OBJECT_PATH_NOT_FOUND,
            ):
                raise
    return entries


def tree(location, *, include_access=False):
    result = []
    connect = cache(smb_connect)
    with opened(location, DIR) as fd:
        for child, st in children(fd):
            directory = stat.S_ISDIR(st.st_mode)
            entry = {"name": child, "type": "folder" if directory else "file",
                     "size": st.st_size, "mtime": st.st_mtime, "has_children": False}
            if directory:
                try:
                    sub = os.open(child, DIR, dir_fd=fd)
                except (FileNotFoundError, NotADirectoryError):
                    continue
                try:
                    entry["has_children"] = next(children(sub), None) is not None
                    if include_access:
                        try:
                            descriptor = stored_descriptor(sub, location + (child,), connect)
                        except NTSTATUSError as error:
                            if error.args[0] in (ntstatus.NT_STATUS_OBJECT_NAME_NOT_FOUND,
                                                 ntstatus.NT_STATUS_OBJECT_PATH_NOT_FOUND):
                                continue
                            raise
                        entry["access"] = folder_access(descriptor_aces(descriptor))
                finally:
                    os.close(sub)
            result.append(entry)
    return sorted(result, key=lambda entry: (entry["type"] != "folder", entry["name"].casefold()))


def mutation(operation, body, conn):
    if operation == "mkdir":
        parent = path(body["parent"])
        target = parent + (name(body["name"]),)
        with opened(parent, DIR):
            conn.mkdir(smb_path(target))
        return {"path": "/".join(target)}
    source = path(body["path"])
    if not source:
        raise Problem(403, "The share root is managed by NetStorage")
    with opened(source) as fd:
        directory = stat.S_ISDIR(os.fstat(fd).st_mode)
        if operation == "rename":
            target = source[:-1] + (name(body["name"]),)
            conn.rename(smb_path(source), smb_path(target))
            return {"path": "/".join(target)}
        if directory:
            conn.rmdir(smb_path(source))
        else:
            conn.unlink(smb_path(source))
    return {"deleted": True}
