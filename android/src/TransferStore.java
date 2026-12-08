package com.drfixboi.desktodesk.wake;

import android.content.ContentResolver;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.os.storage.StorageManager;
import android.os.storage.StorageVolume;
import android.provider.DocumentsContract;
import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

final class TransferStore {
    private static final String SYNC = "Desk to Desk Sync ";
    private static final String COPY = "Desk to Desk Copy ";
    private static final String OLD_SYNC = "Drive Link ";
    private static final String OLD_COPY = "VIAN Copy ";
    private final Context context;
    private final SyncEngine engine;

    TransferStore(Context context, SyncEngine engine) {
        this.context = context;
        this.engine = engine;
    }

    static File library(Context context) { return new File(context.getFilesDir(), "library"); }

    static boolean safe(String name) {
        String lower = name == null ? "" : name.toLowerCase(Locale.ROOT);
        return name != null && !name.isEmpty() && name.length() <= 255 && !name.endsWith(".") && !name.endsWith(" ")
            && !name.matches("(?is).*[<>:\"/\\\\|?*\\x00-\\x1f].*")
            && !name.matches("(?i)(CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])(?:\\..*)?")
            && !lower.startsWith(".stfolder") && !lower.startsWith(".stignore")
            && !lower.startsWith(".stversions") && !lower.startsWith(".syncthing.");
    }

    static File resolve(File root, List<String> parts) throws IOException {
        File file = root.getCanonicalFile();
        for (String name : parts) {
            if (!safe(name)) throw new IOException("This folder contains a name Windows cannot use.");
            file = new File(file, name);
        }
        if (!file.getCanonicalFile().equals(file)) throw new IOException("This transfer cannot follow file links.");
        return file;
    }

    private static final class Label {
        final boolean copy;
        final boolean single;
        final List<String> parts;

        Label(String encoded) throws Exception {
            String prefix = null;
            for (String tag : new String[]{SYNC, COPY, OLD_SYNC, OLD_COPY}) {
                if (encoded.startsWith(tag)) prefix = tag;
            }
            if (prefix == null) throw new IOException("This invitation was not sent from Desk to Desk.");
            copy = COPY.equals(prefix) || OLD_COPY.equals(prefix);
            JSONArray data = new JSONArray(encoded.substring(prefix.length()));
            if (data.length() < 4 || data.length() > 68 || !(data.get(data.length() - 1) instanceof Boolean))
                throw new IOException("This invitation has an invalid path.");
            parts = new ArrayList<>();
            for (int i = 0; i < data.length() - 1; i++) {
                String part = data.getString(i);
                if (!safe(part)) throw new IOException("This invitation has a name Windows cannot use.");
                parts.add(part);
            }
            single = data.getBoolean(data.length() - 1);
        }

        String name() { return parts.get(parts.size() - 1); }
    }

    void send(Uri uri, boolean copy, boolean single, boolean original, String device, String phone) throws Exception {
        if (!device.matches(SyncEngine.DEVICE) || !safe(phone))
            throw new IOException("Pair with the destination computer first.");
        String id = "fixboi-" + SyncEngine.key(12);
        ContentResolver resolver = context.getContentResolver();
        Uri document = single ? uri : DocumentsContract.buildDocumentUriUsingTree(uri, DocumentsContract.getTreeDocumentId(uri));
        String name = documentName(resolver, document);
        List<String> parts = new ArrayList<>();
        parts.add(phone);
        parts.add("Android files");
        if (DocumentsContract.isDocumentUri(context, document) && localDocument(document)) {
            String[] source = DocumentsContract.getDocumentId(document).split(":", 2);
            if (source.length == 2 && !source[1].isEmpty()) {
                parts.set(1, "primary".equals(source[0]) ? "Internal storage" : source[0]);
                java.util.Collections.addAll(parts, source[1].split("/"));
            }
        }
        if (parts.size() == 2) parts.add(name);
        JSONArray values = new JSONArray(parts);
        values.put(single);
        String label = (copy ? COPY : SYNC) + values;
        Label parsed = new Label(label);
        if (!parsed.name().equals(name)) throw new IOException("Choose a file or folder with a standard local path.");

        File root;
        if (original) {
            root = originalFolder(document);
            checkOverlap(root);
            register(id, label, root, device, "sendreceive");
        } else {
            root = copy ? new File(context.getFilesDir(), "outgoing/" + id)
                        : available(library(context), parts, single, false);
            Files.createDirectories(root.getParentFile().toPath());
            Files.createDirectory(root.toPath());
            try {
                if (single) copyFile(resolver, document, resolve(root, java.util.Collections.singletonList(name)));
                else copyTree(resolver, uri, document, root, 0);
                register(id, label, root, device, copy ? "sendonly" : "sendreceive");
            } catch (Exception failure) {
                removeIfUnregistered(id, root);
                throw failure;
            }
        }
    }

    private File originalFolder(Uri document) throws Exception {
        if (Build.VERSION.SDK_INT < 30 || !Environment.isExternalStorageManager() || !localDocument(document))
            throw new IOException("Enable All files access to sync an original Android or USB folder.");
        String[] source = DocumentsContract.getDocumentId(document).split(":", 2);
        if (source.length != 2 || source[1].isEmpty()) throw new IOException("Select a folder below the drive root.");
        for (StorageVolume volume : context.getSystemService(StorageManager.class).getStorageVolumes()) {
            if (!Environment.MEDIA_MOUNTED.equals(volume.getState()) || volume.getDirectory() == null) continue;
            if (!(volume.isPrimary() ? "primary".equals(source[0]) : source[0].equalsIgnoreCase(volume.getUuid()))) continue;
            File folder = resolve(volume.getDirectory(), java.util.Arrays.asList(source[1].split("/")));
            if (!folder.isDirectory() || !folder.canWrite()) break;
            return folder;
        }
        throw new IOException("Android could not access the original folder. Reconnect the drive or use a working copy.");
    }

    private static boolean localDocument(Uri uri) {
        return "com.android.externalstorage.documents".equals(uri.getAuthority());
    }

    private void checkOverlap(File root) throws Exception {
        File canonical = root.getCanonicalFile();
        JSONArray folders = engine.array("config/folders");
        for (int i = 0; i < folders.length(); i++) {
            File other = new File(folders.getJSONObject(i).getString("path")).getCanonicalFile();
            if (canonical.toPath().startsWith(other.toPath()) || other.toPath().startsWith(canonical.toPath()))
                throw new IOException("This folder overlaps an existing sync folder.");
        }
    }

    private static String documentName(ContentResolver resolver, Uri uri) throws IOException {
        try (Cursor rows = resolver.query(uri, new String[]{DocumentsContract.Document.COLUMN_DISPLAY_NAME}, null, null, null)) {
            if (rows != null && rows.moveToFirst() && safe(rows.getString(0))) return rows.getString(0);
        }
        throw new IOException("Android could not open the selection or its name is incompatible with Windows.");
    }

    private static void copyTree(ContentResolver resolver, Uri tree, Uri directory, File target, int depth) throws Exception {
        if (depth > 64 || Thread.currentThread().isInterrupted()) throw new IOException("The folder copy was stopped.");
        Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, DocumentsContract.getDocumentId(directory));
        String[] columns = {DocumentsContract.Document.COLUMN_DOCUMENT_ID, DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                            DocumentsContract.Document.COLUMN_MIME_TYPE};
        java.util.HashSet<String> names = new java.util.HashSet<>();
        try (Cursor rows = resolver.query(children, columns, null, null, null)) {
            if (rows == null) throw new IOException("Android could not read the selected folder.");
            while (rows.moveToNext()) {
                String name = rows.getString(1);
                if (!safe(name) || !names.add(name.toLowerCase(Locale.ROOT)))
                    throw new IOException("The folder contains an unsupported or duplicate Windows file name.");
                Uri entry = DocumentsContract.buildDocumentUriUsingTree(tree, rows.getString(0));
                File output = resolve(target, java.util.Collections.singletonList(name));
                if (DocumentsContract.Document.MIME_TYPE_DIR.equals(rows.getString(2))) {
                    Files.createDirectory(output.toPath());
                    copyTree(resolver, tree, entry, output, depth + 1);
                } else {
                    copyFile(resolver, entry, output);
                }
            }
        }
    }

    private static void copyFile(ContentResolver resolver, Uri uri, File target) throws IOException {
        try (InputStream input = resolver.openInputStream(uri);
                java.io.OutputStream output = Files.newOutputStream(target.toPath(), java.nio.file.StandardOpenOption.CREATE_NEW,
                    java.nio.file.StandardOpenOption.WRITE)) {
            if (input == null) throw new IOException("Android could not read one of the files.");
            byte[] buffer = new byte[128 * 1024];
            int length;
            while ((length = input.read(buffer)) != -1) {
                if (Thread.currentThread().isInterrupted()) throw new IOException("The copy was stopped.");
                output.write(buffer, 0, length);
            }
        }
    }

    private void register(String id, String label, File root, String peer, String type) throws Exception {
        checkOverlap(root);
        JSONObject folder = engine.object("config/defaults/folder")
            .put("id", id).put("label", label).put("path", root.getPath()).put("type", type)
            .put("ignorePerms", true).put("maxConflicts", -1)
            .put("fsWatcherEnabled", true).put("fsWatcherDelayS", 2).put("rescanIntervalS", 60)
            .put("devices", new JSONArray().put(new JSONObject().put("deviceID", peer)))
            .put("versioning", new JSONObject().put("type", "simple").put("params", new JSONObject().put("keep", "5")));
        engine.call("config/folders/" + id, "PUT", folder);
    }

    private static File available(File library, List<String> parts, boolean single, boolean copy) throws IOException {
        File root = resolve(library, parts);
        String name = root.getName() + (single ? copy ? " - copy" : " - sync" : "");
        File candidate = new File(root.getParentFile(), name);
        for (int i = 2; candidate.exists() && i <= 1000; i++)
            candidate = new File(root.getParentFile(), name + " (" + i + ")");
        if (candidate.exists()) throw new IOException("Too many copies of this folder already exist.");
        return candidate;
    }

    private void removeIfUnregistered(String id, File root) {
        try {
            JSONArray folders = engine.array("config/folders");
            for (int i = 0; i < folders.length(); i++) {
                if (id.equals(folders.getJSONObject(i).optString("id"))) return;
            }
            // Only clear app-owned staging or a new, isolated copy of a selected folder.
            try (java.util.stream.Stream<java.nio.file.Path> files = Files.walk(root.toPath())) {
                for (java.nio.file.Path path : (Iterable<java.nio.file.Path>) files.sorted(java.util.Comparator.reverseOrder())::iterator)
                    Files.deleteIfExists(path);
            }
        } catch (Exception ignored) {
            // Preserve the staged files when the engine may have accepted the transfer.
        }
    }

    void acceptAutomatic() throws Exception {
        JSONObject pending = invitations();
        java.util.Iterator<String> ids = pending.keys();
        while (ids.hasNext()) {
            String id = ids.next();
            if (!id.matches(SyncEngine.TRANSFER) || stopped(id)) continue;
            JSONObject senders = pending.getJSONObject(id).getJSONObject("offeredBy");
            java.util.Iterator<String> devices = senders.keys();
            while (devices.hasNext()) {
                String device = devices.next();
                String label = senders.getJSONObject(device).optString("label");
                if (device.matches(SyncEngine.DEVICE) && (label.startsWith(SYNC) || label.startsWith(COPY))) {
                    try {
                        // Only a configured Syncthing identity can offer a folder.
                        accept(id, device, label);
                        break;
                    } catch (Exception ignored) {
                        // Keep the invitation visible when its files cannot be placed in the library.
                    }
                }
            }
        }
    }

    private JSONObject invitations() throws Exception {
        return engine.object("cluster/pending/folders");
    }

    void accept(String id, String device) throws Exception {
        if (!id.matches(SyncEngine.TRANSFER) || !device.matches(SyncEngine.DEVICE)) throw new IOException("Invalid invitation.");
        String encoded = invitations().getJSONObject(id).getJSONObject("offeredBy").getJSONObject(device).getString("label");
        accept(id, device, encoded);
    }

    private void accept(String id, String device, String encoded) throws Exception {
        JSONArray existing = engine.array("config/folders");
        for (int i = 0; i < existing.length(); i++) {
            if (id.equals(existing.getJSONObject(i).optString("id"))) return;
        }
        Label label = new Label(encoded);
        File root = available(library(context), label.parts, label.single, label.copy);
        Files.createDirectories(root.getParentFile().toPath());
        Files.createDirectory(root.toPath());
        try {
            register(id, encoded, root, device, label.copy ? "receiveonly" : "sendreceive");
        } catch (Exception failure) {
            removeIfUnregistered(id, root);
            throw failure;
        }
    }

    void stop(String id) throws Exception {
        if (!id.matches(SyncEngine.TRANSFER)) throw new IOException("Invalid transfer.");
        engine.call("config/folders/" + id, "DELETE", null);
        context.getSharedPreferences("mobile", Context.MODE_PRIVATE).edit().putBoolean("stopped_" + id, true).apply();
    }

    private boolean stopped(String id) {
        return context.getSharedPreferences("mobile", Context.MODE_PRIVATE).getBoolean("stopped_" + id, false);
    }

    static final class Entry {
        final String id, name, status, source, path;
        Entry(String id, String name, String status, String source, String path) {
            this.id = id;
            this.name = name;
            this.status = status;
            this.source = source;
            this.path = path;
        }
    }

    List<Entry> entries() throws Exception {
        List<Entry> entries = new ArrayList<>();
        JSONObject pending = invitations();
        java.util.Iterator<String> ids = pending.keys();
        while (ids.hasNext()) {
            String id = ids.next();
            if (!id.matches(SyncEngine.TRANSFER) || stopped(id)) continue;
            JSONObject senders = pending.getJSONObject(id).getJSONObject("offeredBy");
            java.util.Iterator<String> devices = senders.keys();
            while (devices.hasNext()) {
                String device = devices.next();
                if (!device.matches(SyncEngine.DEVICE)) continue;
                try {
                    Label label = new Label(senders.getJSONObject(device).getString("label"));
                    entries.add(new Entry(id, label.name(), (label.copy ? "Copy" : "Two-way sync") + " from "
                        + label.parts.get(0) + " · tap to receive", device, null));
                } catch (Exception ignored) {
                    // A generic Syncthing folder is not a Desk to Desk invitation.
                }
            }
        }
        JSONArray folders = engine.array("config/folders");
        JSONObject connections = engine.object("system/connections").getJSONObject("connections");
        String local = engine.id();
        for (int i = 0; i < folders.length(); i++) {
            JSONObject folder = folders.getJSONObject(i);
            String id = folder.getString("id");
            if (!id.matches(SyncEngine.TRANSFER)) continue;
            Label label = new Label(folder.getString("label"));
            JSONObject details = engine.object("db/status?folder=" + id);
            String state = details.optString("state");
            String error = details.optString("error");
            String status = error.isEmpty() ? transferStatus(folder, details, connections, state, label, local) : error;
            entries.add(new Entry(id, label.name(), (label.copy ? "Copy · " : "Sync · ") + status, null, folder.getString("path")));
        }
        return entries;
    }

    private String transferStatus(JSONObject folder, JSONObject details, JSONObject connections, String state, Label label,
            String local) throws Exception {
        if (!"idle".equals(state)) return "syncing".equals(state) ? "Transferring" : state;
        if (label.copy && "receiveonly".equals(folder.optString("type")) && details.optLong("globalTotalItems") > 0
                && details.optLong("needTotalItems") == 0) return "Complete";
        JSONArray devices = folder.getJSONArray("devices");
        for (int i = 0; i < devices.length(); i++) {
            String device = devices.getJSONObject(i).getString("deviceID");
            if (local.equals(device)) continue;
            JSONObject connection = connections.optJSONObject(device);
            if (connection == null || !connection.optBoolean("connected")) return "Waiting for the other device";
            JSONObject completion = engine.object("db/completion?folder=" + folder.getString("id") + "&device=" + device);
            if ("notSharing".equals(completion.optString("remoteState")) || "unknown".equals(completion.optString("remoteState")))
                return "Waiting for the other device to receive";
            if (completion.optDouble("completion", 0) < 100 || details.optLong("needTotalItems") > 0)
                return "Transferring";
        }
        return label.copy ? "Complete" : "Up to date";
    }
}
