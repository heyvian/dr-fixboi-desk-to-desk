package com.drfixboi.desktodesk.wake;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.DocumentsContract;
import android.provider.Settings;
import android.text.InputType;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.File;
import java.io.IOException;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class FullActivity extends Activity {
    private static final int COPY_FILE = 10, COPY_FOLDER = 11, SYNC_FOLDER = 12, SYNC_ORIGINAL = 13, SCAN_RECOVERY = 14;
    private static final String RUSTDESK = "com.carriez.flutter_hbb", TAILSCALE = "com.tailscale.ipn";
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService recovery = Executors.newSingleThreadExecutor();
    private SharedPreferences settings;
    private SyncService service;
    private boolean bound, busy;
    private LinearLayout content, listing;
    private TextView status;
    private EditText address, pinnedId, displayName;

    private final ServiceConnection binding = new ServiceConnection() {
        @Override public void onServiceConnected(ComponentName name, IBinder binder) {
            service = ((SyncService.LocalBinder) binder).service();
            refresh();
        }
        @Override public void onServiceDisconnected(ComponentName name) { service = null; }
    };
    private final Runnable poll = new Runnable() {
        @Override public void run() {
            if (!busy && service != null && service.running()) refresh();
            ui.postDelayed(this, 5000);
        }
    };

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        settings = getSharedPreferences("mobile", MODE_PRIVATE);
        ScrollView scroll = new ScrollView(this);
        content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(dp(20), dp(18), dp(20), dp(24));
        if (Build.VERSION.SDK_INT >= 35) content.setOnApplyWindowInsetsListener((view, insets) -> {
            android.graphics.Insets bars = insets.getInsets(android.view.WindowInsets.Type.systemBars());
            view.setPadding(dp(20) + bars.left, dp(18) + bars.top, dp(20) + bars.right, dp(24) + bars.bottom);
            return insets;
        });
        scroll.addView(content);
        setContentView(scroll);

        heading("Desk to Desk", 29);
        button(content, "Switch to Wake sender", this::switchMode);
        address = field("Computer’s Tailscale IPv4 address", settings.getString("address", ""));
        LinearLayout outer = content;
        LinearLayout navigation = new LinearLayout(this);
        outer.addView(navigation);
        LinearLayout[] pages = new LinearLayout[4];
        Button[] tabs = new Button[4];
        String[] titles = {"Desktop", "Files", "Live", "Recovery"};
        for (int i = 0; i < pages.length; i++) {
            pages[i] = new LinearLayout(this);
            pages[i].setOrientation(LinearLayout.VERTICAL);
            outer.addView(pages[i]);
            tabs[i] = new Button(this);
            tabs[i].setAllCaps(false);
            tabs[i].setText(titles[i]);
            tabs[i].setTextSize(13);
            tabs[i].setPadding(0, 0, 0, 0);
            navigation.addView(tabs[i], new LinearLayout.LayoutParams(0, -2, 1));
            final int selected = i;
            tabs[i].setOnClickListener(view -> {
                settings.edit().putInt("page", selected).apply();
                showPage(pages, tabs, selected);
            });
        }

        content = pages[0];
        note("Connect Tailscale on both devices. On Windows, select this phone in Setup and choose Configure this PC as host.");
        button(content, "Open Tailscale", () -> openApp(TAILSCALE, "https://tailscale.com/download/android"));
        button(content, "Connect with RustDesk", this::connect);
        button(content, "Get RustDesk", () -> openApp(RUSTDESK, "https://rustdesk.com/download"));

        content = pages[1];
        note("Copy sends a snapshot. Two-way sync keeps a working folder on both devices up to date.");
        button(content, "Start file transfers", this::startTransfers);
        button(content, "Pause file transfers", () -> {
            if (service != null && service.running()) {
                startService(new Intent(this, SyncService.class).setAction("stop"));
                status.setText("File transfers paused.");
            }
        });
        note("For a new computer, enable incoming transfers on it. Copy its Device ID from Transfers → Paired PCs.");
        pinnedId = field("Computer’s sync Device ID", settings.getString("device", ""));
        displayName = field("Phone display name", settings.getString("phone", safePhoneName()));
        button(content, "Pair for file transfers", this::pair);
        button(content, "Copy this phone’s sync Device ID", this::copyId);
        button(content, "Copy a file to this computer", () -> pick(COPY_FILE));
        button(content, "Copy a folder to this computer", () -> pick(COPY_FOLDER));
        button(content, "Sync a folder as a working copy", () -> pick(SYNC_FOLDER));
        if (Build.VERSION.SDK_INT >= 30) button(content, "Sync an original Android or USB folder", this::chooseOriginal);
        button(content, "Open working files", () -> openLibrary(null));
        button(content, "Refresh transfers", this::refresh);
        status = label("Start file transfers to check for copies and syncs.", 16);
        content.addView(status);
        listing = new LinearLayout(this);
        listing.setOrientation(LinearLayout.VERTICAL);
        content.addView(listing);
        content = pages[2];
        note("Open a Windows live folder in an Android file manager that supports encrypted SMB 3.");
        button(content, "Open a live folder", this::live);
        content = pages[3];
        note("Pair with the wake QR or either recovery code from your home computer.");
        button(content, "Scan a recovery QR code", this::scan);
        button(content, "Paste a recovery code", this::pasteRecovery);
        button(content, "Wake home PC", () -> sendRecovery("wake", false));
        button(content, "Wake on home network", () -> sendRecovery("wake", true));
        button(content, "Restore Tailscale and RustDesk", () -> sendRecovery("services", false));
        showPage(pages, tabs, Math.max(0, Math.min(pages.length - 1, settings.getInt("page", 0))));
    }

    private void showPage(LinearLayout[] pages, Button[] tabs, int selected) {
        for (int i = 0; i < pages.length; i++) {
            pages[i].setVisibility(i == selected ? android.view.View.VISIBLE : android.view.View.GONE);
            tabs[i].setEnabled(i != selected);
        }
    }

    @Override protected void onStart() {
        super.onStart();
        bound = bindService(new Intent(this, SyncService.class), binding, Context.BIND_AUTO_CREATE);
        ui.postDelayed(poll, 1000);
    }

    @Override protected void onStop() {
        ui.removeCallbacks(poll);
        if (bound) unbindService(binding);
        bound = false;
        service = null;
        super.onStop();
    }

    @Override protected void onDestroy() {
        recovery.shutdownNow();
        super.onDestroy();
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }

    private TextView label(String value, int size) {
        TextView view = new TextView(this);
        view.setText(value);
        view.setTextColor(0xff26183c);
        view.setTextSize(size);
        view.setPadding(0, dp(6), 0, dp(7));
        return view;
    }

    private void heading(String text, int size) {
        TextView view = label(text, size);
        view.setTypeface(null, android.graphics.Typeface.BOLD);
        if (Build.VERSION.SDK_INT >= 28) view.setAccessibilityHeading(true);
        content.addView(view);
    }

    private void note(String text) { content.addView(label(text, 16)); }

    private void button(LinearLayout holder, String title, Runnable click) {
        Button button = new Button(this);
        button.setText(title);
        button.setAllCaps(false);
        button.setOnClickListener(v -> click.run());
        holder.addView(button, new LinearLayout.LayoutParams(-1, -2));
    }

    private EditText field(String prompt, String value) {
        content.addView(label(prompt, 15));
        EditText input = new EditText(this);
        input.setSingleLine();
        input.setText(value);
        input.setContentDescription(prompt);
        if (prompt.contains("IPv4")) input.setInputType(InputType.TYPE_CLASS_PHONE);
        content.addView(input, new LinearLayout.LayoutParams(-1, -2));
        return input;
    }

    private String safePhoneName() {
        return TransferStore.safe(Build.MODEL) && Build.MODEL.length() <= 64 ? Build.MODEL : "Android phone";
    }

    private void switchMode() {
        new AlertDialog.Builder(this).setMessage("Switching pauses phone file transfers. The wake sender can keep running at home.")
            .setPositiveButton("Switch mode", (dialog, option) -> {
                if (service != null && service.running()) startService(new Intent(this, SyncService.class).setAction("stop"));
                WakeService.settings(this).edit().putString("mode", "sender").apply();
                startActivity(new Intent(this, MainActivity.class));
                finish();
            }).setNegativeButton("Cancel", null).show();
    }

    private String host() throws IOException {
        String host = SyncEngine.address(address.getText().toString());
        settings.edit().putString("address", host).apply();
        return host;
    }

    private void openApp(String pkg, String download) {
        Intent launch = getPackageManager().getLaunchIntentForPackage(pkg);
        if (launch != null) startActivity(launch);
        else openExternal(new Intent(Intent.ACTION_VIEW, Uri.parse(download)), "Open the project website to install this app.");
    }

    private void connect() {
        try {
            SyncEngine.vpn(this);
            String target = host() + ":21118";
            Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse("rustdesk://connection/new/" + target)).setPackage(RUSTDESK);
            openExternal(intent, "Install or update RustDesk for Android, then connect again.");
        } catch (Exception failure) { message(failure.getMessage()); }
    }

    private void openExternal(Intent intent, String failure) {
        try { startActivity(intent); }
        catch (ActivityNotFoundException missing) { message(failure); }
    }

    private void startTransfers() {
        try {
            SyncEngine.vpn(this);
            startForegroundService(new Intent(this, SyncService.class));
            status.setText("Starting file transfers…");
            ui.postDelayed(() -> {
                if (!isDestroyed() && service != null && service.running()) refresh();
            }, 600);
            if (Build.VERSION.SDK_INT >= 33
                    && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
                requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 30);
        } catch (Exception failure) { message(failure.getMessage()); }
    }

    private <T> void run(String doing, SyncService.Task<T> task, SyncService.Completion<T> done) {
        if (busy) return;
        if (service == null || !service.running()) {
            status.setText("Tap Start file transfers first.");
            return;
        }
        busy = true;
        if (doing != null) status.setText(doing);
        service.run(task, (result, error) -> {
            busy = false;
            if (isDestroyed()) return;
            if (error != null) status.setText(error);
            else done.finish(result, null);
        });
    }

    private void pair() {
        try {
            String ip = host();
            String device = pinnedId.getText().toString().trim().toUpperCase(Locale.ROOT);
            String phone = displayName.getText().toString().trim();
            run("Pairing over Tailscale…", (engine, files) -> engine.pair(ip, device, phone), (name, error) -> {
                settings.edit().putString("device", device).putString("phone", phone).putString("paired_" + ip, device).apply();
                status.setText("Paired with " + name + ". You can now send copies or sync folders.");
                refresh();
            });
        } catch (Exception failure) { message(failure.getMessage()); }
    }

    private void copyId() {
        run("Reading this phone’s Device ID…", (engine, files) -> engine.id(), (id, error) -> {
            getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("Desk to Desk Device ID", id));
            status.setText("Phone Device ID copied.");
        });
    }

    private void chooseOriginal() {
        if (Build.VERSION.SDK_INT >= 30 && !Environment.isExternalStorageManager()) {
            new AlertDialog.Builder(this).setMessage("Android requires All files access for continuous sync of an existing Android or USB folder. Desk to Desk syncs the folder you choose. Working copies are available with the standard file picker.")
                .setPositiveButton("Open Android settings", (dialog, option) -> openExternal(
                    new Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, Uri.parse("package:" + getPackageName())),
                    "Allow All files access in Android Settings to sync an original folder."))
                .setNegativeButton("Cancel", null).show();
            return;
        }
        pick(SYNC_ORIGINAL);
    }

    private void pick(int request) {
        try {
            if (settings.getString("paired_" + host(), "").isEmpty()) {
                message("Pair with this computer before sending files.");
                return;
            }
            if (service == null || !service.running()) {
                message("Tap Start file transfers first.");
                return;
            }
            Intent picker = request == COPY_FILE
                ? new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*").addCategory(Intent.CATEGORY_OPENABLE)
                : new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
            startActivityForResult(picker, request);
        } catch (Exception failure) { message(failure.getMessage()); }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (result != RESULT_OK || data == null) return;
        if (request == SCAN_RECOVERY) {
            storeRecovery(data.getStringExtra("code"));
        } else if (request == 40 && data.getData() != null) {
            showFileActions(data.getData());
        } else if (request >= COPY_FILE && request <= SYNC_ORIGINAL && data.getData() != null) {
            Uri selected = data.getData();
            boolean copy = request == COPY_FILE || request == COPY_FOLDER;
            try {
                String device = settings.getString("paired_" + host(), "");
                String phone = settings.getString("phone", safePhoneName());
                new AlertDialog.Builder(this).setTitle(copy ? "Send a one-time copy?" : "Start two-way folder sync?")
                    .setMessage(copy ? "This sends a snapshot to " + host() + "." : request == SYNC_ORIGINAL
                        ? "Changes and deletions from either device will apply to the original folder."
                        : "Desk to Desk will copy this folder into its Android library. Make future edits in the new working folder.")
                    .setPositiveButton(copy ? "Send copy" : "Start sync", (dialog, option) -> run("Preparing transfer…",
                        (engine, files) -> { files.send(selected, copy, request == COPY_FILE, request == SYNC_ORIGINAL, device, phone); return null; },
                        (response, error) -> refresh())).setNegativeButton("Cancel", null).show();
            } catch (Exception failure) { message(failure.getMessage()); }
        }
    }

    private void refresh() {
        if (service == null || !service.running()) return;
        run(null, (engine, files) -> files.entries(), (entries, error) -> showTransfers(entries));
    }

    private void showTransfers(List<TransferStore.Entry> entries) {
        status.setText(entries.isEmpty() ? "Ready. Send a file or folder, or start a transfer from the computer." : "File transfers");
        listing.removeAllViews();
        for (TransferStore.Entry entry : entries)
            button(listing, entry.name + "\n" + entry.status, () -> transferDetails(entry));
    }

    private void transferDetails(TransferStore.Entry entry) {
        AlertDialog.Builder dialog = new AlertDialog.Builder(this).setTitle(entry.name).setNegativeButton("Close", null);
        if (entry.source != null) {
            dialog.setMessage(entry.status).setPositiveButton("Receive", (window, option) ->
                run("Preparing local working folder…", (engine, files) -> { files.accept(entry.id, entry.source); return null; },
                    (result, error) -> refresh())).show();
        } else {
            dialog.setMessage(entry.status + "\n\n" + displayPath(entry.path))
                .setNeutralButton("Open working files", (window, option) -> openLibrary(entry.path))
                .setPositiveButton("Stop transfer", (window, option) -> new AlertDialog.Builder(this)
                    .setMessage("Stop this transfer and keep its local files?")
                    .setPositiveButton("Stop", (confirm, selection) -> run("Stopping transfer…",
                        (engine, files) -> { files.stop(entry.id); return null; }, (result, error) -> refresh()))
                    .setNegativeButton("Cancel", null).show()).show();
        }
    }

    private String displayPath(String path) {
        File root = TransferStore.library(this);
        String prefix = root.getPath() + "/";
        return path.startsWith(prefix) ? "Desk to Desk / " + path.substring(prefix.length()) : path;
    }

    private void openLibrary(String path) {
        Uri initial = DocumentsContract.buildRootUri(LibraryProvider.AUTHORITY, LibraryProvider.ROOT);
        File root = TransferStore.library(this);
        if (path != null && path.startsWith(root.getPath() + "/")) {
            String doc = LibraryProvider.ROOT + path.substring(root.getPath().length());
            initial = DocumentsContract.buildDocumentUri(LibraryProvider.AUTHORITY, doc);
        }
        Intent open = new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*").addCategory(Intent.CATEGORY_OPENABLE);
        open.putExtra(DocumentsContract.EXTRA_INITIAL_URI, initial);
        startActivityForResult(open, 40);
    }

    private void showFileActions(Uri file) {
        String type = getContentResolver().getType(file);
        if (type == null) type = "application/octet-stream";
        Intent open = new Intent(Intent.ACTION_VIEW).setDataAndType(file, type)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        Intent edit = new Intent(Intent.ACTION_EDIT).setDataAndType(file, type)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
        new AlertDialog.Builder(this).setTitle("Open working file")
            .setPositiveButton("Open", (window, option) -> openExternal(open, "No installed app can open this file."))
            .setNeutralButton("Edit", (window, option) -> openExternal(edit, "No installed app supports editing this file in place."))
            .setNegativeButton("Cancel", null).show();
    }

    private void live() {
        EditText input = new EditText(this);
        input.setSingleLine();
        input.setHint("smb://100.x.x.x/Folder");
        new AlertDialog.Builder(this).setTitle("Open a Windows live folder").setView(input)
            .setPositiveButton("Open", (dialog, which) -> {
                try {
                    SyncEngine.vpn(this);
                    String value = input.getText().toString().trim();
                    Uri uri;
                    if (value.startsWith("\\\\")) {
                        String[] parts = value.substring(2).split("\\\\", -1);
                        if (parts.length != 2 || !TransferStore.safe(parts[1])) throw new IOException("Enter the share address copied from Desk to Desk.");
                        uri = new Uri.Builder().scheme("smb").authority(SyncEngine.address(parts[0])).appendPath(parts[1]).build();
                    } else {
                        Uri supplied = Uri.parse(value);
                        List<String> paths = supplied.getPathSegments();
                        if (!"smb".equals(supplied.getScheme()) || supplied.getUserInfo() != null || supplied.getPort() != -1
                                || supplied.getQuery() != null || supplied.getFragment() != null || paths.size() != 1
                                || !TransferStore.safe(paths.get(0))) throw new IOException("Enter a Tailscale SMB share address.");
                        uri = new Uri.Builder().scheme("smb").authority(SyncEngine.address(supplied.getHost()))
                            .appendPath(paths.get(0)).build();
                    }
                    Intent share = new Intent(Intent.ACTION_VIEW, uri);
                    if (share.resolveActivity(getPackageManager()) == null)
                        throw new IOException("Install an Android file manager that accepts SMB links and supports encrypted SMB 3.");
                    openExternal(Intent.createChooser(share, "Open with an SMB 3 file manager"), "Could not open this share.");
                } catch (Exception failure) { message(failure.getMessage()); }
            }).setNegativeButton("Cancel", null).show();
    }

    private void scan() {
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED)
            startActivityForResult(new Intent(this, ScannerActivity.class), SCAN_RECOVERY);
        else requestPermissions(new String[]{Manifest.permission.CAMERA}, 31);
    }

    @Override public void onRequestPermissionsResult(int request, String[] names, int[] results) {
        super.onRequestPermissionsResult(request, names, results);
        if (request == 31 && results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) scan();
    }

    private void pasteRecovery() {
        EditText input = new EditText(this);
        input.setSingleLine();
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        input.setImportantForAutofill(EditText.IMPORTANT_FOR_AUTOFILL_NO);
        input.setSaveEnabled(false);
        new AlertDialog.Builder(this).setTitle("Paste the recovery code from the home PC").setView(input)
            .setPositiveButton("Pair", (dialog, option) -> storeRecovery(input.getText().toString()))
            .setNegativeButton("Cancel", null).show();
    }

    private void storeRecovery(String code) {
        try {
            if (code == null) return;
            WakeProfile profile = WakeProfile.decode(code);
            settings.edit().putString("recovery_" + profile.role, code.trim()).apply();
            message("Paired with " + profile.name + " for " + ("wake".equals(profile.role) ? "Wake-on-LAN." : "service recovery."));
        } catch (Exception failure) { message("Use the wake or service recovery code from Desk to Desk on Windows."); }
    }

    private void sendRecovery(String role, boolean local) {
        String code = settings.getString("recovery_" + role, "");
        if (code.isEmpty()) {
            message("Pair with the " + ("wake".equals(role) ? "wake" : "service recovery") + " code from your home PC first.");
            return;
        }
        AlertDialog pending = new AlertDialog.Builder(this).setMessage("Sending request…").setCancelable(false).create();
        pending.show();
        recovery.execute(() -> {
            String result;
            try {
                WakeProfile profile = WakeProfile.decode(code);
                result = local ? WakeService.sendLocalPacket(this, profile.packet) : profile.submit();
            } catch (Exception failure) {
                result = failure instanceof IllegalStateException && failure.getMessage() != null
                    ? failure.getMessage() : "Could not reach the recovery relay. Check the connection and pairing code.";
            }
            String detail = result;
            ui.post(() -> {
                if (!isDestroyed()) { pending.dismiss(); message(detail); }
            });
        });
    }

    private void message(String text) {
        new AlertDialog.Builder(this).setMessage(text == null ? "The request could not be completed." : text)
            .setPositiveButton("OK", null).show();
    }
}
