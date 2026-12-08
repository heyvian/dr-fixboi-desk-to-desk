# Recover or wake your home PC

Desk to Desk has two buttons for different situations. **Recover home PC** can start Tailscale and RustDesk while the home PC is on and has internet. **Wake home PC** asks a device on your home network to send a Wake-on-LAN packet while the home PC is off. Both internet buttons use a small HTTPS relay. The home PC and wake sender contact it through outbound connections, so the router needs no port forwarding.

## Set up the HTTPS relay once

Use a PHP 8 site with a valid HTTPS certificate. You can use shared web hosting, such as a DreamHost site that already has HTTPS. A separate virtual server is unnecessary. Use a dedicated site or subdomain if the existing site redirects all requests through a CMS.

1. Upload [recovery-relay.php](recovery-relay.php) to the document root. The URL you enter in Desk to Desk is its complete HTTPS URL, including `/recovery-relay.php`.
2. Create `~/.desk-to-desk-relay` **outside the website’s document root**. Set the directory to owner-only access. Create `config.php` in that directory using the example below and restrict it to owner read/write. Replace both values. The storage path is the absolute path to the private directory you just created. If PHP uses a different home directory, place this config directory alongside the document root.
3. Keep the access token for setup. Use a new random 64-character hex token, for example with `openssl rand -hex 32`. Desk to Desk separates your machines with distinct pairing keys. Keep the token and pairing codes private.

```php
<?php
return [
    'token' => 'PASTE_A_NEW_64_CHARACTER_LOWERCASE_HEX_TOKEN',
    'storage' => '/home/YOUR_WEB_USER/.desk-to-desk-relay',
];
```

The relay returns its latest signed request or result per pairing. It never receives the pairing key, and its token alone cannot issue a valid recovery command. The paired worker verifies the signature, operation, and expiry, and remembers requests it has already acted on. A request expires after two minutes. The relay keeps the most recent signed request and result in its private storage. A compromised relay can interrupt delivery. HTTPS redirects are rejected, so enter the final URL.

## Recover services on an awake PC

1. On the **home PC**, complete normal Tailscale and RustDesk setup. In the Tailscale tray, enable **Preferences → Run unattended** so Tailscale is available before Windows sign-in. Keep the home PC authenticated in Tailscale.
2. Open **Recovery → Set up service recovery**. Enter your relay URL and token and approve the Windows administrator prompt. This sets both services to start automatically and configures Windows to restart them after a crash. The background task starts at boot and runs even when Desk to Desk is closed.
3. On the **laptop**, open **Recovery → Pair a home PC** and paste the copied service recovery code. With the home PC still on, use **Test relay connection** and choose **recovery**. A reply verifies the path from the laptop to the home PC and back.
4. If Remote Desktop becomes unavailable, select **Recover home PC**. Read the service status, then try **Remote Desktop → Connect**. A Tailscale sign-out or expired login can still require reauthentication.

## Wake the PC from full shutdown

1. Connect the **home PC** using wired Ethernet and leave it plugged into power. In the PC’s UEFI/BIOS, enable Wake-on-LAN, Power On By PCI-E, or the manufacturer’s equivalent for **S5**. Some hardware cannot wake from S5. Check your motherboard or PC manual.
2. On the home PC, select **Recovery → Set up Wake-on-LAN**. Enter your relay details for wake from the internet. Select the wired adapter and approve the Windows prompt. Desk to Desk enables supported magic-packet settings and, if you choose **Yes**, turns off Windows Fast Startup. Restart once while at home to apply driver changes.
3. Paste the copied wake code into **Pair a home PC** on the laptop. Test **Wake on local network** from the laptop on your home Wi-Fi after fully shutting down the PC. A successful packet send does not confirm that the PC booted. Wait for the PC to come back online and verify Remote Desktop.
4. On a device that stays online on the **same home network**, install the wake sender using that same wake code. On Windows, choose **Recovery → Install wake sender** and approve the Windows prompt. A Raspberry Pi or NAS with Python 3 can run the sender as described below. A stock router may lack a way to run a sender. TELUS Boost Wi-Fi can keep providing Wi-Fi for this setup.
5. Test **Wake home PC** on the laptop using a mobile hotspot while still at home. After the relay reports the magic packet was sent, wait for Windows to boot, then use **Remote Desktop → Connect**. This lets you test the same path you will use at school.

### Wake sender on a Raspberry Pi or NAS

Copy [recovery.py](recovery.py) to the always-on device and run these commands from the directory containing the file. Use the wake code when prompted.

```sh
python3 recovery.py --pair-wake-sender ~/.desk-to-desk-wake
python3 recovery.py --agent ~/.desk-to-desk-wake
```

This starts the sender for testing. Configure the device’s supervisor or startup task to run the second command with absolute paths at boot. The sender needs outbound HTTPS and permission to send a local UDP broadcast.

### Use a spare Android phone as the sender

1. On the phone, open the [Desk to Desk download page](https://heyvian.github.io/dr-fixboi-desk-to-desk/) and choose **Download for Android**. Install the APK and choose **Wake sender**. Android may ask you to allow installs from your browser. A legacy wake-only APK is available for phones that aren’t ARM64.
2. On the home PC, after running **Set up Wake-on-LAN**, select **Recovery → Show wake QR**. In the Android app select **Scan QR code**, then **Start wake sender**. You can also paste the wake setup code. Scanning runs on the phone and the camera image stays there. The QR contains the private wake key. Only show it to a device you trust.
3. Leave the phone plugged in at home on your normal Wi-Fi. Test **Wake home PC** with the phone screen off and the laptop on a hotspot. The app runs a visible service and requests startup when the phone reboots. If the manufacturer stops background apps, check Android’s battery settings for Desk to Desk Wake Sender and test again after a reboot.

The APK supports Android 8 and newer. It verifies the same signed requests as the Windows and Python wake senders. The code only authorizes wake for the MAC address selected when the home PC was set up.

On the phone you carry, choose **Full app → Recovery**. Scan the Windows PC’s wake QR to use **Wake home PC**, or paste the PC’s service recovery code to use **Restore Tailscale and RustDesk**. A separate wake sender on the home network handles the request while the PC is off.

## Remove access

Use **Recovery → Remove background task** on the device where you installed it. Remove the task before uninstalling Desk to Desk. Service startup and Windows crash recovery settings stay in place and can be changed in Windows Services. Setting up service recovery again replaces the old pairing. For wake, set up a new code, then reinstall the home sender with that code. Remove old relay files when retiring a deployment.

[Wake-on-LAN and Windows shutdown](https://learn.microsoft.com/en-us/troubleshoot/windows-client/deployment/wake-on-lan-feature) · [Tailscale unattended mode](https://tailscale.com/docs/how-to/run-unattended)
