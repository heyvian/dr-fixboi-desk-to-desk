package com.drfixboi.desktodesk.wake;

import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.CancellationSignal;
import android.os.ParcelFileDescriptor;
import android.provider.DocumentsContract;
import android.provider.DocumentsProvider;
import android.webkit.MimeTypeMap;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.nio.file.Files;
import java.util.Arrays;
import java.util.Locale;

public final class LibraryProvider extends DocumentsProvider {
    static final String AUTHORITY = "com.drfixboi.desktodesk.wake.files";
    static final String ROOT = "library";
    private static final String[] ROOT_FIELDS = {
        DocumentsContract.Root.COLUMN_ROOT_ID, DocumentsContract.Root.COLUMN_DOCUMENT_ID,
        DocumentsContract.Root.COLUMN_TITLE, DocumentsContract.Root.COLUMN_FLAGS, DocumentsContract.Root.COLUMN_ICON
    };
    private static final String[] DOCUMENT_FIELDS = {
        DocumentsContract.Document.COLUMN_DOCUMENT_ID, DocumentsContract.Document.COLUMN_DISPLAY_NAME,
        DocumentsContract.Document.COLUMN_MIME_TYPE, DocumentsContract.Document.COLUMN_FLAGS,
        DocumentsContract.Document.COLUMN_SIZE, DocumentsContract.Document.COLUMN_LAST_MODIFIED
    };

    @Override public boolean onCreate() { return true; }

    private File root() throws IOException {
        File folder = TransferStore.library(getContext()).getCanonicalFile();
        Files.createDirectories(folder.toPath());
        return folder;
    }

    private File get(String id) throws FileNotFoundException {
        try {
            File root = root();
            if (ROOT.equals(id)) return root;
            if (!id.startsWith(ROOT + "/")) throw new IOException();
            File file = TransferStore.resolve(root, Arrays.asList(id.substring(ROOT.length() + 1).split("/", -1)));
            if (!file.exists()) throw new IOException();
            return file;
        } catch (IOException error) {
            throw new FileNotFoundException("That file is outside the Desk to Desk library or is unavailable.");
        }
    }

    private String id(File file) throws FileNotFoundException {
        try {
            File root = root();
            File canonical = file.getCanonicalFile();
            if (!canonical.equals(file) || !canonical.toPath().startsWith(root.toPath())) throw new IOException();
            return root.equals(file) ? ROOT : ROOT + "/" + root.toPath().relativize(canonical.toPath()).toString();
        } catch (IOException error) {
            throw new FileNotFoundException("That file is outside the Desk to Desk library.");
        }
    }

    @Override public Cursor queryRoots(String[] projection) {
        MatrixCursor roots = new MatrixCursor(projection == null ? ROOT_FIELDS : projection);
        roots.newRow().add(DocumentsContract.Root.COLUMN_ROOT_ID, ROOT)
            .add(DocumentsContract.Root.COLUMN_DOCUMENT_ID, ROOT).add(DocumentsContract.Root.COLUMN_TITLE, "Desk to Desk")
            .add(DocumentsContract.Root.COLUMN_ICON, R.drawable.desk_to_desk)
            .add(DocumentsContract.Root.COLUMN_FLAGS, DocumentsContract.Root.FLAG_LOCAL_ONLY | DocumentsContract.Root.FLAG_SUPPORTS_CREATE);
        return roots;
    }

    @Override public Cursor queryDocument(String documentId, String[] projection) throws FileNotFoundException {
        MatrixCursor results = new MatrixCursor(projection == null ? DOCUMENT_FIELDS : projection);
        add(results, get(documentId));
        return results;
    }

    @Override public Cursor queryChildDocuments(String parentDocumentId, String[] projection, String sortOrder)
            throws FileNotFoundException {
        MatrixCursor results = new MatrixCursor(projection == null ? DOCUMENT_FIELDS : projection);
        File[] children = get(parentDocumentId).listFiles();
        if (children == null) throw new FileNotFoundException("Could not list this folder.");
        Arrays.sort(children, java.util.Comparator.comparing(File::getName, String.CASE_INSENSITIVE_ORDER));
        for (File child : children) {
            if (TransferStore.safe(child.getName()) && !Files.isSymbolicLink(child.toPath())) add(results, child);
        }
        results.setNotificationUri(getContext().getContentResolver(),
            DocumentsContract.buildChildDocumentsUri(AUTHORITY, parentDocumentId));
        return results;
    }

    @Override public boolean isChildDocument(String parent, String document) {
        try {
            File root = get(parent);
            File child = get(document);
            return !root.equals(child) && child.toPath().startsWith(root.toPath());
        } catch (FileNotFoundException error) {
            return false;
        }
    }

    private void add(MatrixCursor cursor, File file) throws FileNotFoundException {
        String id = id(file);
        String mime = DocumentsContract.Document.MIME_TYPE_DIR;
        int flags = file.isDirectory() ? DocumentsContract.Document.FLAG_DIR_SUPPORTS_CREATE
                                      : DocumentsContract.Document.FLAG_SUPPORTS_WRITE;
        if (!file.isDirectory()) {
            String name = file.getName();
            int dot = name.lastIndexOf('.');
            mime = dot < 0 ? null : MimeTypeMap.getSingleton().getMimeTypeFromExtension(name.substring(dot + 1).toLowerCase(Locale.ROOT));
            if (mime == null) mime = "application/octet-stream";
        }
        cursor.newRow().add(DocumentsContract.Document.COLUMN_DOCUMENT_ID, id)
            .add(DocumentsContract.Document.COLUMN_DISPLAY_NAME, ROOT.equals(id) ? "Desk to Desk" : file.getName())
            .add(DocumentsContract.Document.COLUMN_MIME_TYPE, mime)
            .add(DocumentsContract.Document.COLUMN_FLAGS, flags)
            .add(DocumentsContract.Document.COLUMN_SIZE, file.isDirectory() ? null : file.length())
            .add(DocumentsContract.Document.COLUMN_LAST_MODIFIED, file.lastModified());
    }

    @Override public ParcelFileDescriptor openDocument(String documentId, String mode, CancellationSignal stop)
            throws FileNotFoundException {
        if (stop != null) stop.throwIfCanceled();
        File file = get(documentId);
        if (!file.isFile()) throw new FileNotFoundException("Select a file.");
        return ParcelFileDescriptor.open(file, ParcelFileDescriptor.parseMode(mode));
    }

    @Override public String createDocument(String parentDocumentId, String mime, String name) throws FileNotFoundException {
        if (!TransferStore.safe(name)) throw new FileNotFoundException("Choose a Windows-compatible filename.");
        try {
            File parent = get(parentDocumentId);
            File file = TransferStore.resolve(parent, java.util.Collections.singletonList(name));
            if (DocumentsContract.Document.MIME_TYPE_DIR.equals(mime)) Files.createDirectory(file.toPath());
            else Files.createFile(file.toPath());
            Uri children = DocumentsContract.buildChildDocumentsUri(AUTHORITY, parentDocumentId);
            getContext().getContentResolver().notifyChange(children, null);
            return id(file);
        } catch (IOException error) {
            throw new FileNotFoundException("Could not create the file. Check whether the name is already in use.");
        }
    }
}
