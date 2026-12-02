NetStorage client for Windows 10 x64

Extract the entire ZIP to a private folder. Right-click setup-windows10.cmd
and select Run as administrator. Setup verifies all file hashes and installs
the tunnel and the Microsoft KM-TEST loopback adapter.

In your normal Windows session, use Explorer to map Z: to \\NETSTORAGE\storage
or run connect-z.bat. Sign in with NETSTORAGE\your-username and your SMB password.

If this is an administrator ZIP, import ca.crt into Trusted Root Certification
Authorities, then import admin.p12 into your personal certificate store using
the separately displayed password. Select the NetStorage certificate when
your browser prompts for one. Keep the ZIP and credentials private.

For renewal, extract the new ZIP and run setup again. To uninstall, disconnect
Z: from your normal Windows session, then run uninstall-windows10.cmd as
administrator.

The stunnel binary and corresponding stunnel source are supplied by
https://www.stunnel.org/downloads.html. See the included source for licensing.
