foreground = yes
pid = /run/stunnel.pid
debug = notice
sslVersion = TLSv1.3
sessionResume = no
options = NO_TICKET
socket = a:SO_KEEPALIVE=1
socket = a:TCP_KEEPIDLE=60
socket = a:TCP_KEEPINTVL=15
socket = a:TCP_KEEPCNT=4
socket = r:SO_KEEPALIVE=1
socket = r:TCP_KEEPIDLE=60
socket = r:TCP_KEEPINTVL=15
socket = r:TCP_KEEPCNT=4
TIMEOUTconnect = 10

[smb-tls]
accept = 0.0.0.0:8445
connect = samba:445
delay = yes
cert = /pki/server/server.pem
CApath = /run/netstorage-allowlist/current
verifyChain = no
verifyPeer = yes
requireCert = yes
