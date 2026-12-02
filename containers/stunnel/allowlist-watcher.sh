#!/bin/bash
set -euo pipefail
shopt -s nullglob
root=/run/netstorage-allowlist
mkdir -p "$root"

fingerprint() {
    local files=(/pki/allowed/*.pem)
    if (("${#files[@]}")); then sha256sum -- "${files[@]}" | sha256sum; fi
}

publish() {
    local files=(/pki/allowed/*.pem)
    local generation
    generation=$(mktemp -d "$root/generation.XXXXXX")
    if (("${#files[@]}")); then
        if ! cp -- "${files[@]}" "$generation/"; then
            rm -rf -- "$generation"
            return 1
        fi
    fi
    openssl rehash "$generation"
    ln -s "$generation" "$root/next"
    mv -Tf "$root/next" "$root/current"
    for old in "$root"/generation.*; do
        [[ $old == "$generation" ]] || rm -rf -- "$old"
    done
}

revision=$(fingerprint)
publish
stunnel4 /etc/stunnel/netstorage.conf &
daemon=$!
trap 'kill -TERM "$daemon" 2>/dev/null || true; wait "$daemon" || true' EXIT
trap 'exit 0' TERM INT
while kill -0 "$daemon" 2>/dev/null; do
    inotifywait -qq -t 2 -e close_write,moved_to,moved_from,delete /pki/allowed || true
    if next_revision=$(fingerprint) && [[ $next_revision != "$revision" ]] && publish; then
        kill -HUP "$daemon"
        revision=$next_revision
    fi
done
wait "$daemon"
