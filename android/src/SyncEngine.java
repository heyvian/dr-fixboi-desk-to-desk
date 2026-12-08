package com.drfixboi.desktodesk.wake;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.SystemClock;
import org.json.JSONArray;
import org.json.JSONObject;
import org.w3c.dom.Document;
import org.w3c.dom.Element;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Proxy;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.security.SecureRandom;
import java.util.concurrent.TimeUnit;
import javax.xml.parsers.DocumentBuilderFactory;
import javax.xml.transform.TransformerFactory;
import javax.xml.transform.dom.DOMSource;
import javax.xml.transform.stream.StreamResult;

final class SyncEngine {
    static final String PROTOCOL = "Desk to Desk sync 2";
    static final String DEVICE = "[A-Z2-7]{7}(?:-[A-Z2-7]{7}){7}";
    static final String TRANSFER = "fixboi-[0-9a-f]{24}";
    private static final SecureRandom RANDOM = new SecureRandom();
    private final Context context;
    private final File directory;
    private Process process;
    private int port;
    private String token;

    SyncEngine(Context context) {
        this.context = context.getApplicationContext();
        directory = new File(this.context.getFilesDir(), "engine");
    }

    static String key(int size) {
        byte[] bytes = new byte[size];
        RANDOM.nextBytes(bytes);
        return WakeProfile.hex(bytes);
    }

    static Network vpn(Context context) throws IOException {
        ConnectivityManager manager = context.getSystemService(ConnectivityManager.class);
        Network active = manager.getActiveNetwork();
        NetworkCapabilities caps = active == null ? null : manager.getNetworkCapabilities(active);
        if (caps == null || !caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN))
            throw new IOException("Connect Tailscale on this phone first.");
        return active;
    }

    static String address(String value) throws IOException {
        value = value.trim();
        if (!value.matches("100\\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\\.(0|[1-9][0-9]{0,2})\\.(0|[1-9][0-9]{0,2})"))
            throw new IOException("Enter the PC’s Tailscale IPv4 address.");
        String[] parts = value.split("\\.");
        if (Integer.parseInt(parts[2]) > 255 || Integer.parseInt(parts[3]) > 255)
            throw new IOException("Enter the PC’s Tailscale IPv4 address.");
        return value;
    }

    synchronized void start() throws Exception {
        Network network = vpn(context);
        if (process != null && process.isAlive()) return;
        Files.createDirectories(directory.toPath());
        File executable = new File(context.getApplicationInfo().nativeLibraryDir, "libsyncthing.so");
        if (!executable.canExecute()) throw new IOException("The Android sync engine is unavailable on this device.");
        File config = new File(directory, "config.xml");
        if (!config.exists()) {
            Process generate = command(executable, "generate", "--home", directory.getPath(),
                "--no-port-probing", "--gui-user", "DeskToDesk", "--gui-password", "-").start();
            try (java.io.OutputStream input = generate.getOutputStream()) {
                input.write((key(32) + "\n").getBytes(StandardCharsets.US_ASCII));
            }
            if (!generate.waitFor(20, TimeUnit.SECONDS) || generate.exitValue() != 0) {
                generate.destroyForcibly();
                throw new IOException("Could not initialize the Android sync engine.");
            }
        }
        try (ServerSocket local = new ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))) {
            port = local.getLocalPort();
        }
        token = key(32);
        hardenConfig(config);
        // Keep all peer traffic on the current VPN, including when Android goes off Wi-Fi.
        ConnectivityManager connectivity = context.getSystemService(ConnectivityManager.class);
        if (!network.equals(connectivity.getActiveNetwork())) throw new IOException("Tailscale is reconnecting.");
        process = command(executable, "serve", "--home", directory.getPath(), "--no-browser",
            "--no-restart", "--no-upgrade", "--log-file", "-").start();
        long deadline = SystemClock.elapsedRealtime() + 15000;
        try {
            while (process.isAlive() && SystemClock.elapsedRealtime() < deadline) {
                try {
                    if (id().matches(DEVICE)) return;
                } catch (IOException ignored) {
                    // Startup creates or upgrades the database before opening its local API.
                }
                Thread.sleep(200);
            }
            throw new IOException("The Android sync engine did not start.");
        } catch (Exception error) {
            stop();
            throw error;
        }
    }

    private ProcessBuilder command(File binary, String... arguments) {
        java.util.ArrayList<String> command = new java.util.ArrayList<>();
        command.add(binary.getPath());
        java.util.Collections.addAll(command, arguments);
        ProcessBuilder builder = new ProcessBuilder(command).redirectErrorStream(true)
            .redirectOutput(new File("/dev/null"));
        builder.environment().put("HOME", directory.getPath());
        builder.environment().put("TMPDIR", context.getCacheDir().getPath());
        return builder;
    }

    private void hardenConfig(File config) throws Exception {
        DocumentBuilderFactory builder = DocumentBuilderFactory.newInstance();
        Document document = builder.newDocumentBuilder().parse(config);
        Element gui = (Element) document.getElementsByTagName("gui").item(0);
        set(document, gui, "address", "127.0.0.1:" + port);
        set(document, gui, "apikey", token);
        Element options = (Element) document.getElementsByTagName("options").item(0);
        for (String name : new String[]{"localAnnounceEnabled", "globalAnnounceEnabled", "relaysEnabled",
                "natEnabled", "crashReportingEnabled", "startBrowser", "announceLANAddresses"})
            set(document, options, name, "false");
        set(document, options, "urAccepted", "-1");
        while (options.getElementsByTagName("listenAddress").getLength() > 0)
            options.removeChild(options.getElementsByTagName("listenAddress").item(0));
        // An outbound-only phone peers with desktop servers on the tailnet.
        set(document, options, "listenAddress", "tcp://127.0.0.1:0");
        org.w3c.dom.NodeList folders = document.getElementsByTagName("folder");
        for (int i = folders.getLength() - 1; i >= 0; i--) {
            Element folder = (Element) folders.item(i);
            if ("default".equals(folder.getAttribute("id"))) folder.getParentNode().removeChild(folder);
        }
        File temporary = new File(directory, "config.new");
        TransformerFactory.newInstance().newTransformer().transform(new DOMSource(document), new StreamResult(temporary));
        Files.move(temporary.toPath(), config.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
    }

    private static void set(Document document, Element parent, String name, String value) {
        Element child = (Element) parent.getElementsByTagName(name).item(0);
        if (child == null) {
            child = document.createElement(name);
            parent.appendChild(child);
        }
        child.setTextContent(value);
    }

    synchronized void stop() {
        if (process == null) return;
        try {
            call("system/shutdown", "POST", null);
        } catch (Exception ignored) {
            process.destroy();
        }
        try {
            if (!process.waitFor(3, TimeUnit.SECONDS)) process.destroyForcibly();
        } catch (InterruptedException interrupted) {
            process.destroyForcibly();
            Thread.currentThread().interrupt();
        }
        process = null;
    }

    String id() throws Exception { return object("system/status").getString("myID"); }

    JSONObject object(String endpoint) throws Exception {
        return new JSONObject(call(endpoint, "GET", null));
    }

    JSONArray array(String endpoint) throws Exception {
        return new JSONArray(call(endpoint, "GET", null));
    }

    synchronized String call(String endpoint, String method, JSONObject data) throws Exception {
        if (port == 0) throw new IOException("Start file sync first.");
        HttpURLConnection http = (HttpURLConnection) new URL("http://127.0.0.1:" + port + "/rest/" + endpoint)
            .openConnection(Proxy.NO_PROXY);
        http.setInstanceFollowRedirects(false);
        http.setConnectTimeout(2000);
        http.setReadTimeout(5000);
        http.setRequestProperty("X-API-Key", token);
        http.setRequestMethod(method);
        try {
            if (data != null) {
                byte[] bytes = data.toString().getBytes(StandardCharsets.UTF_8);
                http.setRequestProperty("Content-Type", "application/json");
                http.setDoOutput(true);
                http.setFixedLengthStreamingMode(bytes.length);
                try (java.io.OutputStream output = http.getOutputStream()) { output.write(bytes); }
            }
            int code = http.getResponseCode();
            if (code < 200 || code > 299) throw new IOException("Sync engine request failed (" + code + ").");
            try (InputStream stream = http.getInputStream()) { return read(stream, 8 * 1024 * 1024); }
        } finally {
            http.disconnect();
        }
    }

    String pair(String ip, String expected, String name) throws Exception {
        ip = address(ip);
        String ownId = id();
        if (!expected.matches(DEVICE) || expected.equals(ownId))
            throw new IOException("Paste the complete sync Device ID from the other computer.");
        if (!TransferStore.safe(name) || name.length() > 64)
            throw new IOException("Enter a phone name using up to 64 Windows-compatible characters.");
        Network network = vpn(context);
        try (Socket socket = network.getSocketFactory().createSocket()) {
            socket.connect(new InetSocketAddress(ip, 22279), 5000);
            socket.setSoTimeout(4000);
            JSONObject identity = exchange(socket, new JSONObject().put("action", "identify").put("protocol", PROTOCOL));
            verifyPeer(identity, expected);
        } catch (java.net.SocketException | java.net.SocketTimeoutException failure) {
            throw new IOException("The PC did not respond. In Desk to Desk Setup on the PC, enable incoming transfers.");
        }
        try (Socket socket = network.getSocketFactory().createSocket()) {
            socket.connect(new InetSocketAddress(ip, 22279), 5000);
            socket.setSoTimeout(4000);
            JSONObject identity = exchange(socket, new JSONObject().put("action", "pair").put("protocol", PROTOCOL)
                .put("device", ownId).put("name", name));
            verifyPeer(identity, expected);
            String peerName = identity.optString("name", ip);
            JSONObject device = object("config/defaults/device").put("deviceID", expected).put("name", peerName)
                .put("addresses", new JSONArray().put("tcp://" + ip + ":22000"))
                .put("autoAcceptFolders", false).put("introducer", false);
            JSONArray devices = array("config/devices");
            for (int i = 0; i < devices.length(); i++) {
                JSONObject current = devices.getJSONObject(i);
                if (expected.equals(current.optString("deviceID"))) {
                    device = current.put("name", peerName).put("addresses", device.getJSONArray("addresses"));
                    break;
                }
            }
            call("config/devices/" + expected, "PUT", device);
            return peerName;
        }
    }

    private static void verifyPeer(JSONObject identity, String expected) throws Exception {
        if (!PROTOCOL.equals(identity.optString("protocol")) || !expected.equals(identity.optString("device")))
            throw new IOException("The PC’s sync Device ID does not match. Check its address and Device ID.");
    }

    private static JSONObject exchange(Socket socket, JSONObject data) throws Exception {
        socket.getOutputStream().write((data.toString() + "\n").getBytes(StandardCharsets.UTF_8));
        try (java.io.BufferedInputStream input = new java.io.BufferedInputStream(socket.getInputStream())) {
            ByteArrayOutputStream frame = new ByteArrayOutputStream();
            while (frame.size() < 4096) {
                int entry = input.read();
                if (entry == '\n') return new JSONObject(frame.toString("UTF-8"));
                if (entry < 0) break;
                frame.write(entry);
            }
        }
        throw new IOException("The PC did not complete pairing. Check that both devices use the same Tailscale account.");
    }

    private static String read(InputStream input, int maximum) throws IOException {
        byte[] block = new byte[4096];
        ByteArrayOutputStream data = new ByteArrayOutputStream();
        int length;
        while ((length = input.read(block)) != -1) {
            if (data.size() + length > maximum) throw new IOException("The sync response was too large.");
            data.write(block, 0, length);
        }
        return data.toString("UTF-8");
    }
}
