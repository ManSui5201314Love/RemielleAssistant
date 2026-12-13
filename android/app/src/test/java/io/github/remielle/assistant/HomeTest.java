package io.github.remielle.assistant;

import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.RadioGroup;
import android.widget.TextView;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.Shadows;

import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 34, qualifiers = "zh-rCN-w360dp-h720dp")
public class HomeTest {
    @Test public void noShizukuExplainsFirstAndNeverStartsGame() {
        try (ActivityController<MainActivity> screen = Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity page = screen.get();
            RadioGroup choices = page.findViewById(R.id.tasks);
            assertEquals(3, choices.getChildCount());
            assertEquals(R.id.preview, choices.getCheckedRadioButtonId());
            Button start = page.findViewById(R.id.start);
            assertTrue(start.isShown());
            assertEquals(page.getString(R.string.start), start.getText().toString());
            assertNull(ShadowAlertDialog.getLatestAlertDialog());
            start.performClick();
            AlertDialog prompt = ShadowAlertDialog.getLatestAlertDialog();
            assertTrue(prompt.isShowing());
            assertEquals(page.getString(R.string.install),
                prompt.getButton(AlertDialog.BUTTON_POSITIVE).getText().toString());
            prompt.dismiss();
            assertTrue(start.isEnabled());
            assertNull(Shadows.shadowOf(page.getApplication()).getNextStartedService());
            assertNull(Shadows.shadowOf(page.getApplication()).getNextStartedActivity());
        }
    }

    @Test @Config(qualifiers = "zh-rCN-w320dp-h568dp-night")
    public void nightAndSmallPhoneRememberChoiceAfterRecreation() {
        try (ActivityController<MainActivity> screen = Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity page = screen.get();
            assertFalse(page.getResources().getBoolean(R.bool.light_bars));
            page.findViewById(R.id.guide).performClick();
            assertEquals("GUIDE", page.getSharedPreferences("task", Context.MODE_PRIVATE)
                .getString("goal", null));
            screen.recreate();
            RadioGroup restored = screen.get().findViewById(R.id.tasks);
            assertEquals(R.id.guide, restored.getCheckedRadioButtonId());
            assertTrue(screen.get().findViewById(R.id.start).isShown());
        }
    }

    @Test public void viewReattachesToLiveSessionAndClearsFrameOnStop() {
        try (ActivityController<MainActivity> screen = Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity page = screen.get();
            RemielleApp app = (RemielleApp) page.getApplication();
            app.session = 99;
            Bitmap frame = Bitmap.createBitmap(48, 27, Bitmap.Config.ARGB_8888);
            app.update("等待国服画面", frame);
            assertFalse(page.findViewById(R.id.tasks).isShown());
            assertTrue(page.findViewById(R.id.game_frame).isShown());
            assertEquals(page.getString(R.string.stop), ((Button) page.findViewById(R.id.start)).getText());
            assertTrue((page.getWindow().getAttributes().flags & WindowManager.LayoutParams.FLAG_SECURE) != 0);
            screen.recreate();
            page = screen.get();
            assertTrue(page.findViewById(R.id.game_frame).isShown());
            app.finished = true;
            app.update("已确认国服画面", frame);
            assertEquals(page.getString(R.string.end_preview), ((Button) page.findViewById(R.id.start)).getText());
            app.session = 0;
            app.finished = false;
            app.update("已停止任务", null);
            assertTrue(page.findViewById(R.id.tasks).isShown());
            assertFalse(page.findViewById(R.id.game_frame).isShown());
            assertEquals("已停止任务", ((TextView) page.findViewById(R.id.status)).getText());
            assertEquals(0, page.getWindow().getAttributes().flags & WindowManager.LayoutParams.FLAG_SECURE);
        }
    }

    @Test public void interruptedSessionCannotInheritPreviousSuccess() {
        RemielleApp app = (RemielleApp) RuntimeEnvironment.getApplication();
        SharedPreferences prefs = app.settings();
        prefs.edit().putBoolean("pending", true).putString("result", "已确认进入街区").commit();
        app.onCreate();
        assertFalse(prefs.getBoolean("pending", true));
        assertTrue(app.status.contains("中断"));
        assertEquals(app.status, prefs.getString("result", ""));
        assertNull(app.preview);
        assertEquals(0, app.session);
    }
}
