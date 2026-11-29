package com.drfixboi.desktodesk.wake;

import android.util.Base64;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Locale;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import javax.net.ssl.HttpsURLConnection;

final class WakeProfile {
    final URL relay;
    final String token;
    final byte[] key;
    final String mailbox;
    final String name;
    final byte[] packet;

    private WakeProfile(URL relay, String token, byte[] key, String name, byte[] mac) throws Exception {
        this.relay = relay;
        this.token = token;
        this.key = key;
        this.mailbox = hex(MessageDigest.getInstance("SHA-256").digest(key));
        this.name = name;
        this.packet = new byte[102];
        for (int i = 0; i < 6; i++) packet[i] = (byte) 0xff;
        for (int offset = 6; offset < packet.length; offset += 6) {
            System.arraycopy(mac, 0, packet, offset, mac.length);
        }
    }

    static WakeProfile parse(String code) throws Exception {
        code = code.trim();
        if (!code.matches("DTD1\\.[A-Za-z0-9_-]{1,1995}")) throw new IllegalArgumentException();
        byte[] raw = Base64.decode(code.substring(5), Base64.URL_SAFE | Base64.NO_WRAP);
        JSONObject data = new JSONObject(new String(raw, StandardCharsets.UTF_8));
        if (!"wake".equals(data.getString("role"))) throw new IllegalArgumentException();
        URI endpoint = new URI(data.getString("relay"));
        if (!"https".equals(endpoint.getScheme()) || endpoint.getHost() == null
                || endpoint.getUserInfo() != null || endpoint.getQuery() != null
                || endpoint.getFragment() != null || endpoint.getPath().isEmpty()) {
            throw new IllegalArgumentException();
        }
        String token = data.getString("token");
        String secret = data.getString("key");
        String name = data.getString("name");
        String mac = data.getString("mac").replace(":", "").replace("-", "");
        if (!token.matches("[a-f0-9]{64}") || !secret.matches("[a-f0-9]{64}")
                || !mac.matches("[A-Fa-f0-9]{12}") || name.isEmpty() || name.length() > 100) {
            throw new IllegalArgumentException();
        }
        byte[] address = unhex(mac);
        if ((address[0] & 1) != 0 || mac.equals("000000000000")) throw new IllegalArgumentException();
        return new WakeProfile(endpoint.toURL(), token, unhex(secret), name, address);
    }

    JSONObject request() throws Exception {
        return exchange("request", null);
    }

    void report(String id, String detail) throws Exception {
        String body = new JSONObject().put("type", "result").put("id", id).put("detail", detail).toString();
        exchange("result", new JSONObject().put("body", body).put("mac", hex(signature(body))));
    }

    JSONObject verify(JSONObject envelope) throws Exception {
        if (envelope == null) return null;
        String body = envelope.optString("body", "");
        String signature = envelope.optString("mac", "");
        if (body.length() > 1400 || !signature.matches("[a-f0-9]{64}")
                || !MessageDigest.isEqual(unhex(signature), signature(body))) return null;
        return new JSONObject(body);
    }

    private JSONObject exchange(String kind, JSONObject message) throws Exception {
        JSONObject data = new JSONObject().put("token", token).put("mailbox", mailbox).put("kind", kind);
        if (message != null) data.put("message", message);
        HttpsURLConnection connection = (HttpsURLConnection) relay.openConnection();
        connection.setInstanceFollowRedirects(false);
        connection.setConnectTimeout(8000);
        connection.setReadTimeout(8000);
        connection.setRequestMethod("POST");
        connection.setRequestProperty("Content-Type", "application/json");
        connection.setDoOutput(true);
        byte[] payload = data.toString().getBytes(StandardCharsets.UTF_8);
        connection.setFixedLengthStreamingMode(payload.length);
        try {
            try (OutputStream output = connection.getOutputStream()) { output.write(payload); }
            if (connection.getResponseCode() != 200) throw new IllegalStateException();
            try (InputStream input = connection.getInputStream()) {
                ByteArrayOutputStream read = new ByteArrayOutputStream();
                byte[] buffer = new byte[1024];
                int count;
                while ((count = input.read(buffer)) != -1) {
                    if (read.size() + count > 4096) throw new IllegalStateException();
                    read.write(buffer, 0, count);
                }
                JSONObject reply = new JSONObject(read.toString("UTF-8"));
                if (!reply.optBoolean("ok")) throw new IllegalStateException();
                return reply.optJSONObject("message");
            }
        } finally {
            connection.disconnect();
        }
    }

    private byte[] signature(String body) throws Exception {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(key, "HmacSHA256"));
        return mac.doFinal(body.getBytes(StandardCharsets.UTF_8));
    }

    private static byte[] unhex(String value) {
        byte[] bytes = new byte[value.length() / 2];
        for (int i = 0; i < bytes.length; i++) {
            bytes[i] = (byte) Integer.parseInt(value.substring(i * 2, i * 2 + 2), 16);
        }
        return bytes;
    }

    private static String hex(byte[] bytes) {
        StringBuilder value = new StringBuilder(bytes.length * 2);
        for (byte entry : bytes) value.append(String.format(Locale.ROOT, "%02x", entry & 0xff));
        return value.toString();
    }
}
