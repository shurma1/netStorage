FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    ca-certificates nftables samba samba-vfs-modules smbclient python3-samba tini \
 && rm -rf /var/lib/apt/lists/*
COPY containers/samba/smb.conf.tpl /usr/local/share/netstorage/smb.conf
COPY containers/samba/entrypoint.sh /entrypoint.sh
COPY containers/samba/samba-agent /agent
ENTRYPOINT ["/usr/bin/tini","--","/entrypoint.sh"]
