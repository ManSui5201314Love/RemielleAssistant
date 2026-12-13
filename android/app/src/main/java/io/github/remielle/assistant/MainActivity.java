package io.github.remielle.assistant;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.NotificationManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.text.style.RelativeSizeSpan;
import android.text.style.StyleSpan;
import android.util.Log;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import rikka.shizuku.Shizuku;

public final class MainActivity extends Activity implements RemielleApp.Observer {
    private static final int NOTIFICATIONS = 208;
    private static final String SHIZUKU_PAGE = "https://github.com/RikkaApps/Shizuku/releases";
    private RemielleApp app;
    private RadioGroup tasks;
    private ImageView frame, pose;
    private TextView heading, status, game, currentTask, last;
    private Button connection, start;
    private Flow.Goal selected;
    private boolean running, starting, stopping, visible, resumeAfterGrant, afterNotifications;
    private AlertDialog dialog;

    private final Shizuku.OnBinderReceivedListener received = this::refreshAccess;
    private final Shizuku.OnBinderDeadListener dead = this::refreshAccess;
    private final Shizuku.OnRequestPermissionResultListener permission = (code, result) -> {
        if (code != Access.REQUEST) return;
        boolean begin = resumeAfterGrant;
        resumeAfterGrant = false;
        refreshAccess();
        if (result == PackageManager.PERMISSION_GRANTED) {
            if (begin && visible) beginIfReady();
        } else if (visible) show(R.string.connect, R.string.permission_denied, R.string.manage,
            () -> openManager(false));
    };

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        app = (RemielleApp) getApplication();
        setContentView(R.layout.activity_main);
        tasks = findViewById(R.id.tasks);
        heading = findViewById(R.id.heading);
        currentTask = findViewById(R.id.current_task);
        status = findViewById(R.id.status);
        game = findViewById(R.id.game);
        last = findViewById(R.id.last);
        frame = findViewById(R.id.game_frame);
        connection = findViewById(R.id.connection);
        start = findViewById(R.id.start);
        pose = findViewById(R.id.pose);
        pose.setImageResource(light() ? R.drawable.pose : R.drawable.pose_night);
        row(R.id.preview, R.string.preview, R.string.preview_note);
        row(R.id.street, R.string.street, R.string.street_note);
        row(R.id.guide, R.string.guide, R.string.guide_note);
        selected = Flow.goalFrom(app.settings().getString("goal", null));
        tasks.check(switch (selected) {
            case PREVIEW -> R.id.preview;
            case GUIDE -> R.id.guide;
            case STREET -> R.id.street;
        });
        tasks.setOnCheckedChangeListener((group, checked) -> {
            if (app.session != 0 || starting || checked == View.NO_ID) return;
            selected = checked == R.id.guide ? Flow.Goal.GUIDE
                : checked == R.id.street ? Flow.Goal.STREET : Flow.Goal.PREVIEW;
            app.settings().edit().putString("goal", selected.name()).apply();
        });
        connection.setOnClickListener(v -> explain(Access.check(this), false));
        start.setOnClickListener(v -> {
            if (app.session != 0) stopTask();
            else beginIfReady();
        });
        if (saved != null) {
            resumeAfterGrant = saved.getBoolean("grant");
            afterNotifications = saved.getBoolean("notifications");
        }
        Shizuku.addRequestPermissionResultListener(permission);
    }

    private boolean light() { return getResources().getBoolean(R.bool.light_bars); }

    private void row(int id, int title, int note) {
        RadioButton row = findViewById(id);
        SpannableStringBuilder text = new SpannableStringBuilder(getString(title));
        text.setSpan(new StyleSpan(Typeface.BOLD), 0, text.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        text.append('\n');
        int offset = text.length();
        text.append(getString(note));
        text.setSpan(new RelativeSizeSpan(.78f), offset, text.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        text.setSpan(new ForegroundColorSpan(getColor(R.color.secondary)), offset, text.length(),
            Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        row.setText(text);
    }

    @Override protected void onStart() {
        super.onStart();
        visible = true;
        app.observer = this;
        Shizuku.addBinderReceivedListenerSticky(received);
        Shizuku.addBinderDeadListener(dead);
        changed();
        animatePose(!running);
    }

    private void animatePose(boolean idle) {
        if (pose.getDrawable() instanceof android.graphics.drawable.Animatable animation) {
            if (idle && android.animation.ValueAnimator.areAnimatorsEnabled()) animation.start();
            else animation.stop();
        }
    }

    @Override protected void onResume() {
        super.onResume();
        refreshAccess();
        if (afterNotifications) {
            afterNotifications = false;
            beginIfReady();
        }
    }

    @Override protected void onStop() {
        visible = false;
        if (app.observer == this) app.observer = null;
        Shizuku.removeBinderReceivedListener(received);
        Shizuku.removeBinderDeadListener(dead);
        animatePose(false);
        frame.setImageDrawable(null);
        super.onStop();
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putBoolean("grant", resumeAfterGrant);
        state.putBoolean("notifications", afterNotifications);
    }

    @Override protected void onDestroy() {
        Shizuku.removeRequestPermissionResultListener(permission);
        if (dialog != null) dialog.dismiss();
        super.onDestroy();
    }

    @Override public void changed() {
        boolean active = app.session != 0;
        if (active != running) {
            running = active;
            animatePose(!running);
            starting = stopping = false;
            if (active) getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
            else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_SECURE);
            ((ScrollView) findViewById(R.id.content)).scrollTo(0, 0);
            refreshAccess();
        }
        tasks.setVisibility(active ? View.GONE : View.VISIBLE);
        currentTask.setVisibility(active ? View.VISIBLE : View.GONE);
        connection.setVisibility(active ? View.GONE : View.VISIBLE);
        heading.setText(!active ? R.string.selected : app.finished ? R.string.result : R.string.running);
        currentTask.setText(switch (selected) {
            case PREVIEW -> R.string.preview;
            case STREET -> R.string.street;
            case GUIDE -> R.string.guide;
        });
        frame.setImageBitmap(app.preview);
        frame.setVisibility(app.preview == null ? View.GONE : View.VISIBLE);
        last.setVisibility(!active && !app.status.isEmpty() ? View.VISIBLE : View.GONE);
        status.setVisibility(app.status.isEmpty() ? View.GONE : View.VISIBLE);
        if (!status.getText().toString().equals(app.status)) status.setText(app.status);
        start.setEnabled(!starting && !stopping);
        start.setText(stopping ? R.string.stopping : starting ? R.string.starting
            : !active ? R.string.start : app.finished ? R.string.end_preview : R.string.stop);
        for (int i = 0; i < tasks.getChildCount(); i++) tasks.getChildAt(i).setEnabled(!starting && !active);
    }

    private void refreshAccess() {
        if (!visible) return;
        if (app.session != 0) {
            game.setText(getSystemService(NotificationManager.class).areNotificationsEnabled()
                ? R.string.game : R.string.notifications_off);
            game.setTextColor(getColor(R.color.secondary));
            return;
        }
        boolean installed = Access.installed(this, GameWindow.PACKAGE);
        game.setText(installed ? R.string.game : R.string.game_missing);
        game.setTextColor(getColor(installed ? R.color.secondary : R.color.danger));
        Access.State state = Access.check(this);
        connection.setText(getString(R.string.access_line, state.label));
        connection.setTextColor(getColor(state == Access.State.READY ? R.color.positive : R.color.accent));
    }

    private void beginIfReady() {
        if (starting || stopping || app.session != 0 || !visible) return;
        Access.State access = Access.check(this);
        if (access != Access.State.READY) {
            explain(access, true);
            return;
        }
        if (!Access.installed(this, GameWindow.PACKAGE)) {
            show(R.string.game_missing, R.string.no_login, 0, null);
            return;
        }
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED && !app.settings().getBoolean("asked", false)) {
            app.settings().edit().putBoolean("asked", true).apply();
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, NOTIFICATIONS);
            return;
        }
        starting = true;
        changed();
        try {
            TaskService.start(this, selected);
        } catch (RuntimeException failure) {
            Log.w("Task", "前台服务启动失败", failure);
            starting = false;
            app.update(getString(R.string.start_error), null);
        }
    }

    @Override public void onRequestPermissionsResult(int code, String[] names, int[] results) {
        super.onRequestPermissionsResult(code, names, results);
        if (code == NOTIFICATIONS && results.length > 0) {
            if (visible) beginIfReady();
            else afterNotifications = true;
        }
    }

    private void stopTask() {
        if (stopping) return;
        stopping = true;
        changed();
        try {
            TaskService.stop(this, app.session);
        } catch (RuntimeException failure) {
            Log.w("Task", "停止请求未送达", failure);
            stopping = false;
            changed();
            toast(R.string.stop_error);
        }
    }

    private void explain(Access.State state, boolean begin) {
        switch (state) {
            case MISSING, OLD -> show(R.string.connect, R.string.install_help,
                R.string.install, () -> openManager(true));
            case OFFLINE -> show(R.string.connect,
                Build.VERSION.SDK_INT >= 30 ? R.string.wireless_help : R.string.usb_help,
                R.string.manage, () -> openManager(false));
            case ROOT -> show(R.string.connect, R.string.root_help, R.string.manage, () -> openManager(false));
            case READY -> show(R.string.connect, R.string.ready_help, 0, null);
            case DENIED -> {
                try {
                    if (Shizuku.shouldShowRequestPermissionRationale()) {
                        show(R.string.connect, R.string.permission_denied,
                            R.string.manage, () -> openManager(false));
                    } else {
                        show(R.string.connect, R.string.permission_help, R.string.grant, () -> request(begin));
                    }
                } catch (RuntimeException lost) {
                    accessFailure(lost);
                }
            }
        }
    }

    private void request(boolean begin) {
        try {
            resumeAfterGrant = begin;
            Shizuku.requestPermission(Access.REQUEST);
        } catch (RuntimeException lost) {
            resumeAfterGrant = false;
            accessFailure(lost);
        }
    }

    private void accessFailure(RuntimeException lost) {
        Log.w("Shizuku", "授权服务中断", lost);
        refreshAccess();
        toast(R.string.connect_error);
    }

    private void openManager(boolean download) {
        Intent intent = download ? new Intent(Intent.ACTION_VIEW, Uri.parse(SHIZUKU_PAGE))
            : getPackageManager().getLaunchIntentForPackage(Access.MANAGER);
        try {
            if (intent != null) startActivity(intent);
            else toast(R.string.missing_manager);
        } catch (android.content.ActivityNotFoundException | SecurityException unavailable) {
            toast(R.string.missing_manager);
        }
    }

    private void toast(int res) { Toast.makeText(this, res, Toast.LENGTH_LONG).show(); }

    private void show(int title, int message, int action, Runnable callback) {
        if (!visible || isFinishing()) return;
        if (dialog != null) dialog.dismiss();
        AlertDialog.Builder builder = new AlertDialog.Builder(this, light()
            ? android.R.style.Theme_Material_Light_Dialog_Alert : android.R.style.Theme_Material_Dialog_Alert)
            .setTitle(title).setMessage(message);
        if (callback == null) builder.setPositiveButton(R.string.close, null);
        else builder.setPositiveButton(action, (d, which) -> callback.run())
            .setNegativeButton(R.string.later, null);
        dialog = builder.show();
    }
}
