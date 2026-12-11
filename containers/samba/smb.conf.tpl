[global]
    netbios name = NETSTORAGE
    workgroup = NETSTORAGE-WG
    server role = standalone server
    server string = NetStorage
    security = user
    passdb backend = tdbsam
    rename user script = /usr/sbin/usermod -l %unew %uold
    server min protocol = SMB3_00
    server smb encrypt = if_required
    server multi channel support = no
    map to guest = never
    restrict anonymous = 2
    disable netbios = yes
    smb ports = 445
    load printers = no
    disable spoolss = yes
    printing = bsd
    printcap name = /dev/null
    log file = /dev/stdout
    max log size = 0
    vfs objects = acl_xattr
    nt acl support = yes
    map acl inherit = yes
    acl flag inherited canonicalization = no
    store dos attributes = yes
    create mask = 0660
    directory mask = 0770
    follow symlinks = no
    wide links = no

[storage]
    path = /data/storage
    server smb encrypt = required
    read only = no
    browseable = yes
    valid users = @netstorage_users
    csc policy = disable
    hide unreadable = yes
    hide dot files = yes

[svc-admin]
    path = /data/storage
    read only = no
    browseable = no
    valid users = netstorage-svc
    admin users = netstorage-svc
    hosts allow = 127.0.0.1
    hosts deny = ALL
