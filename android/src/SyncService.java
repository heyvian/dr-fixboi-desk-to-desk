package com.drfixboi.desktodesk.wake;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.net.Network;
import android.os.Binder;
import android.os.IBinder;
import android.os.Handler;
import android.os.Looper;

import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

public final class SyncService extends Service {
    interface Task<T> { T run(SyncEngine engine, TransferStore files) throws Exception; }
    interface Completion<T> { void finish(T result, String error); }

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final IBinder binding = new LocalBinder();
    private final ScheduledExecutorService worker = Executors.newSingleThreadScheduledExecutor();
    private SyncEngine engine;
    private TransferStore transfers;
    private Network activeNetwork;
    private volatile boolean foreground;
    private volatile boolean stopping;

    final class LocalBinder extends Binder {
        SyncService service() { return SyncService.this; }
    }

    @Override public void onCreate() {
        super.onCreate();
        engine = new SyncEngine(this);
        transfers = new TransferStore(this, engine);
        worker.scheduleWithFixedDelay(() -> {
            if (!running()) return;
            try {
                Network vpn = SyncEngine.vpn(this);
                if (activeNetwork != null && !activeNetwork.equals(vpn)) {
                    engine.stop();
                    activeNetwork = null;
                }
                if (running()) {
                    engine.start();
                    activeNetwork = vpn;
                }
            } catch (Exception failure) {
                activeNetwork = null;
                engine.stop();
                return;
            }
            try {
                if (running()) transfers.acceptAutomatic();
            } catch (Exception ignored) {
                // A failed query can be retried without disconnecting existing transfers.
            }
        }, 0, 3, TimeUnit.SECONDS);
    }

    @Override public IBinder onBind(Intent intent) { return binding; }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && "stop".equals(intent.getAction())) {
            pause();
            return START_NOT_STICKY;
        }
        stopping = false;
        NotificationManager manager = getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel("file_sync", "File transfers", NotificationManager.IMPORTANCE_LOW));
        PendingIntent open = PendingIntent.getActivity(this, 10, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(this, 11, new Intent(this, SyncService.class).setAction("stop"),
            PendingIntent.FLAG_IMMUTABLE);
        Notification notice = new Notification.Builder(this, "file_sync").setSmallIcon(R.drawable.desk_to_desk)
            .setContentTitle("Desk to Desk file transfers")
            .setContentText("Sync runs while this notification is active. Keep Tailscale connected.")
            .setContentIntent(open).setOngoing(true).addAction(new Notification.Action.Builder(null, "Pause", stop).build())
            .build();
        startForeground(2, notice);
        foreground = true;
        return START_NOT_STICKY;
    }

    @Override public void onTimeout(int startId, int type) {
        pause();
    }

    private void pause() {
        stopping = true;
        foreground = false;
        stopForeground(STOP_FOREGROUND_REMOVE);
        stopSelf();
        worker.execute(() -> {
            if (!running()) engine.stop();
        });
    }

    boolean running() { return foreground && !stopping; }

    <T> void run(Task<T> task, Completion<T> completion) {
        if (!running()) {
            completion.finish(null, "Start file transfers to continue.");
            return;
        }
        worker.execute(() -> {
            try {
                if (stopping) throw new java.io.IOException("File transfers are paused.");
                Network vpn = SyncEngine.vpn(this);
                if (activeNetwork != null && !activeNetwork.equals(vpn)) engine.stop();
                engine.start();
                activeNetwork = vpn;
                T result = task.run(engine, transfers);
                ui.post(() -> completion.finish(result, null));
            } catch (Exception failure) {
                ui.post(() -> completion.finish(null, failure.getMessage() == null
                    ? "File transfer could not complete." : failure.getMessage()));
            }
        });
    }

    @Override public void onDestroy() {
        stopping = true;
        worker.shutdownNow();
        new Thread(engine::stop, "desk-to-desk-sync-stop").start();
        super.onDestroy();
    }
}
