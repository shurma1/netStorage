NetStorage client for Windows 10 x64 and Windows 11

Extract the entire ZIP to a private folder. Right-click setup-windows10.cmd
and select Run as administrator. Setup verifies all file hashes and installs
the tunnel and the Microsoft KM-TEST loopback adapter.

In your normal Windows session, use Explorer to map \\NETSTORAGE\storage or
run connect-z.bat to map Z:. Sign in with NETSTORAGE\your-username and your
SMB password. The Windows client always connects to the tunnel on TCP 445.

If Windows file and printer sharing holds TCP 445 and this PC is used only
as an SMB client, run setup-windows10.cmd -ClientOnly from an elevated
command prompt. This turns off inbound SMB sharing and preserves outbound
SMB connections. Uninstall restores the saved Windows Server service
configuration. If the installer requests a restart, run setup again after it.

If this is an administrator ZIP, import ca.crt into Trusted Root Certification
Authorities, then import admin.p12 into your personal certificate store using
the separately displayed password. Select the NetStorage certificate when
your browser prompts for one. Keep the ZIP and credentials private.

For renewal, extract the new ZIP and run setup again. To uninstall, disconnect
Z: from your normal Windows session, then run uninstall-windows10.cmd as
administrator.

The stunnel binary and corresponding stunnel source are supplied by
https://www.stunnel.org/downloads.html. See the included source for licensing.
