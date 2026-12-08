package com.drfixboi.desktodesk.wake;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

public final class MainActivity extends Activity {
    private EditText code;
    private TextView status;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Runnable refresh = new Runnable() {
        @Override public void run() {
            SharedPreferences settings = WakeService.settings(MainActivity.this);
            if (!settings.getBoolean("enabled", false)) {
                status.setText("Wake sender stopped.");
            } else if (System.currentTimeMillis() - settings.getLong("checked", 0) < 45000) {
                status.setText(settings.getString("status", "Checking connection…"));
            } else {
                status.setText("Waiting for the wake sender. Tap Start if the phone restarted.");
            }
            ui.postDelayed(this, 2000);
        }
    };

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        SharedPreferences settings = WakeService.settings(this);
        if (settings.getBoolean("enabled", false) || "sender".equals(settings.getString("mode", ""))) {
            showSender();
        } else if ("full".equals(settings.getString("mode", ""))) {
            openFull();
        } else {
            LinearLayout content = screen();
            content.addView(text("Desk to Desk", 29));
            content.addView(text("Choose how you use this phone. You can switch modes later.", 17));
            Button full = new Button(this);
            full.setText("Full app · Connect, copy, and sync");
            full.setOnClickListener(v -> openFull());
            content.addView(full);
            Button sender = new Button(this);
            sender.setText("Wake sender · Leave this phone at home");
            sender.setOnClickListener(v -> showSender());
            content.addView(sender);
        }
    }

    private void openFull() {
        WakeService.settings(this).edit().putString("mode", "full").putBoolean("enabled", false).apply();
        stopService(new Intent(this, WakeService.class));
        startActivity(new Intent(this, FullActivity.class));
        finish();
    }

    private LinearLayout screen() {
        ScrollView scroll = new ScrollView(this);
        LinearLayout content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(dp(24), dp(28), dp(24), dp(24));
        if (Build.VERSION.SDK_INT >= 35) {
            content.setOnApplyWindowInsetsListener((view, insets) -> {
                android.graphics.Insets bars = insets.getInsets(android.view.WindowInsets.Type.systemBars());
                view.setPadding(dp(24) + bars.left, dp(28) + bars.top, dp(24) + bars.right, dp(24) + bars.bottom);
                return insets;
            });
        }
        scroll.addView(content);
        setContentView(scroll);
        return content;
    }

    private void showSender() {
        WakeService.settings(this).edit().putString("mode", "sender").apply();
        stopService(new Intent(this, SyncService.class));
        LinearLayout content = screen();
        TextView title = text("Desk to Desk\nWake Sender", 29);
        content.addView(title);
        content.addView(text("Scan the QR from Desk to Desk on your home PC, or paste its wake setup code.", 17));
        Button scan = new Button(this);
        scan.setText("Scan QR code");
        scan.setOnClickListener(v -> scanCode());
        content.addView(scan);
        code = new EditText(this);
        code.setHint("Paste wake setup code");
        code.setSingleLine();
        code.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        code.setImportantForAutofill(EditText.IMPORTANT_FOR_AUTOFILL_NO);
        code.setSaveEnabled(false);
        content.addView(code, new ViewGroup.LayoutParams(-1, -2));

        Button start = new Button(this);
        start.setText("Start wake sender");
        start.setOnClickListener(v -> startSender());
        content.addView(start);
        Button stop = new Button(this);
        stop.setText("Stop");
        stop.setOnClickListener(v -> {
            WakeService.settings(this).edit().putBoolean("enabled", false).apply();
            stopService(new Intent(this, WakeService.class));
            status.setText("Wake sender stopped.");
        });
        content.addView(stop);
        status = text("", 17);
        content.addView(status);
        content.addView(text("Leave this phone plugged in on your home Wi-Fi. The sender can run with the screen off.", 16));
        Button full = new Button(this);
        full.setText("Switch to Full app");
        full.setOnClickListener(v -> new android.app.AlertDialog.Builder(this)
            .setMessage("Switching stops this phone from sending wake packets at home.")
            .setPositiveButton("Switch mode", (dialog, item) -> openFull()).setNegativeButton("Cancel", null).show());
        content.addView(full);
        ui.removeCallbacks(refresh);
        refresh.run();
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }

    private TextView text(String value, int size) {
        TextView widget = new TextView(this);
        widget.setText(value);
        widget.setTextColor(0xff26183c);
        widget.setTextSize(size);
        widget.setPadding(0, dp(6), 0, dp(10));
        return widget;
    }

    private void scanCode() {
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            startActivityForResult(new Intent(this, ScannerActivity.class), 1);
        } else {
            requestPermissions(new String[]{Manifest.permission.CAMERA}, 2);
        }
    }

    @Override public void onRequestPermissionsResult(int request, String[] names, int[] results) {
        super.onRequestPermissionsResult(request, names, results);
        if (request == 2 && results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) scanCode();
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == 1 && result == RESULT_OK && data != null) code.setText(data.getStringExtra("code"));
    }

    private void startSender() {
        SharedPreferences settings = WakeService.settings(this);
        String pairing = code.getText().toString().trim();
        if (pairing.isEmpty()) pairing = settings.getString("code", "");
        try {
            WakeProfile.parse(pairing);
        } catch (Exception error) {
            new android.app.AlertDialog.Builder(this).setMessage("Scan or paste a Wake-on-LAN code with an HTTPS relay.")
                .setPositiveButton("OK", null).show();
            return;
        }
        settings.edit().putString("code", pairing).putBoolean("enabled", true)
            .putString("status", "Checking connection…").putLong("checked", System.currentTimeMillis()).apply();
        code.setText("");
        startForegroundService(new Intent(this, WakeService.class));
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 3);
        }
    }

    @Override protected void onStart() {
        super.onStart();
        if (status != null) {
            ui.removeCallbacks(refresh);
            refresh.run();
        }
    }

    @Override protected void onStop() {
        ui.removeCallbacks(refresh);
        super.onStop();
    }
}
