package com.drfixboi.desktodesk.wake;

import android.app.Activity;
import android.content.Intent;
import android.hardware.Camera;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.WindowManager;
import android.widget.Toast;

import com.google.zxing.BinaryBitmap;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.Result;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;

import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

@SuppressWarnings("deprecation")
public final class ScannerActivity extends Activity implements SurfaceHolder.Callback {
    private Camera camera;
    private final ExecutorService decoding = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        SurfaceView preview = new SurfaceView(this);
        preview.getHolder().addCallback(this);
        setContentView(preview);
        Toast.makeText(this, "Point the camera at the Desk to Desk pairing QR code.", Toast.LENGTH_LONG).show();
    }

    @Override public void surfaceCreated(SurfaceHolder holder) {
        try {
            camera = Camera.open();
            Camera.Parameters settings = camera.getParameters();
            List<String> focus = settings.getSupportedFocusModes();
            if (focus != null && focus.contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE)) {
                settings.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
                camera.setParameters(settings);
            }
            camera.setDisplayOrientation(90);
            camera.setPreviewDisplay(holder);
            camera.startPreview();
            capture();
        } catch (Exception error) {
            Toast.makeText(this, "Camera unavailable. You can paste the setup code instead.", Toast.LENGTH_LONG).show();
            finish();
        }
    }

    private void capture() {
        if (camera == null) return;
        Camera.Size size = camera.getParameters().getPreviewSize();
        camera.setOneShotPreviewCallback((data, source) -> {
            if (data == null || decoding.isShutdown()) return;
            decoding.execute(() -> {
                String code = decode(data, size.width, size.height);
                main.post(() -> {
                    if (camera == null || isFinishing()) return;
                    if (code != null) {
                        setResult(RESULT_OK, new Intent().putExtra("code", code));
                        finish();
                    } else {
                        main.postDelayed(this::capture, 150);
                    }
                });
            });
        });
    }

    private static String decode(byte[] data, int width, int height) {
        try {
            PlanarYUVLuminanceSource frame = new PlanarYUVLuminanceSource(data, width, height, 0, 0,
                                                                       width, height, false);
            Result result = new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(frame)));
            String code = result.getText();
            WakeProfile.decode(code);
            return code;
        } catch (Exception error) {
            return null;
        }
    }

    @Override public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {}

    @Override public void surfaceDestroyed(SurfaceHolder holder) {
        main.removeCallbacksAndMessages(null);
        if (camera != null) {
            camera.setOneShotPreviewCallback(null);
            camera.stopPreview();
            camera.release();
            camera = null;
        }
    }

    @Override protected void onDestroy() {
        decoding.shutdownNow();
        super.onDestroy();
    }
}
