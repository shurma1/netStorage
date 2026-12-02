FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    stunnel4 openssl inotify-tools tini \
 && rm -rf /var/lib/apt/lists/*
COPY containers/stunnel/stunnel.conf.tpl /etc/stunnel/netstorage.conf
COPY containers/stunnel/allowlist-watcher.sh /usr/local/bin/allowlist-watcher
ENTRYPOINT ["/usr/bin/tini","--","/usr/local/bin/allowlist-watcher"]
