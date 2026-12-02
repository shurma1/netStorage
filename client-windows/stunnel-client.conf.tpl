client = yes
sslVersion = TLSv1.3
sessionResume = no
debug = notice
output = @INSTALL_DIR@\stunnel.log

[netstorage]
accept = 10.255.255.2:445
connect = @ENDPOINT@
cert = @INSTALL_DIR@\config\client.pem
CAfile = @INSTALL_DIR@\config\ca.crt
verifyChain = yes
checkHost = netstorage-srv
sni = netstorage-srv
socket = a:SO_KEEPALIVE=1
socket = r:SO_KEEPALIVE=1
