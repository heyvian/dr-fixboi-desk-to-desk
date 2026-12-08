# Dr. FixBoi®’s Desk to Desk

Desk to Desk lets you control a Windows PC from another Windows PC, a Mac, or Android. It also handles file copies, two-way folder sync, live folders, and recovery.

[Download Windows Setup](https://github.com/heyvian/dr-fixboi-desk-to-desk/releases/download/v0.8.0/Desk-to-Desk-Windows-x64-Setup.exe) · [Download ZIP](https://github.com/heyvian/dr-fixboi-desk-to-desk/releases/download/v0.8.0/Desk-to-Desk-Windows-x64.zip) · [Install and use Desk to Desk](https://heyvian.github.io/dr-fixboi-desk-to-desk/) · [Release notes](https://github.com/heyvian/dr-fixboi-desk-to-desk/releases/tag/v0.8.0)

The Windows app supports Windows 10 and 11 on x64. You’ll need administrator access for the component installers and host setup, an internet connection, and a Tailscale account. The Windows setup executable is unsigned.

## Use Desk to Desk on Android

[Download the signed Android APK](https://heyvian.github.io/dr-fixboi-desk-to-desk/Desk-to-Desk-Android.apk) for ARM64 phones with Android 8 or later. Open it on the phone and allow installs from your browser if Android asks. The APK updates the original Wake Sender in place and retains its pairing. A [legacy wake-only download](https://heyvian.github.io/dr-fixboi-desk-to-desk/Desk-to-Desk-Wake-Sender.apk) remains available for other Android architectures.

- **Desktop** opens the official RustDesk app. Install RustDesk and Tailscale, connect Tailscale to the account you use on Windows, and run **Setup → Configure this PC as host** on Windows with your phone selected. Enter the Windows PC’s Tailscale IPv4 address in the Android app and choose **Connect with RustDesk**. The current Windows host setup allows one client at a time.
- **Files** copies files or whole folders and syncs folders in both directions. On Windows, install v0.8.0 or later, run **Setup → Enable incoming transfers**, and copy the PC’s sync Device ID from **Transfers → Paired PCs → Copy my device ID**. On Android, choose **Files → Start file transfers**, enter the computer’s address and Device ID, and choose **Pair for file transfers**. Open received files with **Open working files**. To sync an original folder on Android 11 or later, including a connected USB drive, choose **Sync an original Android or USB folder** and grant All files access. You can also sync a working copy in the Desk to Desk library using the standard folder picker.
- **Live** opens a Windows live folder in an installed file manager that accepts SMB links and supports encrypted SMB 3. Create the share for the phone on Windows and paste the copied address on Android.
- **Recovery** sends wake and service recovery requests from the phone you carry. **Wake sender** is the mode for a separate phone that stays plugged in at home. Switch modes from inside the app. [Recovery instructions](RECOVERY.md)

Keep Tailscale connected and the file transfer notification active while syncing. Android 15 and later can pause long-running background file transfers. To resume, reopen Desk to Desk and choose **Files → Start file transfers**.

## Use a Windows PC from a Mac

The Mac remote desktop client supports macOS 13 Ventura or later on Apple silicon and Intel. The PC runs the Windows app, and the Mac uses Tailscale and RustDesk for the connection. [Download Desk to Desk for macOS](https://github.com/heyvian/dr-fixboi-desk-to-desk/releases/download/v0.8.0/Desk-to-Desk-macOS.dmg)

1. Open the disk image and drag **Desk to Desk** into **Applications**. Open it from there. This preview is ad hoc signed and distributed without Apple notarization. If macOS blocks it, use **System Settings → Privacy & Security → Open Anyway** after your first attempt to open it. [Apple’s instructions](https://support.apple.com/en-us/102445)
2. If the Mac is missing Tailscale or RustDesk, use the download buttons in Desk to Desk to get the official apps. Install both, then open Tailscale and sign in to the same account you use on the Windows PC.
3. On the Windows PC, set a permanent RustDesk password if you haven’t already. In Desk to Desk’s **Setup**, select the Mac and click **Configure this PC as host**. The Mac’s Tailscale address appears in its Desk to Desk window to help identify it. Host setup allows the selected device. Reconfiguring the host switches which device is allowed.
4. On the Mac, choose **Refresh devices**, select the Windows PC, and click **Connect**. Enter the host password in RustDesk. Keep the Windows PC awake while using it remotely.

### Sync folders between Mac and Windows

Install v0.7.2 or later on both computers, connect them to the same Tailscale account, and keep Desk to Desk open. On Windows, use **Setup → Enable incoming transfers** if the Mac can see the PC but cannot start a transfer.

- **Mac to Windows.** Open **File Sync**, select the PC, and choose **Sync folder…**. On the PC, find it in **Transfers → Activity** and choose **Open working folder**.
- **Windows to Mac.** Use **Files → Sync folder…** on Windows and select the Mac. On the Mac, find the transfer in **File Sync → Transfers**. Received files go to **~/Desk to Desk** by default. Use **Change location…** to choose where future transfers arrive.

Both sides have a local working copy. Subfolders and saved changes sync both ways. The Mac uses the bundled Syncthing engine for these transfers. Tailscale is required for pairing. **Live folders** and **Recovery** are Windows features.

## Install Desk to Desk and connect your computers

1. On both PCs, run **Desk-to-Desk-Windows-x64-Setup.exe**. Setup installs Desk to Desk for your Windows user and adds it to the Start menu and Windows Installed apps. If you use the ZIP, extract the complete archive and run **Launch.cmd** to open it directly or **Install Desk to Desk.cmd** to create a Start menu shortcut.
2. In **Setup**, choose **Install and connect**. Desk to Desk checks for Tailscale and RustDesk, downloads either official installer if missing, verifies its SHA-256 checksum, and opens the Windows installer. It starts Tailscale on this PC before checking whether you’re connected. Approve the Windows administrator prompts and sign into the same Tailscale account on both PCs in your browser. If Windows asks you to restart, reopen Desk to Desk afterward and choose **Install and connect** again.

### Set up remote desktop

1. On the **home PC**, choose **Open RustDesk to set password** in Setup. In RustDesk, choose **⋮ → Settings → Security → Set permanent password**. Then select the laptop in Desk to Desk’s Setup, choose **Configure this PC as host**, and approve the Windows prompt. Desk to Desk starts the RustDesk service if needed, sets it to use the permanent password, and enables Direct IP access on TCP 21118 for the selected laptop. Keep the home PC awake.
2. On the **laptop**, choose the home PC in **Remote Desktop**, then **Connect**. Enter the password in RustDesk. The remote session opens in a separate window while Desk to Desk stays available for files. You can refresh the device list in Setup if a PC was just added to Tailscale.

Desk to Desk lets RustDesk and Tailscale handle your passwords and sign-in. No router port forwarding or separately rented relay is required for this configuration. Open RustDesk’s **Display** settings to turn on **Show displays as individual windows**. If the laptop has an external monitor, you can also enable **Use all my displays for the remote session**. The home PC needs an active second display for two independent remote screens, which can be a virtual display or an HDMI dummy adapter. See [RustDesk’s display options](https://rustdesk.com/docs/en/self-host/client-configuration/advanced-settings/#displays-as-individual-windows).

If RustDesk says **Your IP is blocked by the peer**, select the connecting laptop in **Setup** on the home PC and run **Configure this PC as host** again. Do this after updating if you previously configured the host on an older version, or if you are connecting from a different laptop.

### If browser sign-in finishes but the PC is missing

Use **Setup → Sign in to Tailscale** to retry on the affected PC without reinstalling either tool. Desk to Desk waits for the local Tailscale connection. **Open Tailscale** starts its Windows tray app so you can check the account or use its **Log in** or **Connect** action.

If Setup reports that the PC needs approval, approve that device in the [Tailscale Machines page](https://login.tailscale.com/admin/machines), then choose **Refresh devices**. If Setup shows a Tailscale IP but zero other devices, check that both PCs joined the same Tailscale network.

## Send files between PCs

Keep Desk to Desk running on both PCs and sign in to the same Tailscale account. This works with or without a remote desktop session. Start on the **PC that has the files**. In **Files**, open a local or USB drive and select a file or folder.

Choose **Refresh** or press **F5** to reload the current view. Use **Sync folder…** to pick a whole folder directly. Its files and subfolders sync together.

| Choose in Files | What happens | Where to look on the other PC |
| --- | --- | --- |
| **Copy once** | Sends a separate copy. Later edits stay on the PC where you make them. | **Transfers → Activity**. Wait for **Copy complete**, select the row, and choose **Open working folder**. |
| **Sync both ways** | Creates a local working copy on the other PC. Saved changes travel in both directions. | **Transfers → Activity**. Wait for **Up to date**, select the row, and choose **Open working folder**. |
| **Share live folder** | Lets another PC open and edit the original folder over the network. The PC holding it and its drive must stay online. | **Live folders**. Paste the shared address and open it in File Explorer or map it as a drive. |

**Copy to this PC** saves a separate copy to a folder you choose on the PC you’re using. It is also available when browsing a live folder.

### Copy or sync and find the result

1. On the sending PC, choose **Copy once** or **Sync both ways**, select the destination PCs, and confirm. Desk to Desk pairs PCs on the same Tailscale account and starts receiving automatically. **Transfers** opens so you can check progress.
2. On the receiving PC, open **Transfers → Activity** and select the transfer. The path below the table shows where its files are on that PC. **Open working folder** opens that location in File Explorer. On the sending PC, keep opening the original files.
3. **Incoming files on this PC** shows the base folder for new arrivals. It defaults to **Desk to Desk** in your Windows user folder on a fresh install. Choose **Change location…** to point future arrivals to another folder or local drive. Desk to Desk preserves the sending PC name, drive label, and folder hierarchy. Existing transfers stay at their current paths.

For example, to use files from a USB drive plugged into your laptop, start the transfer on the laptop and choose your desktop. Open the desktop’s **Transfers** page to find the local copy. If your files reference other files, such as images or data, send their containing folder to preserve relative paths.

- If a destination is missing or unreachable, confirm both PCs appear in **Setup → Refresh devices**. On the receiving PC, choose **Setup → Enable incoming transfers** and approve Windows administrator access. This is useful if you first connected Tailscale after installing or are running from the ZIP. Keep the destination app running when starting the transfer.
- Manually paired PCs can be managed in **Transfers → Paired PCs**. If a row is marked **Invitation to accept**, select it and choose **Accept invitation…** on the receiving PC. Use **Setup → Display name…** to distinguish PCs with the same name.
- When editing a synced file, wait for **Up to date** before switching PCs. Folder sync also propagates renames and deletions. If simultaneous edits conflict, Desk to Desk preserves both versions. Use **Review conflict** to find them. Syncthing retains up to five versions of files replaced or removed by a remote peer in the hidden **.stversions** folder.
- Keep Desk to Desk running on the source PC for single-file sync. It can stay in the tray. Files already received remain usable while the other PC or drive is offline. Sync resumes when both sides are available. Reconnect USB folders at their original drive letter.
- When a one-time copy is complete, **Finish copy…** clears its transfer entry on this PC. Finishing on the sender also removes the temporary send copy. **Stop sync…** keeps existing files on both PCs and stops future changes from syncing.

### Open a live folder in an app

1. On the PC holding the folder, select it in **Files** and choose **Share live folder…**. Select the PC that should have access, confirm the share name and an account on the source PC that can edit the folder, then approve the Windows prompt.
2. Send the copied folder address to the other PC. That PC opens **Live folders**, pastes the address, and chooses **Open in File Explorer**. If Windows prompts, use the source PC’s Windows account and password.
3. Choose **Map a drive letter** to open or save through **This PC** in an app’s file picker. Edits go directly to the source folder. Desk to Desk uses an encrypted Windows share and scopes its new firewall rule to the selected Tailscale peer. To retire a share, remove it in Windows **Computer Management → Shared Folders → Shares**, then remove its Desk to Desk rule in **Windows Defender Firewall with Advanced Security**.

If an older version showed **Permission denied** for a temporary result file, retry **Share live folder** with the same folder, share name, receiving PC, and account. Desk to Desk will recover the existing address when those settings match.

## Run Desk to Desk in the background

Open **Startup & tray** and enable **Start in the tray when I sign in to Windows** on each PC where you want sync to resume automatically. Windows starts the app after you sign in. If you run from the ZIP, keep the extracted folder in the same place or re-enable the option after moving it.

Closing the window sends Desk to Desk to the tray by default. Use **App menu → Hide to tray** any time, or enable **Hide to tray when I minimize the window** to use the regular minimize button. Reopen it from the tray icon or the Start menu. If the tray icon is in the notification area overflow, open **Show hidden icons** beside the clock. Choose **Exit Desk to Desk** from the tray menu or the **App menu** to quit.

## Update or uninstall Desk to Desk

Desk to Desk checks this repository’s GitHub Releases at startup, including previews. It asks before downloading a newer setup executable, verifies GitHub’s SHA-256 digest, and opens Windows Setup. You can check manually in **Setup → Check for updates**. Settings, paired PCs, and sync jobs stay in your Windows user profile when you switch from the ZIP or install an update.

If v0.3.7 reports that it is up to date, choose **Exit Desk to Desk** from the tray menu and run the current Windows Setup over your existing installation. The old updater stopped recognizing new installers after the repository was renamed.

To uninstall the setup version, open Windows **Settings → Apps → Installed apps** and uninstall **Desk to Desk**. On Windows 10, use **Apps & features**. Setup leaves your files, settings, Tailscale, and RustDesk in place.

## Recover or wake the home PC

Use **Recovery** to start Tailscale and RustDesk remotely while the home PC is online. **Wake home PC** can wake supported hardware from full shutdown when a wake sender stays online on your home network. The internet features use an HTTPS relay. [Recovery and Wake-on-LAN setup](RECOVERY.md)

## Credits

| Project | Role in Desk to Desk |
| --- | --- |
| [RustDesk](https://github.com/rustdesk/rustdesk) | Remote desktop, input, and multi-monitor controls. Desk to Desk installs the official Windows client during setup. |
| [Tailscale](https://github.com/tailscale/tailscale) and [WireGuard](https://www.wireguard.com/) | The private connection between PCs. Desk to Desk installs the official Tailscale Windows client during setup. |
| [Syncthing](https://github.com/syncthing/syncthing/tree/v2.1.7) | The bundled engine for encrypted sync, file version history, and conflict copies. Its Mozilla Public License 2.0 is included with the app. |
| [Python](https://www.python.org/) and [Tcl/Tk](https://www.tcl-lang.org/) | The bundled application runtime and desktop interface. Runtime licenses are included in the ZIP. |
| [Python Build Standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261124) | The portable Windows Python distribution. |
| [Inno Setup](https://jrsoftware.org/isinfo.php) | Builds the Windows setup executable and uninstaller. |
| [Windows SMB](https://learn.microsoft.com/en-us/windows-server/storage/file-server/smb-overview) | The built-in Windows protocol used for live folder access and mapped drives. |
| [python-qrcode](https://github.com/lincolnloop/python-qrcode) and [ZXing](https://github.com/zxing/zxing) | Generate the pairing QR on Windows and scan it in the Android app. |

## Build and verify

Use Python 3.12 or later and run `python package.py`. The builder verifies the pinned Windows x64 Python and Syncthing runtime archives and produces an unsigned ZIP in `dist`. The installer fetches the official Tailscale and RustDesk releases at setup time. The GitHub Actions workflow builds the ZIP and setup executable, verifies installation and uninstallation, and exercises two isolated Syncthing peers.

For local development on Windows, put `syncthing.exe` beside the Python source and run `python drive_link.py` with a Python installation that includes Tk.

On a Mac with Xcode or the Xcode Command Line Tools and Python 3.12 or later, run `bash macos/build.sh` to test Tailscale discovery and two-peer sync and build the universal disk image in `dist`.

For Android, run `android/build.sh` with the Android 35 SDK, build tools 35.0.0, JDK 17 or later, and Go 1.26.2. The script builds the ARM64 Syncthing executable from the verified release source, verifies the APK with a temporary signing key, and writes an unsigned distribution APK to `dist`.

Transfer behavior was verified with two Syncthing peers, including save-back, one-time copies, reconnects, and simultaneous-edit conflicts. Full Windows installation, live sharing, and dual-monitor performance still need a real-device test.
