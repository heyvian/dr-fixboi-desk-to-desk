# Dr. FixBoi®’s Desk to Desk

Desk to Desk connects your Windows PCs, launches a remote desktop session, and manages project files on local, portable, and shared drives. You can run Rhino on your home PC and keep the project copy on your laptop in sync.

[Download Windows Setup](https://github.com/heyvian/dr-fixboir-desk-to-desk/releases/download/v0.4.1/Desk-to-Desk-Windows-x64-Setup.exe) · [Download ZIP](https://github.com/heyvian/dr-fixboir-desk-to-desk/releases/download/v0.4.1/Desk-to-Desk-Windows-x64.zip) · [Install and use Desk to Desk](https://heyvian.github.io/dr-fixboir-desk-to-desk/) · [Release notes](https://github.com/heyvian/dr-fixboir-desk-to-desk/releases/tag/v0.4.1)

The preview targets Windows 10 and 11 on x64. You’ll need administrator access for the component installers and host setup, an internet connection, and a Tailscale account. The Windows setup executable is unsigned.

## Install Desk to Desk and connect your computers

1. On both PCs, run **Desk-to-Desk-Windows-x64-Setup.exe**. Setup installs Desk to Desk for your Windows user and adds it to the Start menu and Windows Installed apps. If you use the ZIP, extract the complete archive and run **Launch.cmd** to open it directly or **Install Desk to Desk.cmd** to create a Start menu shortcut.
2. In **Setup**, choose **Install and connect**. Desk to Desk checks for Tailscale and RustDesk, downloads either official installer if missing, verifies its SHA-256 checksum, and opens the Windows installer. It starts Tailscale on this PC before checking whether you’re connected. Approve the Windows administrator prompts and sign into the same Tailscale account on both PCs in your browser. If Windows asks you to restart, reopen Desk to Desk afterward and choose **Install and connect** again.
3. On the **home PC**, choose **Open RustDesk to set password** in Setup. In RustDesk, choose **⋮ → Settings → Security → Set permanent password**. Then select the laptop in Desk to Desk’s Setup, choose **Configure this PC as host**, and approve the Windows prompt. Desk to Desk starts the RustDesk service if needed, sets it to use the permanent password, and enables Direct IP access on TCP 21118 for the selected laptop. Keep the home PC awake.
4. On the **laptop**, choose the home PC in **Remote Desktop**, then **Connect**. Enter the password in RustDesk. The remote session opens in a separate window while Desk to Desk stays available for files. You can refresh the device list in Setup if a PC was just added to Tailscale.

Desk to Desk lets RustDesk and Tailscale handle your passwords and sign-in. No router port forwarding or separately rented relay is required for this configuration. Open RustDesk’s **Display** settings to turn on **Show displays as individual windows**. If the laptop has an external monitor, you can also enable **Use all my displays for the remote session**. The home PC needs an active second display for two independent remote screens, which can be a virtual display or an HDMI dummy adapter. See [RustDesk’s display options](https://rustdesk.com/docs/en/self-host/client-configuration/advanced-settings/#displays-as-individual-windows).

### If browser sign-in finishes but the PC is missing

Use **Setup → Sign in to Tailscale** to retry on the affected PC without reinstalling either tool. Desk to Desk waits for the local Tailscale connection. **Open Tailscale** starts its Windows tray app so you can check the account or use its **Log in** or **Connect** action.

If Setup reports that the PC needs approval, approve that device in the [Tailscale Machines page](https://login.tailscale.com/admin/machines), then choose **Refresh devices**. If Setup shows a Tailscale IP but zero other devices, check that both PCs joined the same Tailscale network.

## Run Desk to Desk in the background

Open **Startup & tray** and enable **Start in the tray when I sign in to Windows** on each PC where you want sync to resume automatically. Windows starts the app after you sign in. If you run from the ZIP, keep the extracted folder in the same place or re-enable the option after moving it.

Closing the window sends Desk to Desk to the tray by default. Use **App menu → Hide to tray** any time, or enable **Hide to tray when I minimize the window** to use the regular minimize button. Reopen it from the tray icon or the Start menu. If the tray icon is in the notification area overflow, open **Show hidden icons** beside the clock. Choose **Exit Desk to Desk** from the tray menu or the **App menu** to quit.

## Update or uninstall Desk to Desk

Desk to Desk checks this repository’s GitHub Releases at startup, including previews. It asks before downloading a newer setup executable, verifies GitHub’s SHA-256 digest, and opens Windows Setup. You can check manually in **Setup → Check for updates**. Settings, paired PCs, and sync jobs stay in your Windows user profile when you switch from the ZIP or install an update.

If v0.3.7 reports that it is up to date, choose **Exit Desk to Desk** from the tray menu and run the current Windows Setup over your existing installation. The old updater stopped recognizing new installers after the repository was renamed.

To uninstall the setup version, open Windows **Settings → Apps → Installed apps** and uninstall **Desk to Desk**. On Windows 10, use **Apps & features**. Setup leaves your files, settings, Tailscale, and RustDesk in place.

## Recover or wake the home PC

Use **Recovery** to start Tailscale and RustDesk remotely while the home PC is online. **Wake home PC** can wake supported hardware from full shutdown when a wake sender stays online on your home network. The internet features use an HTTPS relay. [Recovery and Wake-on-LAN setup](RECOVERY.md)

## Copy or sync project files

Install v0.3.9 or later on both PCs, connect them to your Tailscale account, and leave Desk to Desk running. Windows Setup enables a firewall rule for TCP 22279 on the Tailscale interface and may ask for Windows administrator permission once. If you use the ZIP or connect Tailscale later, use **Setup → Enable Tailscale sync** on the PC that will receive connections. The rule uses Tailscale IPv4 addresses and the app verifies that the other device belongs to the same Tailscale user. Tagged and shared devices remain eligible for manual pairing.

Choose a file or folder in **Browse drives** and select the destination PC. Desk to Desk pairs it automatically and starts the transfer in its sync library. You can also use **Computers & sync → Pair a computer…** to pair separately. Use **Setup → Display name…** to give your PC a name other Desk to Desk devices will see. The default is the Windows computer name. The picker includes each device’s Tailscale IP to distinguish identical names.

- **Sync selected file or folder** keeps both copies current. Automatic sync preserves the source PC display name, drive label, and folder hierarchy. If that destination is already in use, Desk to Desk chooses a new folder.
- **Copy once to PC** sends a snapshot of the selection. You can work from the copy as soon as the destination has it. Subsequent edits on either PC stay with that copy. Use **Stop sync / Finish copy…** to remove the completed transfer from Desk to Desk. Finishing on the sending PC removes its temporary snapshot while keeping the source file and the copies already received.
- **Copy to this PC** copies the selection to a folder you choose. This works with local files and files you are browsing through a live share. Desk to Desk leaves existing destination files in place.
- **Stop sync / Finish copy…** also stops an ongoing sync job and keeps existing files on both PCs.

For older versions and manually paired PCs, use **Copy my device ID** and **Pair with ID…**. Manual invitations and earlier invitations can be accepted from **Computers & sync** with a destination folder of your choice.

On a fresh install, the default transfer library is the **Desk to Desk** folder in your Windows user folder. Existing Drive Link or VIAN libraries and sync settings carry over. On each PC, use **Computers & sync → Default sync location → Change…** to pick a folder or drive for future incoming syncs and copies. Existing transfers keep their paths. If the selected drive is disconnected, incoming transfers wait for it. Receiving a single file creates a folder ending in **- sync** or **- copy** within that hierarchy. For Rhino projects that reference other models or textures, select the project folder to bring the relative paths along.

Save in Rhino on the home PC and Desk to Desk updates the laptop version as soon as the completed file transfers. If the USB drive disconnects, reconnect it and Desk to Desk resumes. Keep Desk to Desk running on the original PC for single-file sync. It can stay in the tray while it watches for changes. Whole-folder transfers can continue through the sync engine after you exit Desk to Desk. Reconnect USB folders with their original drive letter.

Folder sync propagates renames and deletions. The sync engine retains up to five versions of files replaced or deleted by a remote peer in the hidden **.stversions** folder. If both copies change before syncing, Desk to Desk preserves both versions and flags a conflict. **Review conflict** opens the files so you can pick which version to keep. Unsaved edits and merely having Rhino open do not trigger a conflict alert.

## Give Rhino direct access to a folder

1. On the source PC, select a folder in **Browse drives** and choose **Make folder accessible…**. Select the destination PC and enter a share name and a Windows account from the source PC that has permission to write there. Approve the Windows administrator prompt.
2. Desk to Desk creates a writable Windows share configured to require SMB encryption and adds a firewall allow rule scoped to that Tailscale peer. Desk to Desk copies the share address to your clipboard. Existing firewall rules still apply.
3. Paste the address into **Live access** on the other PC. Choose **Browse in Desk to Desk**, **Open in File Explorer**, or **Map a drive letter**. If Windows needs credentials, first open it in File Explorer and sign in with the source PC’s Windows account and password. Once it is mapped, select the drive in Rhino’s **File → Open**.
4. To retire a share, remove it from Windows Computer Management under **Shared Folders → Shares**, then remove its **Desk to Desk** firewall rule in Windows Defender Firewall with Advanced Security.

Both PCs and the source drive must stay online for live access. Share only folders you intend the other Windows account to access. Choose sync for a project that needs to stay workable while the source drive is disconnected.

## Credits

| Project | Role in Desk to Desk |
| --- | --- |
| [RustDesk](https://github.com/rustdesk/rustdesk) | Remote desktop, input, and multi-monitor controls. Desk to Desk installs the official Windows client during setup. |
| [Tailscale](https://github.com/tailscale/tailscale) and [WireGuard](https://www.wireguard.com/) | The private connection between PCs. Desk to Desk installs the official Tailscale Windows client during setup. |
| [Syncthing](https://github.com/syncthing/syncthing/tree/v2.1.7) | The bundled engine for encrypted sync, file version history, and conflict copies. Its Mozilla Public License 2.0 is included in the ZIP. |
| [Python](https://www.python.org/) and [Tcl/Tk](https://www.tcl-lang.org/) | The bundled application runtime and desktop interface. Runtime licenses are included in the ZIP. |
| [Python Build Standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261124) | The portable Windows Python distribution. |
| [Inno Setup](https://jrsoftware.org/isinfo.php) | Builds the Windows setup executable and uninstaller. |
| [Windows SMB](https://learn.microsoft.com/en-us/windows-server/storage/file-server/smb-overview) | The built-in Windows protocol used for live folder access and mapped drives. |
| [python-qrcode](https://github.com/lincolnloop/python-qrcode) and [ZXing](https://github.com/zxing/zxing) | Generate the pairing QR on Windows and scan it on the Android wake sender. |

## Build and verify

Use Python 3.12 or later and run `python package.py`. The builder verifies the pinned Windows x64 Python and Syncthing runtime archives and produces an unsigned ZIP in `dist`. The installer fetches the official Tailscale and RustDesk releases at setup time. The GitHub Actions workflow builds the ZIP and setup executable, verifies installation and uninstallation, and exercises two isolated Syncthing peers.

For local development on Windows, put `syncthing.exe` beside the Python source and run `python drive_link.py` with a Python installation that includes Tk.

Transfer behavior was verified with two Syncthing peers, including save-back, one-time copies, reconnects, and simultaneous-edit conflicts. Full Windows installation, live sharing, and dual-monitor performance still need a real-device test.
