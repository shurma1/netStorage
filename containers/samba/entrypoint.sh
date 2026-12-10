#!/bin/bash
set -euo pipefail

[[ -n ${VOLUME_ID:-} && -f /data/.volume-id && ! -L /data/.volume-id && \
   $(cat /data/.volume-id) == "$VOLUME_ID" && -d /data/storage && ! -L /data/storage ]] || {
    echo 'NetStorage data volume is missing or has the wrong identity' >&2
    exit 1
}
install -m 0644 /usr/local/share/netstorage/smb.conf /etc/samba/smb.conf
install -d -m 0700 /var/lib/samba/private /var/lib/netstorage-users
getent group netstorage_users >/dev/null || groupadd --gid 9999 netstorage_users
id netstorage-svc >/dev/null 2>&1 || useradd -M -s /usr/sbin/nologin -U netstorage-svc
/usr/bin/python3 /agent/accounts.py
printf '%s\n%s\n' "$SVC_SMB_PASSWORD" "$SVC_SMB_PASSWORD" | smbpasswd -s -a netstorage-svc >/dev/null
testparm -s >/dev/null
/usr/bin/python3 /agent/smb_access.py
smbd --foreground --no-process-group &
smb=$!
/usr/bin/python3 /agent/agent.py &
agent=$!
trap 'kill -TERM "$smb" "$agent" 2>/dev/null || true' TERM INT
set +e
wait -n "$smb" "$agent"
status=$?
kill -TERM "$smb" "$agent" 2>/dev/null
wait "$smb" "$agent" 2>/dev/null
exit "$status"
