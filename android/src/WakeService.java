package com.drfixboi.desktodesk.wake;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.IBinder;
import android.os.PowerManager;
import org.json.JSONObject;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;

public final class WakeService extends Service {
    private static final String CHANNEL = "wake_sender";
    private Thread worker;
    private PowerManager.WakeLock cpuLock;

    static SharedPreferences settings(Context context) {
        return context.getSharedPreferences("wake_sender", MODE_PRIVATE);
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        SharedPreferences settings = settings(this);
        if (!settings.getBoolean("enabled", false)) {
            stopSelf();
            return START_NOT_STICKY;
        }
        NotificationManager notices = getSystemService(NotificationManager.class);
        notices.createNotificationChannel(new NotificationChannel(CHANNEL, "Wake sender", NotificationManager.IMPORTANCE_LOW));
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class),
                                                       PendingIntent.FLAG_IMMUTABLE);
        Notification notification = new Notification.Builder(this, CHANNEL)
            .setSmallIcon(com.drfixboi.desktodesk.wake.R.drawable.desk_to_desk)
            .setContentTitle("Desk to Desk wake sender")
            .setContentText("Listening for signed wake requests on your home network.")
            .setContentIntent(open).setOngoing(true).build();
        startForeground(1, notification);
        if (worker == null) {
            PowerManager power = getSystemService(PowerManager.class);
            cpuLock = power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "DeskToDesk:WakeSender");
            cpuLock.acquire();
            worker = new Thread(this::poll, "desk-to-desk-wake");
            worker.start();
        }
        return START_STICKY;
    }

    @Override public void onDestroy() {
        if (worker != null) worker.interrupt();
        if (cpuLock != null && cpuLock.isHeld()) cpuLock.release();
        super.onDestroy();
    }

    private void poll() {
        SharedPreferences settings = settings(this);
        String previous = "";
        String reported = "";
        WakeProfile profile = null;
        while (!Thread.currentThread().isInterrupted() && settings.getBoolean("enabled", false)) {
            try {
                String code = settings.getString("code", "");
                if (!code.equals(previous) || profile == null) {
                    profile = WakeProfile.parse(code);
                    previous = code;
                    reported = "";
                }
                JSONObject job = profile.verify(profile.request());
                setStatus("Relay connected. Ready for " + profile.name + ".");
                if (job != null) reported = handle(profile, job, reported);
            } catch (Exception ignored) {
                setStatus("Relay unavailable. Check home Wi-Fi and the pairing code.");
            }
            try {
                Thread.sleep(12000);
            } catch (InterruptedException finished) {
                return;
            }
        }
    }

    private void setStatus(String text) {
        settings(this).edit().putString("status", text).putLong("checked", System.currentTimeMillis()).apply();
    }

    private String handle(WakeProfile profile, JSONObject job, String reported) throws Exception {
        if (!"request".equals(job.optString("type")) || !"wake".equals(job.optString("role"))) return reported;
        String id = job.optString("id", "");
        Object timestamp = job.opt("issued");
        if (!id.matches("[a-f0-9]{32}") || !(timestamp instanceof Integer || timestamp instanceof Long)) return reported;
        long issued = ((Number) timestamp).longValue();
        long now = System.currentTimeMillis() / 1000;
        if (issued < now - 120 || issued > now + 10 || id.equals(reported)) return reported;

        SharedPreferences settings = settings(this);
        String seenKey = "seen_" + profile.mailbox;
        JSONObject seen = new JSONObject(settings.getString(seenKey, "{}"));
        List<String> expired = new ArrayList<>();
        for (Iterator<String> ids = seen.keys(); ids.hasNext();) {
            String oldId = ids.next();
            if (seen.getJSONObject(oldId).getLong("issued") < now - 120) expired.add(oldId);
        }
        for (String oldId : expired) seen.remove(oldId);
        JSONObject known = seen.optJSONObject(id);
        if (known != null) {
            if (known.has("detail")) profile.report(id, known.getString("detail"));
            return id;
        }
        if (seen.length() >= 64 || !settings.getBoolean("enabled", false)) return reported;
        known = new JSONObject().put("issued", issued);
        seen.put(id, known);
        if (!settings.edit().putString(seenKey, seen.toString()).commit()) return reported;

        String detail = Boolean.TRUE.equals(job.opt("check"))
            ? "The Android wake sender replied over HTTPS."
            : sendLocalPacket(this, profile.packet);
        known.put("detail", detail);
        settings.edit().putString(seenKey, seen.toString()).commit();
        profile.report(id, detail);
        return id;
    }

    static String sendLocalPacket(Context context, byte[] packet) {
        ConnectivityManager networks = context.getSystemService(ConnectivityManager.class);
        for (Network network : networks.getAllNetworks()) {
            NetworkCapabilities caps = networks.getNetworkCapabilities(network);
            if (caps == null || (!caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                    && !caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET))) continue;
            try (DatagramSocket udp = new DatagramSocket()) {
                network.bindSocket(udp);
                udp.setBroadcast(true);
                udp.send(new DatagramPacket(packet, packet.length, InetAddress.getByName("255.255.255.255"), 9));
                return "Magic packet sent from Android. Check the home PC after it has had time to boot.";
            } catch (Exception ignored) {
                // Another home-network interface can still be usable.
            }
        }
        return "Android could not send a wake packet. Check that the phone is on your home Wi-Fi.";
    }
}
