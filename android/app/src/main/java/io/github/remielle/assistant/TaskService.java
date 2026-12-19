package io.github.remielle.assistant;

import android.app.KeyguardManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.graphics.Bitmap;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.os.RemoteException;
import android.os.SystemClock;
import android.util.Log;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import rikka.shizuku.Shizuku;

/** 同一时刻只接受一轮用户手动启动的任务。主线程拥有生命周期，识别和远程调用串行执行。 */
public final class TaskService extends Service implements GameDisplay.Sink {
    private static final String CHANNEL = "active_task";
    private static final int NOTICE = 101;
    private static final String STOP = "stop";
    private static final String GOAL = "goal";
    private static final String DISCONNECTED = "Shizuku 连接已断开，请重新连接。";
    private static final String NO_GAME = "未在独立屏上确认国服。请先退出前台游戏，再试一次。";
    private static final String NO_FRAME = "未收到有效游戏画面。请检查手机是否支持在独立屏幕上运行游戏。";
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Shizuku.OnBinderDeadListener binderLost = () -> end(DISCONNECTED);
    private RemielleApp app;
    private Shizuku.UserServiceArgs args;
    private GameDisplay display;
    private android.view.Surface surface;
    private IGameSession remote;
    private Flow flow;
    private SceneReader reader;
    private boolean connected;
    private volatile boolean stopping;
    private volatile boolean launched;
    private volatile boolean successful;
    private volatile long lastVisible;
    private volatile long lastFrame;
    private String outcome = "任务已中断";

    static void start(Context context, Flow.Goal goal) {
        context.startForegroundService(new Intent(context, TaskService.class).putExtra(GOAL, goal.name()));
    }

    private static Intent stopIntent(Context context, long id) {
        return new Intent(context, TaskService.class).setAction(STOP).putExtra(STOP, id);
    }

    static void stop(Context context, long id) {
        context.startService(stopIntent(context, id));
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        app = (RemielleApp) getApplication();
        if (intent == null || STOP.equals(intent.getAction())) {
            if (flow == null) stopSelf(startId);
            else if (intent != null && intent.getLongExtra(STOP, 0) == app.session) end("已停止任务");
            return START_NOT_STICKY;
        }
        if (flow != null || stopping) return START_NOT_STICKY;
        Flow.Goal goal = Flow.goalFrom(intent.getStringExtra(GOAL));
        flow = new Flow(goal, SystemClock.elapsedRealtime());
        app.session = SystemClock.elapsedRealtimeNanos();
        app.finished = false;
        app.settings().edit().putBoolean("pending", true).apply();
        try {
            app.update("正在连接 Shizuku", null);
            notifyRunning(app.status);
            Access.State access = Access.check(this);
            if (access != Access.State.READY) end(access.label);
            else if (!Access.installed(this, GameWindow.PACKAGE)) end("未找到《绝区零》国服官服");
            else {
                display = new GameDisplay(worker, this);
                surface = display.open();
                args = new Shizuku.UserServiceArgs(new ComponentName(this, GameSession.class))
                    .daemon(false).processNameSuffix("game").tag("remielle-game").version(2);
                Shizuku.addBinderDeadListener(binderLost);
                Shizuku.bindUserService(args, connection);
                main.postDelayed(this::checkProgress, 1000);
            }
        } catch (RuntimeException failure) {
            Log.w(CHANNEL, "游戏会话启动失败", failure);
            end(surface != null ? DISCONNECTED : "无法建立前台任务或独立屏幕，请检查系统限制。");
        }
        return START_NOT_STICKY;
    }

    private void notifyRunning(String status) {
        NotificationManager manager = getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(CHANNEL, "任务进度",
            NotificationManager.IMPORTANCE_LOW));
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class)
            .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(this, Long.hashCode(app.session),
            stopIntent(this, app.session), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification notice = new Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_notice).setContentTitle(getString(R.string.app_name))
            .setContentText(status).setContentIntent(open).setOnlyAlertOnce(true).setOngoing(true)
            .addAction(new Notification.Action.Builder(null, successful ? "结束预览" : "停止任务", stop)
                .build()).build();
        startForeground(NOTICE, notice);
    }

    private final ServiceConnection connection = new ServiceConnection() {
        @Override public void onServiceConnected(ComponentName name, IBinder binder) {
            main.post(() -> {
                if (stopping || connected) return;
                connected = true;
                remote = IGameSession.Stub.asInterface(binder);
                app.update("正在独立屏幕上启动国服", null);
                notifyRunning(app.status);
                worker.execute(TaskService.this::launchGame);
            });
        }
        @Override public void onServiceDisconnected(ComponentName name) { end(DISCONNECTED); }
        @Override public void onBindingDied(ComponentName name) { end(DISCONNECTED); }
        @Override public void onNullBinding(ComponentName name) { end(DISCONNECTED); }
    };

    private void launchGame() {
        try {
            if (stopping) return;
            if (remote == null || !remote.createScreen(surface)) {
                end("手机未能创建独立屏幕，已停止。请检查系统的多屏支持。");
                return;
            }
            if (stopping) return;
            int result = remote.launch();
            if (result != IGameSession.STARTED) {
                end(switch (result) {
                    case IGameSession.ALREADY_OPEN -> "国服已在其他屏幕打开，请先手动退出游戏再开始。";
                    case IGameSession.UNKNOWN -> "无法读取手机上的游戏窗口，已取消启动。";
                    default -> "国服启动失败，请先手动登录并完成资源更新。";
                });
                return;
            }
            if (flow.goal != Flow.Goal.PREVIEW) reader = new SceneReader(getResources());
            launched = true;
        } catch (RemoteException lost) {
            end(DISCONNECTED);
        } catch (RuntimeException failure) {
            Log.w(CHANNEL, "会话初始化失败", failure);
            end("无法初始化游戏会话，请检查 Shizuku 和识别资源。");
        }
    }

    // 不依赖画面回调。黑屏、锁屏及绑定无响应都必须有明确的终点。
    private void checkProgress() {
        if (stopping) return;
        long now = SystemClock.elapsedRealtime();
        long elapsed = now - flow.started;
        if (!getSystemService(PowerManager.class).isInteractive()
                || getSystemService(KeyguardManager.class).isKeyguardLocked()) {
            end("手机已锁屏或息屏，任务已停止");
        } else if (Access.check(this) != Access.State.READY) end(DISCONNECTED);
        else if (!connected && elapsed >= 15_000) end("连接超时，请重启 Shizuku 后重试。");
        else if (lastVisible == 0 && elapsed >= 45_000) end(launched ? NO_GAME : NO_FRAME);
        else if (lastVisible > 0 && now - lastVisible >= 7500) end(NO_GAME);
        else if (elapsed >= 60_000 && (lastFrame == 0 || now - lastFrame >= 45_000)) end(NO_FRAME);
        else if (!successful && elapsed >= Flow.LIMIT_MS) end(flow.timeoutMessage());
        else main.postDelayed(this::checkProgress, 1000);
    }

    @Override public void frame(Bitmap bitmap, long timestamp) {
        if (!launched || stopping) return;
        try {
            if (!remote.gameVisible()) {
                flow.breakSequence();
                publish("正在确认独立屏幕上的国服", null, false);
                return;
            }
            if (stopping) return;
            if (!GameWindow.fresh(timestamp, SystemClock.elapsedRealtime())) {
                flow.breakSequence();
                publish("画面延迟，等待新画面", null, false);
                return;
            }
            lastVisible = timestamp;
            Flow.Scene scene = reader == null || successful ? SceneReader.preview(bitmap) : reader.detect(bitmap);
            if (scene == Flow.Scene.BLANK) {
                flow.breakSequence();
                publish("等待国服加载画面", null, false);
                return;
            }
            lastFrame = timestamp;
            if (stopping) return;
            Bitmap preview = Bitmap.createScaledBitmap(bitmap, 480, 270, true);
            if (successful) {
                publish(null, preview, false);
                return;
            }
            int x = reader == null ? -1 : reader.guideX;
            int y = reader == null ? -1 : reader.guideY;
            Flow.Action action = flow.step(scene, x, y, timestamp);
            if (stopping) return;
            switch (action) {
                case TIMEOUT -> end(flow.timeoutMessage());
                case SUCCESS -> publish(flow.successMessage(), preview, true);
                case ENTER, OPEN_GUIDE -> {
                    if (!GameWindow.fresh(timestamp, SystemClock.elapsedRealtime())) {
                        end("画面已过期，本次未点击。请关闭其他高负载应用后重试。");
                        return;
                    }
                    if (!(action == Flow.Action.ENTER ? remote.enterGame(timestamp) : remote.openGuide(x, y, timestamp))) {
                        end("无法确认游戏窗口或发送操作，已停止。请检查调试授权。");
                        return;
                    }
                    publish(flow.waitMessage(), preview, false);
                }
                case WAIT -> publish(flow.waitMessage(), preview, false);
            }
        } catch (RemoteException lost) {
            end(DISCONNECTED);
        } catch (RuntimeException failure) {
            Log.w(CHANNEL, "识别中断", failure);
            end("画面识别中断，任务已停止");
        }
    }

    private void publish(String message, Bitmap preview, boolean success) {
        main.post(() -> {
            if (stopping) return;
            if (success && !successful) {
                successful = app.finished = true;
                outcome = message;
                main.postDelayed(() -> end(outcome), 60_000);
            }
            String status = successful ? outcome + " · 预览将在一分钟内关闭" : message;
            if (!status.equals(app.status)) notifyRunning(status);
            app.update(status, preview);
        });
    }

    @Override public void unavailable() { end(NO_FRAME); }

    private void end(String reason) {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            main.post(() -> end(reason));
            return;
        }
        if (stopping) return;
        stopping = true;
        if (!successful) outcome = reason;
        stopSelf();
    }

    @Override public void onDestroy() {
        stopping = true;
        main.removeCallbacksAndMessages(null);
        worker.shutdownNow();
        Shizuku.removeBinderDeadListener(binderLost);
        if (args != null) {
            try {
                Shizuku.unbindUserService(args, connection, true);
            } catch (RuntimeException disconnected) {
                Log.w(CHANNEL, "Shizuku 服务已断开", disconnected);
            }
        }
        if (display != null) display.close();
        if (flow != null) {
            app.session = 0;
            app.finished = false;
            app.settings().edit().putBoolean("pending", false).putString("result", outcome).apply();
            app.update(outcome, null);
        }
        stopForeground(STOP_FOREGROUND_REMOVE);
        super.onDestroy();
    }
}
