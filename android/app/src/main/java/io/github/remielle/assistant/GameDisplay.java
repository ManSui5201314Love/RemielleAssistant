package io.github.remielle.assistant;

import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.media.Image;
import android.media.ImageReader;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.SystemClock;
import android.view.Surface;

import java.nio.ByteBuffer;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.atomic.AtomicBoolean;

/** 使用自己的 ImageReader，不镜像默认屏。忙时丢弃过期帧，避免把渲染队列拖住。 */
final class GameDisplay implements AutoCloseable {
    interface Sink {
        void frame(Bitmap bitmap, long timestamp);
        void unavailable();
    }

    private static final int W = GameWindow.WIDTH, H = GameWindow.HEIGHT;
    private final HandlerThread capture = new HandlerThread("game-frames");
    private final AtomicBoolean pending = new AtomicBoolean();
    private final ImageReader reader = ImageReader.newInstance(W, H, PixelFormat.RGBA_8888, 3);
    private final Bitmap bitmap = Bitmap.createBitmap(W, H, Bitmap.Config.ARGB_8888);
    private final ExecutorService worker;
    private final Sink sink;
    private final Surface surface = reader.getSurface();
    private ByteBuffer packed;
    private long nextSample;
    private volatile boolean closed;

    GameDisplay(ExecutorService worker, Sink sink) {
        this.worker = worker;
        this.sink = sink;
    }

    Surface open() {
        capture.start();
        reader.setOnImageAvailableListener(this::onImage, new Handler(capture.getLooper()));
        return surface;
    }

    private void onImage(ImageReader source) {
        if (closed) return;
        try (Image image = source.acquireLatestImage()) {
            long now = SystemClock.elapsedRealtime();
            if (image == null || now < nextSample || !pending.compareAndSet(false, true)) return;
            nextSample = now + 850;
            Image.Plane plane = image.getPlanes()[0];
            if (plane.getPixelStride() != 4) throw new IllegalStateException("像素格式不支持");
            ByteBuffer input = plane.getBuffer();
            if (plane.getRowStride() == W * 4) {
                bitmap.copyPixelsFromBuffer(input);
            } else {
                if (packed == null) packed = ByteBuffer.allocateDirect(W * H * 4);
                packed.clear();
                for (int y = 0; y < H; y++) {
                    int start = y * plane.getRowStride();
                    input.limit(start + W * 4);
                    input.position(start);
                    packed.put(input);
                }
                packed.flip();
                bitmap.copyPixelsFromBuffer(packed);
            }
            worker.execute(() -> {
                try {
                    if (!closed) sink.frame(bitmap, now);
                } finally {
                    pending.set(false);
                }
            });
        } catch (IllegalStateException | IllegalArgumentException | RejectedExecutionException error) {
            if (!closed) sink.unavailable();
        }
    }

    @Override public void close() {
        if (closed) return;
        closed = true;
        reader.setOnImageAvailableListener(null, null);
        if (capture.isAlive()) {
            new Handler(capture.getLooper()).post(this::closeReader);
            capture.quitSafely();
        } else {
            closeReader();
        }
    }

    private void closeReader() {
        reader.close();
        surface.release();
    }
}
