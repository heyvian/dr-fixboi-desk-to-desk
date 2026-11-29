# Dr. FixBoi®’s Drive Link

Browse local Windows drives, sync selected Rhino projects between your PCs, and open live Windows shares through Parsec. The home PC can work from its own disk while completed saves travel back to the laptop.

## Try it on two PCs

1. Extract the Windows x64 ZIP to a permanent folder on each computer. Double-click **Launch.cmd**. The ZIP contains its own Python and Syncthing runtimes.
2. Under **Computers & sync**, copy each computer’s Device ID to the other computer using **Pair a computer…**. Compare the IDs on the two screens before pairing. Give the devices names such as **Home PC** and **Laptop**.
3. On the laptop, use **Browse drives** to find a disposable copy of a Rhino file or project folder. Select it and choose **Sync selected file or folder…**, then select **Home PC**.
4. On the home PC, open **Computers & sync** and double-click the invitation. Accept the suggested mirrored path. The default is under your user folder at **Drive Link\<source PC>\<original drive>\<original folders>**. A single file gets its own sync folder under the original parent path.
5. Wait until the status says **Synced**. Open the home PC copy in Rhino, save a change, then wait until the laptop shows **Synced** and open its original to verify the update. Try the reverse direction too. For linked models and textures, select the project folder so relative paths stay together.

The window’s close button minimizes the launcher. Keep it running on the source PC when syncing an individual file. Syncthing continues folder transfers after **Exit launcher** until Windows signs out or shuts down. Reopen Drive Link after signing in. A single-file sync resumes from its last shared version when the source drive reconnects. For a whole project folder, reconnect the USB drive with the same letter so Syncthing can find its folder marker again.

Two-way folder sync propagates renamed and deleted files. Syncthing keeps the five most recent versions of files replaced or deleted by a remote peer in the sync folder’s hidden **.stversions** directory. Single-file sync pauses if the original disappears. It resumes when the original returns. If both copies of a file change before they can be reconciled, the launcher shows a conflict. **Review conflict** opens the folders containing those versions. Choose your preferred version in File Explorer and copy it over the version you want to replace. For a preserved Syncthing conflict file, remove or archive the extra conflict file after you finish reviewing it. Drive Link does not track unsaved edits or detect when a file is merely open in Rhino.

## Live access through Parsec

Live access opens a writable SMB folder share. The files stay on the source drive and file operations depend on the connection. You can still stream the home PC using Parsec.

1. Connect both PCs to your Tailscale network. On the PC holding the files, pick a project folder and have the name of a specific Windows account that can read and write it. Use a regular password for Windows network authentication.
2. On the source PC, select the folder in **Browse drives** and choose **Make folder accessible…**. Enter a share name, the Windows account, and the destination’s Tailscale IPv4. Approve the Windows administrator prompt. The PowerShell window prints the share address. If you prefer to run the helper manually, open Windows PowerShell as administrator and use your own values:

   ~~~powershell
   .\LiveShare.ps1 -Folder 'E:\Studio' -Name 'Studio' -Account 'LAPTOP\Alex' -PeerAddress '100.65.1.2'
   ~~~

   The peer address is the Tailscale IPv4 of the computer that should connect. The script creates a writable share requiring SMB encryption and adds a Windows Firewall allow rule for that Tailscale peer. Existing Windows Firewall rules still apply. Avoid sharing folders with junctions to unrelated directories. Keep TCP 445 off your public router and restrict it in your Tailscale access policy to your paired machines.
3. In Drive Link on the other PC, paste the printed share path into **Live access** and open it in Explorer. Use the source account credentials if Windows prompts. You can enter the same path in Rhino’s **File → Open**, or use **This PC → Map network drive** in Explorer to give it a letter.
4. To retire this share on the source PC, run `Remove-SmbShare -Name Studio` and `Remove-NetFirewallRule -Name DrFixBoi-DriveLink-Studio` in elevated PowerShell.

Sync uses Syncthing device identities and TLS, including when it uses an encrypted relay connection. Pairing does not grant file access. Each share needs a specific invitation and acceptance. The Syncthing control interface listens on loopback, and Drive Link keeps its credentials and sync state under your Windows user profile.

## Build from source

Use Python 3.12 or later and run `python package.py`. It verifies the SHA-256 hashes of the pinned Windows x64 runtime downloads and creates an unsigned ZIP in `dist`. The GitHub Actions workflow builds the package and checks the bundled Python/Tk and Syncthing on Windows.

For local development on Windows, put `syncthing.exe` beside the Python source and run `python drive_link.py` with a Python installation that includes Tk.

The portable build includes [Syncthing](https://github.com/syncthing/syncthing/tree/v2.1.7) under the Mozilla Public License 2.0 and an unmodified runtime from [Python Build Standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261124). Their license text is packaged alongside the binaries.
