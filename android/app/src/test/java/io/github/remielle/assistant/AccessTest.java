package io.github.remielle.assistant;

import android.app.Application;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.widget.Button;
import android.widget.TextView;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.android.controller.ServiceController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.Implementation;
import org.robolectric.annotation.Implements;
import org.robolectric.shadows.ShadowAlertDialog;

import rikka.shizuku.Shizuku;
import static org.junit.Assert.*;

/** 只替换设备上的 Shizuku 连接，Activity 和 Service 仍按生产入口执行。 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 34, shadows = AccessTest.Connection.class)
public class AccessTest {
    @Implements(value = Shizuku.class, isInAndroidSdk = false)
    public static class Connection {
        static int uid, permission, version;
        static boolean online;
        @Implementation public static boolean pingBinder() { return online; }
        @Implementation public static int getVersion() { return version; }
        @Implementation public static boolean isPreV11() { return false; }
        @Implementation public static int checkSelfPermission() { return permission; }
        @Implementation public static int getUid() { return uid; }
        @Implementation public static boolean shouldShowRequestPermissionRationale() { return false; }
    }

    private Application app;

    @Before public void prepare() {
        app = RuntimeEnvironment.getApplication();
        Connection.online = true;
        Connection.version = 13;
        Connection.permission = PackageManager.PERMISSION_GRANTED;
        Connection.uid = 2000;
    }

    private void install(String name) {
        PackageInfo info = new PackageInfo();
        info.packageName = name;
        info.applicationInfo = new ApplicationInfo();
        info.applicationInfo.packageName = name;
        info.applicationInfo.enabled = true;
        Shadows.shadowOf(app.getPackageManager()).installPackage(info);
    }

    @Test public void rootOldDeniedAndUnavailableNeverCountAsReady() {
        assertEquals(Access.State.READY, Access.check(app));
        Connection.uid = 0;
        assertEquals(Access.State.ROOT, Access.check(app));
        Connection.permission = PackageManager.PERMISSION_DENIED;
        assertEquals(Access.State.DENIED, Access.check(app));
        Connection.version = 12;
        assertEquals(Access.State.OLD, Access.check(app));
        Connection.online = false;
        assertEquals(Access.State.MISSING, Access.check(app));
        install(Access.MANAGER);
        assertEquals(Access.State.OFFLINE, Access.check(app));
    }

    @Test public void missingOfficialGameBlocksStartAndChannelClientDoesNotMatch() {
        install("com.miHoYo.Nap.bilibili");
        try (ActivityController<MainActivity> screen = Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity page = screen.get();
            assertTrue(((TextView) page.findViewById(R.id.game)).getText().toString().contains("未找到"));
            page.findViewById(R.id.start).performClick();
            assertTrue(ShadowAlertDialog.getLatestAlertDialog().isShowing());
            assertNull(Shadows.shadowOf(app).getNextStartedService());
        }
    }

    @Test public void startDispatchesOnlyOneSelectedTaskAndStopCarriesTheSameSession() {
        install(GameWindow.PACKAGE);
        RemielleApp state = (RemielleApp) app;
        state.settings().edit().putBoolean("asked", true).commit();
        try (ActivityController<MainActivity> screen = Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity page = screen.get();
            page.findViewById(R.id.street).performClick();
            Button action = page.findViewById(R.id.start);
            action.performClick();
            assertFalse(action.isEnabled());
            action.performClick();
            Intent started = Shadows.shadowOf(app).getNextStartedService();
            assertNotNull(started);
            assertEquals(TaskService.class.getName(), started.getComponent().getClassName());
            assertEquals("STREET", started.getStringExtra("goal"));
            assertNull(Shadows.shadowOf(app).getNextStartedService());
            state.session = 47;
            state.update("正在启动", null);
            action.performClick();
            Intent stopped = Shadows.shadowOf(app).getNextStartedService();
            assertEquals("stop", stopped.getAction());
            assertEquals(47, stopped.getLongExtra("stop", -1));
            assertFalse(action.isEnabled());
        }
    }

    @Test public void permissionLostBeforeServiceStartsEndsWithoutLaunchingGame() {
        Connection.permission = PackageManager.PERMISSION_DENIED;
        RemielleApp state = (RemielleApp) app;
        ServiceController<TaskService> controller = Robolectric.buildService(TaskService.class).create();
        TaskService service = controller.get();
        int policy = service.onStartCommand(new Intent(app, TaskService.class).putExtra("goal", "GUIDE"), 0, 1);
        assertEquals(Service.START_NOT_STICKY, policy);
        assertTrue(Shadows.shadowOf(service).isStoppedBySelf());
        controller.destroy();
        assertEquals(0, state.session);
        assertEquals(Access.State.DENIED.label, state.status);
        assertNull(state.preview);
        assertFalse(state.settings().getBoolean("pending", true));
    }
}
