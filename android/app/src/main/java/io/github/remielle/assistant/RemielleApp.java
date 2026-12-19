package io.github.remielle.assistant;

import android.app.Application;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Bitmap;

import rikka.shizuku.ShizukuProvider;

/** Activity 重建时继续显示同一轮任务。画面从不写入偏好或磁盘。 */
public final class RemielleApp extends Application {
    interface Observer { void changed(); }
    Observer observer;
    String status = "";
    Bitmap preview;
    long session;
    boolean finished;

    @Override protected void attachBaseContext(Context base) {
        super.attachBaseContext(base);
        ShizukuProvider.disableAutomaticSuiInitialization();
    }

    SharedPreferences settings() {
        return getSharedPreferences("task", MODE_PRIVATE);
    }

    @Override public void onCreate() {
        super.onCreate();
        SharedPreferences saved = settings();
        status = saved.getString("result", "");
        if (saved.getBoolean("pending", false)) {
            status = "上次任务中断，请确认游戏状态后再试。";
            saved.edit().putBoolean("pending", false).putString("result", status).apply();
        }
    }

    void update(String message, Bitmap bitmap) {
        status = message;
        preview = bitmap;
        if (observer != null) observer.changed();
    }
}
