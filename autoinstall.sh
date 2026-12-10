#!/bin/bash
set -euo pipefail
umask 077

# BEGIN RELEASE
RELEASE_REPO=shurma1/netStorage
RELEASE_REF=
IMAGE_SAMBA=
IMAGE_STUNNEL=
IMAGE_API=
IMAGE_WEB=
# END RELEASE

# Compose takes image references from the selected environment file.
export -n IMAGE_SAMBA IMAGE_STUNNEL IMAGE_API IMAGE_WEB

HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
STATE=/opt/netstorage
IMAGE_DIR=/var/lib/netstorage
VOLUME=$IMAGE_DIR/data.img
DATA_DIR=/mnt/netstorage-data
VOLUME_UNIT=/etc/systemd/system/netstorage-volume.service
DOCKER_DROPIN=/etc/systemd/system/docker.service.d/netstorage-volume.conf
ENV_FILE=$STATE/.env
LOCAL=false
MODE=install
PURGE=false
GIB=1073741824

fail() { printf '%s\n' "$*" >&2; exit 1; }

while (($#)); do
    case "$1" in
        --local) LOCAL=true ;;
        --update) MODE=update ;;
        --uninstall) MODE=uninstall ;;
        --purge) PURGE=true ;;
        --certs-only) MODE=certs ;;
        -h|--help)
            echo "Usage: $0 [--local] [--update | --certs-only | --uninstall [--purge]]"
            exit 0
            ;;
        *) fail "Unknown option: $1" ;;
    esac
    shift
done
[[ $EUID == 0 ]] || fail 'Run this script as root.'
[[ $PURGE == false || $MODE == uninstall ]] || fail '--purge requires --uninstall.'
exec 9>/run/lock/netstorage-install.lock
flock -n 9 || fail 'A NetStorage installation command is already running.'

compose() {
    compose_at "$ENV_FILE" "$STATE/docker-compose.yml" "$@"
}

compose_at() {
    local environment=$1 config=$2
    shift 2
    docker compose --project-directory "$STATE" --env-file "$environment" -f "$config" "$@"
}

setting() {
    sed -n "s/^$1=//p" "$ENV_FILE"
}

update_setting() {
    local key=$1 value=$2 environment=${3:-$ENV_FILE} temporary
    temporary=$(mktemp "$STATE/.env.XXXXXX")
    awk -v key="$key" -v value="$value" 'index($0, key "=") == 1 {print key "=" value; next} {print}' \
        "$environment" > "$temporary"
    mv -f "$temporary" "$environment"
}

confirm() {
    local value
    read -r -p "$1 [y/N] " value
    [[ $value == [yY] ]] || fail 'Cancelled.'
}

check_os() {
    . /etc/os-release
    [[ $ID == ubuntu && $VERSION_ID =~ ^(24|26)\.04$ && $(uname -m) == x86_64 ]] ||
        fail 'NetStorage requires Ubuntu 24.04 or 26.04 LTS on x86_64.'
}

dependencies() {
    apt-get update -qq
    apt-get install -y --no-install-recommends curl ca-certificates openssl ufw acl attr jq inotify-tools e2fsprogs iproute2 python3
    if ! docker compose version >/dev/null 2>&1; then
        install -m 0755 -d /etc/apt/keyrings
        curl -fsSL --retry 3 https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
        chmod 0644 /etc/apt/keyrings/docker.asc
        cat > /etc/apt/sources.list.d/docker.sources <<DOCKER
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: ${UBUNTU_CODENAME:-$VERSION_CODENAME}
Components: stable
Architectures: amd64
Signed-By: /etc/apt/keyrings/docker.asc
DOCKER
        apt-get update -qq
        apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    fi
    systemctl enable --now docker.service
}

docker_rotation() {
    local config=/etc/docker/daemon.json temporary
    install -d -m 0755 /etc/docker
    temporary=$(mktemp /etc/docker/.daemon.XXXXXX)
    if [[ -e $config ]]; then
        jq '. + {"log-driver": (.["log-driver"] // "json-file")} |
            if .["log-driver"] == "json-file" then
              .["log-opts"] = ({"max-size":"10m","max-file":"3"} + (.["log-opts"] // {}))
            else . end' "$config" > "$temporary"
        chmod --reference="$config" "$temporary"
    else
        jq -n '{"log-driver":"json-file","log-opts":{"max-size":"10m","max-file":"3"}}' > "$temporary"
        chmod 0644 "$temporary"
    fi
    dockerd --validate --config-file "$temporary" >/dev/null
    mv -f "$temporary" "$config"
}

release_images() {
    if $LOCAL; then
        [[ -f $HERE/docker-compose.yml && -d $HERE/containers ]] || fail '--local requires the source checkout.'
        local service tag
        tag="source-$(openssl rand -hex 6)"
        for service in samba stunnel api web; do
            docker build --tag "netstorage-local/$service:$tag" -f "$HERE/containers/$service/Dockerfile" "$HERE"
        done
        IMAGE_SAMBA="netstorage-local/samba:$tag"
        IMAGE_STUNNEL="netstorage-local/stunnel:$tag"
        IMAGE_API="netstorage-local/api:$tag"
        IMAGE_WEB="netstorage-local/web:$tag"
    else
        local address
        for address in "$IMAGE_SAMBA" "$IMAGE_STUNNEL" "$IMAGE_API" "$IMAGE_WEB"; do
            [[ $address =~ ^ghcr\.io/[a-z0-9._/-]+@sha256:[a-f0-9]{64}$ ]] ||
                fail 'Release digests are missing. Use a published installer or --local from a source checkout.'
        done
        [[ $RELEASE_REF =~ ^[a-f0-9]{40}$ ]] || fail 'The release source revision is missing.'
    fi
}

source_file() {
    local source=$1 destination=$2 mode=$3 temporary
    if $LOCAL; then
        install -m "$mode" "$HERE/$source" "$destination"
    else
        temporary=$(mktemp "$STATE/.download.XXXXXX")
        curl -fsSL --retry 3 "https://raw.githubusercontent.com/$RELEASE_REPO/$RELEASE_REF/$source" -o "$temporary"
        install -m "$mode" "$temporary" "$destination"
        rm -f "$temporary"
    fi
}

setup_volume() {
    local size maximum recommended free temporary
    install -d "$IMAGE_DIR" "$STATE" /etc/systemd/system/docker.service.d
    if [[ ! -e $VOLUME ]]; then
        lsblk
        df -h /
        free=$(df --output=avail -B1 "$IMAGE_DIR" | tail -1)
        maximum=$((free / GIB - 12))
        recommended=$((free / GIB - 22))
        (( maximum >= 10 )) || fail 'The volume requires at least 22 GiB of free space.'
        (( recommended >= 10 )) || recommended=10
        read -r -p "Storage size in GiB [$recommended, maximum $maximum]: " size
        size=${size:-$recommended}
        [[ $size =~ ^[1-9][0-9]{0,8}$ ]] && ((size >= 10 && size <= maximum)) || fail 'Invalid volume size.'
        confirm "Allocate $size GiB?"
        temporary=$(mktemp "$IMAGE_DIR/.data.XXXXXX")
        if ! fallocate -l "${size}G" "$temporary" || ! mkfs.ext4 -q -L NETSTORAGE -m 0 -E nodiscard "$temporary"; then
            rm -f "$temporary"
            fail 'Failed to prepare the loop image.'
        fi
        mv -f "$temporary" "$VOLUME"
    fi
    if ! mountpoint -q "$DATA_DIR"; then
        [[ ! -L $DATA_DIR ]] || fail "Invalid mountpoint: $DATA_DIR"
        mkdir -p "$DATA_DIR"
        [[ -z $(find "$DATA_DIR" -mindepth 1 -maxdepth 1 -print -quit) ]] ||
            fail "Mountpoint must be empty: $DATA_DIR"
        chattr +i "$DATA_DIR"
    fi
    source_file install/volume.sh "$STATE/volume.sh" 0700
    cat > "$VOLUME_UNIT" <<'UNIT'
[Unit]
Description=NetStorage ext4 loop volume
RequiresMountsFor=/var/lib/netstorage
Before=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/opt/netstorage/volume.sh start
ExecStop=/opt/netstorage/volume.sh stop

[Install]
WantedBy=multi-user.target
UNIT
    cat > "$DOCKER_DROPIN" <<'UNIT'
[Unit]
Requires=netstorage-volume.service
After=netstorage-volume.service
UNIT
    chmod 0644 "$VOLUME_UNIT" "$DOCKER_DROPIN"
    systemctl daemon-reload
    systemctl enable --now netstorage-volume.service
    mountpoint -q "$DATA_DIR" || fail 'The NetStorage volume is not mounted.'
    if [[ -e $DATA_DIR/.volume-id ]]; then
        [[ $(cat "$DATA_DIR/.volume-id") == "$(setting VOLUME_ID)" ]] || fail 'The volume ID does not match this installation.'
    else
        printf '%s\n' "$(setting VOLUME_ID)" > "$DATA_DIR/.volume-id"
    fi
    if [[ ! -d $DATA_DIR/storage ]]; then
        install -m 0750 -d "$DATA_DIR/storage"
    fi
}

ask_ip() {
    local default=$1
    read -r -p "External IPv4 address [$default]: " server_ip
    server_ip=${server_ip:-$default}
    python3 -c 'import ipaddress,sys; ipaddress.IPv4Address(sys.argv[1])' "$server_ip" ||
        fail 'Invalid IPv4 address.'
}

ask_port() {
    local label=$1 default=$2 variable=$3 value
    read -r -p "$label [$default]: " value
    value=${value:-$default}
    [[ $value =~ ^[1-9][0-9]{0,4}$ ]] && ((value >= 1024 && value <= 65535 && value != 445)) || fail 'Invalid TCP port.'
    [[ -z $(ss -lntH "sport = :$value") ]] || fail "TCP port $value is already in use."
    printf -v "$variable" '%s' "$value"
}

ask_password() {
    local repeated
    read -rs -p 'Administrator SMB password (15–128 characters): ' admin_password
    printf '\n'
    read -rs -p 'Repeat administrator SMB password: ' repeated
    printf '\n'
    [[ $admin_password == "$repeated" && ${#admin_password} -ge 15 && ${#admin_password} -le 128 ]] ||
        fail 'Passwords must match and contain 15 to 128 characters.'
}

write_environment() {
    local default_ip temporary
    default_ip=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<=NF;i++) if($i=="src"){print $(i+1);exit}}')
    ask_ip "$default_ip"
    read -r -p 'Administrator login [admin]: ' login
    login=${login:-admin}
    [[ $login =~ ^[a-z][a-z0-9_-]{0,30}$ && $login != root && $login != nobody &&
       $login != netstorage && $login != netstorage-svc ]] || fail 'Invalid administrator login.'
    ask_port 'HTTPS administration port' 8443 admin_port
    ask_port 'TLS tunnel port' 8445 stunnel_port
    [[ $admin_port != "$stunnel_port" ]] || fail 'The HTTPS and TLS tunnel ports must differ.'
    local bind_ip=${BIND_IP:-0.0.0.0}
    python3 -c 'import ipaddress,sys; ipaddress.IPv4Address(sys.argv[1])' "$bind_ip" || fail 'Invalid bind address.'
    temporary=$(mktemp "$STATE/.env.XXXXXX")
    cat > "$temporary" <<ENV
IMAGE_SAMBA=$IMAGE_SAMBA
IMAGE_STUNNEL=$IMAGE_STUNNEL
IMAGE_API=$IMAGE_API
IMAGE_WEB=$IMAGE_WEB
SERVER_IP=$server_ip
BIND_IP=$bind_ip
ADMIN_LOGIN=$login
ADMIN_PANEL_PORT=$admin_port
STUNNEL_PORT=$stunnel_port
VOLUME_ID=$(openssl rand -hex 16)
INTERNAL_RPC_SECRET=$(openssl rand -hex 32)
WEB_RPC_SECRET=$(openssl rand -hex 32)
SVC_SMB_PASSWORD=$(openssl rand -hex 32)
ENV
    mv -f "$temporary" "$ENV_FILE"
}

firewall() {
    ufw default deny incoming
    ufw allow 22/tcp
    if [[ -n ${SSH_CONNECTION:-} ]]; then
        local ssh_port
        ssh_port=$(awk '{print $4}' <<< "$SSH_CONNECTION")
        [[ $ssh_port == 22 ]] || ufw allow "$ssh_port/tcp"
    fi
    firewall_port "$(setting ADMIN_PANEL_PORT)" 'NetStorage panel'
    firewall_port "$(setting STUNNEL_PORT)" 'NetStorage tunnel'
    ufw --force enable
    echo 'Docker publishes the HTTPS and TLS tunnel ports directly. SMB port 445 remains internal.'
}

firewall_port() {
    local port=$1 description=$2
    if ! ufw show added | awk -v rule="ufw allow $port/tcp" '
        $0 == rule || index($0, rule " comment ") == 1 { found = 1 }
        END { exit !found }'; then
        ufw allow "$port/tcp" comment "$description"
        printf '%s\n' "$port" >> "$STATE/.firewall-ports"
    fi
}

use_release_images() {
    local environment=${1:-$ENV_FILE} service
    for service in IMAGE_SAMBA IMAGE_STUNNEL IMAGE_API IMAGE_WEB; do
        update_setting "$service" "${!service}" "$environment"
    done
}

copy_database() {
    python3 - "$1" "$2" <<'PY'
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

source = Path(sys.argv[1]).as_uri() + '?mode=ro'
with closing(sqlite3.connect(source, uri=True)) as original, closing(sqlite3.connect(sys.argv[2])) as destination:
    original.backup(destination)
    if destination.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise SystemExit("SQLite integrity check failed.")
PY
}

upgrade() (
    local backup database_dir database candidate_env candidate_compose next_database_dir
    local switching=false
    local database_mount='.services.api.volumes[] | select(.target == "/app/data") | .source'
    database_dir=$(compose config --format json | jq -er "$database_mount")
    database="$database_dir/netstorage.sqlite"
    [[ -f $database ]] || fail "The installed NetStorage database is missing: $database"

    release_images
    install -d -m 0700 "$STATE/backups"
    backup=$(mktemp -d "$STATE/backups/update-$(date -u +%Y%m%dT%H%M%SZ).XXXXXX")
    cp -p "$ENV_FILE" "$backup/.env"
    cp -p "$STATE/docker-compose.yml" "$backup/docker-compose.yml"

    candidate_env="$backup/next.env"
    candidate_compose="$backup/compose.next.yml"
    cp -p "$ENV_FILE" "$candidate_env"
    use_release_images "$candidate_env"
    source_file docker-compose.yml "$candidate_compose" 0600
    next_database_dir=$(compose_at "$candidate_env" "$candidate_compose" config --format json | jq -er "$database_mount")
    [[ $database_dir == "$next_database_dir" ]] || fail 'The new configuration points to a different database directory.'
    if ! $LOCAL; then compose_at "$candidate_env" "$candidate_compose" pull; fi
    compose_at "$candidate_env" "$candidate_compose" run --rm --no-deps -T api python manage.py check-bundle </dev/null

    recover_upgrade() {
        local status=$?
        if ((status == 0)); then return; fi
        if $switching; then
            if ! { compose stop web api &&
                cp -p "$backup/.env" "$ENV_FILE" &&
                cp -p "$backup/docker-compose.yml" "$STATE/docker-compose.yml" &&
                copy_database "$backup/netstorage.sqlite" "$database"; }; then
                printf 'Could not restore the previous installation. Backup: %s\n' "$backup" >&2
                return
            fi
        fi
        if compose up -d --wait --wait-timeout 180; then
            printf 'Update failed. The previous installation is running. Backup directory: %s\n' "$backup" >&2
        else
            printf 'Update failed, and the previous installation did not become healthy. Backup directory: %s\n' "$backup" >&2
        fi
    }

    trap recover_upgrade EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    compose stop web api
    copy_database "$database" "$backup/netstorage.sqlite"
    switching=true
    mv -f "$candidate_env" "$ENV_FILE"
    mv -f "$candidate_compose" "$STATE/docker-compose.yml"
    compose up -d --wait --wait-timeout 180
    printf 'NetStorage updated. Configuration and SQLite backup: %s\n' "$backup"
)

uninstall() {
    [[ -f $ENV_FILE ]] || fail 'NetStorage installation not found.'
    if $PURGE; then confirm 'Permanently delete the NetStorage volume, database and PKI?'; fi
    compose down --remove-orphans
    if command -v ufw >/dev/null && [[ -f $STATE/.firewall-ports ]]; then
        local port
        while read -r port; do
            [[ $port =~ ^[0-9]{4,5}$ ]] || continue
            ufw --force delete allow "$port/tcp" >/dev/null 2>&1 || true
        done < "$STATE/.firewall-ports"
        rm -f "$STATE/.firewall-ports"
    fi
    if [[ -f $VOLUME_UNIT ]]; then
        rm -f "$DOCKER_DROPIN"
        systemctl daemon-reload
        systemctl disable --now netstorage-volume.service
        rm -f "$VOLUME_UNIT"
        systemctl daemon-reload
    fi
    if $PURGE; then
        ! mountpoint -q "$DATA_DIR" || fail 'The NetStorage volume is still mounted.'
        [[ -z $(losetup -j "$VOLUME") ]] || fail 'The NetStorage loop device is still attached.'
        if [[ -f $VOLUME ]]; then rm -f "$VOLUME"; fi
        if [[ -d $DATA_DIR && ! -L $DATA_DIR ]]; then
            chattr -i "$DATA_DIR"
            rmdir "$DATA_DIR"
        fi
        rm -rf -- "$STATE"
        rmdir "$IMAGE_DIR" 2>/dev/null || true
    else
        rm -f "$STATE/.installed"
        touch "$STATE/.uninstalled"
        echo "Application stopped. State and volume are retained under $STATE and $IMAGE_DIR."
    fi
}

if [[ $MODE == uninstall ]]; then uninstall; exit; fi
check_os
if [[ $MODE == certs ]]; then
    [[ -f $STATE/.installed ]] || fail 'NetStorage installation not found.'
    ask_ip "$(setting SERVER_IP)"
    compose run --rm --no-deps -T -e "SERVER_IP=$server_ip" api python manage.py renew-server </dev/null
    update_setting SERVER_IP "$server_ip"
    compose up -d --force-recreate --wait --wait-timeout 180 api web stunnel
    printf 'Server certificate renewed for %s. Update connect= on existing clients.\n' "$server_ip"
    exit
fi
if [[ -f $STATE/.installed ]]; then upgrade; exit; fi
[[ $MODE != update ]] || fail 'Finish installation before updating images.'

# Validate the release before changing the host. A source build needs Docker first.
if ! $LOCAL; then release_images; fi
dependencies
if $LOCAL; then release_images; fi
docker_rotation
install -d -m 0700 "$STATE" "$STATE/samba-state" "$STATE/samba-state/"{etc,lib,users}
install -d -m 0700 -o 10001 -g 10001 "$STATE/db" "$STATE/pki"
if [[ ! -f $ENV_FILE ]]; then write_environment; else use_release_images; fi
login=$(setting ADMIN_LOGIN)
source_file docker-compose.yml "$STATE/docker-compose.yml" 0600
if ! $LOCAL; then compose pull; fi
compose run --rm --no-deps -T api python manage.py check-bundle </dev/null
setup_volume
firewall
compose run --rm --no-deps -T api python manage.py init-pki </dev/null
compose up -d --wait --wait-timeout 180
if [[ ! -f $STATE/.bootstrapped ]]; then
    ask_password
    p12_password=$(openssl rand -hex 16)
    zipfile=$(mktemp /root/.netstorage-admin.XXXXXX)
    if ! printf '%s\n%s\n' "$admin_password" "$p12_password" |
        compose exec -T api python manage.py bootstrap "$login" > "$zipfile"; then
        rm -f "$zipfile"
        fail 'Administrator bootstrap failed. For certificate recovery, use manage.py issue-admin.'
    fi
    unset admin_password
    serial=$(python3 -c 'from zipfile import ZipFile; import sys; sys.stdout.buffer.write(ZipFile(sys.argv[1]).read("client.pem"))' "$zipfile" |
        openssl x509 -noout -serial | cut -d= -f2)
    [[ $serial =~ ^[0-9A-F]{1,40}$ ]] || fail 'The administrator bundle has no certificate serial.'
    zipname="/root/netstorage-admin-$serial.zip"
    mv "$zipfile" "$zipname"
    touch "$STATE/.bootstrapped"
    printf 'Administrator bundle: %s\nPKCS#12 password: %s\n' "$zipname" "$p12_password"
    unset p12_password
fi
touch "$STATE/.installed"
rm -f "$STATE/.uninstalled"
printf 'Panel: https://%s:%s\nSMB tunnel: %s:%s\n' "$(setting SERVER_IP)" "$(setting ADMIN_PANEL_PORT)" \
    "$(setting SERVER_IP)" "$(setting STUNNEL_PORT)"
echo 'Import ca.crt and admin.p12, then open the panel with the administrator certificate.'
echo 'On Windows, run autoinstall.cmd from the certificate ZIP as administrator, then run connectR.cmd as the regular user.'
