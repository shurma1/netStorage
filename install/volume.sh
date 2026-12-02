#!/bin/bash
set -euo pipefail

image=/var/lib/netstorage/data.img
target=/mnt/netstorage-data
exec 8>/run/lock/netstorage-volume.lock
flock 8

attached() {
    losetup -j "$image" --noheadings --output NAME
}

owned_mount() {
    local source
    source=$(findmnt -rn -o SOURCE --mountpoint "$target") || return 1
    attached | grep -Fxq "$source"
}

case "${1:-}" in
    start)
        if mountpoint -q "$target"; then
            owned_mount || { echo "Foreign filesystem mounted on $target" >&2; exit 1; }
            exit 0
        fi
        test -f "$image"
        test "$(blkid -p -s TYPE -o value "$image")" = ext4
        test "$(blkid -p -s LABEL -o value "$image")" = NETSTORAGE
        test -d "$target"
        test ! -L "$target"
        chattr +i "$target"
        loop=$(losetup --find --show --nooverlap --direct-io=on "$image")
        if [[ $(losetup --noheadings --output DIO "$loop" | xargs) != 1 ]]; then
            losetup -d "$loop"
            echo 'Direct I/O is unavailable for the NetStorage loop device' >&2
            exit 1
        fi
        if ! mount -t ext4 -o acl,user_xattr,nodev,nosuid,noexec "$loop" "$target"; then
            losetup -d "$loop"
            exit 1
        fi
        ;;
    stop)
        if mountpoint -q "$target"; then
            owned_mount || { echo "Foreign filesystem mounted on $target" >&2; exit 1; }
            umount "$target"
        fi
        while read -r loop; do
            [[ -z "$loop" ]] || losetup -d "$loop"
        done < <(attached)
        ;;
    *) echo 'Usage: volume.sh start|stop' >&2; exit 2 ;;
esac
