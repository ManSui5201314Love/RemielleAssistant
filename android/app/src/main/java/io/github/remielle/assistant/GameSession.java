package io.github.remielle.assistant;

import android.content.Context;
import android.content.pm.PackageManager;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.os.Binder;
import android.os.Process;
import android.os.SystemClock;
import android.util.Log;
import android.view.Surface;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

/** 运行在 Shizuku 的 shell 身份下，无通用命令或主屏输入接口。 */
public final class GameSession extends IGameSession.Stub {
    // Android 10 起的 DisplayManager 标志。模拟触摸，释放时销毁内容，禁止迁回手机屏幕。
    private static final int SUPPORTS_TOUCH = 1 << 6;
    private static final int DESTROY_CONTENT_ON_REMOVAL = 1 << 8;
    private final Context context;
    private final int owner;
    private volatile VirtualDisplay screen;
    private volatile int display = -1;
    private boolean launched;
    private volatile boolean closed;
    private volatile java.lang.Process child;
    private boolean entered;
    private boolean opened;

    public GameSession(Context context) {
        this.context = context;
        owner = context.getApplicationInfo().uid;
    }

    private boolean allowed() {
        return !closed && Process.myUid() == 2000 && Binder.getCallingUid() == owner;
    }

    // AOSP DisplayManager 的这两项系统标志未列入公开 SDK 的 IntDef。仅限 shell 服务创建自有屏幕。
    @android.annotation.SuppressLint("WrongConstant")
    @Override public synchronized boolean createScreen(Surface surface) {
        if (surface == null) return false;
        try {
            if (!allowed() || screen != null || !surface.isValid()) return false;
            Context shell = context.createPackageContext("com.android.shell", Context.CONTEXT_RESTRICTED);
            DisplayManager manager = shell.getSystemService(DisplayManager.class);
            int flags = DisplayManager.VIRTUAL_DISPLAY_FLAG_PUBLIC
                | DisplayManager.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY
                | DisplayManager.VIRTUAL_DISPLAY_FLAG_PRESENTATION
                | SUPPORTS_TOUCH | DESTROY_CONTENT_ON_REMOVAL;
            screen = manager.createVirtualDisplay("RemielleGame", GameWindow.WIDTH, GameWindow.HEIGHT,
                240, surface, flags);
            if (closed || screen == null || screen.getDisplay() == null) return false;
            display = screen.getDisplay().getDisplayId();
            return display > 0;
        } catch (PackageManager.NameNotFoundException | RuntimeException unsupported) {
            Log.w("GameSession", "独立屏幕不可用", unsupported);
            return false;
        } finally {
            surface.release();
        }
    }

    private boolean available() {
        return allowed() && display > 0 && screen != null && screen.getDisplay().isValid();
    }

    @Override public synchronized int launch() {
        if (!available() || launched) return FAILED;
        launched = true;
        String activities = run("/system/bin/dumpsys", "activity", "activities");
        if (activities == null || !GameWindow.hasDisplayList(activities)) return UNKNOWN;
        if (GameWindow.alreadyOpen(activities)) return ALREADY_OPEN;
        if (!available()) return FAILED;
        String reply = run("/system/bin/am", "start", "--user", "current", "--display",
            Integer.toString(display), "-a", "android.intent.action.MAIN", "-c",
            "android.intent.category.LAUNCHER", "-p", GameWindow.PACKAGE);
        return reply != null && !reply.contains("Error:") && !reply.contains("Exception") ? STARTED : FAILED;
    }

    @Override public synchronized boolean gameVisible() {
        if (!available() || !launched) return false;
        String result = run("/system/bin/dumpsys", "activity", "activities");
        return result != null && GameWindow.focused(result, display);
    }

    @Override public synchronized boolean enterGame(long capturedAt) {
        if (entered || opened || !gameVisible()) return false;
        entered = true;
        return tap(640, 626, capturedAt);
    }

    @Override public synchronized boolean openGuide(int x, int y, long capturedAt) {
        if (opened || !GameWindow.guideArea(x, y) || !gameVisible()) return false;
        opened = true;
        return tap(x, y, capturedAt);
    }

    private boolean tap(int x, int y, long capturedAt) {
        if (!available() || !GameWindow.fresh(capturedAt, SystemClock.elapsedRealtime())) return false;
        return run("/system/bin/input", "-d", Integer.toString(display),
            "tap", Integer.toString(x), Integer.toString(y)) != null;
    }

    private String run(String... argv) {
        if (closed) return null;
        java.lang.Process process = null;
        try {
            process = new ProcessBuilder(argv).redirectErrorStream(true).start();
            child = process;
            if (closed) return null;
            InputStream stream = process.getInputStream();
            FutureTask<String> reader = new FutureTask<>(() -> {
                try (InputStream input = stream; ByteArrayOutputStream data = new ByteArrayOutputStream()) {
                    byte[] chunk = new byte[8192];
                    int length;
                    while ((length = input.read(chunk)) != -1) {
                        if (data.size() + length > 2097152) throw new IOException("system output too long");
                        data.write(chunk, 0, length);
                    }
                    return new String(data.toByteArray(), StandardCharsets.UTF_8);
                }
            });
            new Thread(reader, "game-window-reader").start();
            if (!process.waitFor(6, TimeUnit.SECONDS) || process.exitValue() != 0) return null;
            return reader.get(1, TimeUnit.SECONDS);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            return null;
        } catch (IOException | ExecutionException | TimeoutException | SecurityException failure) {
            return null;
        } finally {
            if (process != null && process.isAlive()) process.destroyForcibly();
            child = null;
        }
    }

    @Override public void destroy() {
        closed = true;
        java.lang.Process process = child;
        if (process != null) process.destroyForcibly();
        try {
            if (screen != null) screen.release();
        } finally {
            System.exit(0);
        }
    }
}
