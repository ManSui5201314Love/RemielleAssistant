package io.github.remielle.assistant;

import org.junit.Before;
import org.junit.Test;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import java.util.Arrays;
import java.util.Random;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import static io.github.remielle.assistant.Flow.Scene.*;
import static org.junit.Assert.*;

/** 从打包资源独立缩放、叠放到测试帧。只检验匹配器，不把合成样本当作手机实录。 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 34)
public class GameRecognizerTest {
    private static final int CHECK = R.drawable.title_check;
    private static final int SETTINGS = R.drawable.title_settings;
    private static final int NOTICE = R.drawable.title_notice;
    private static final int GUIDE_ICON = R.drawable.street_guide;
    private static final int MENU = R.drawable.street_menu;
    private static final int MAP = R.drawable.street_map;
    private static final int BATTERY = R.drawable.guide_battery;
    private static final int BACK = R.drawable.guide_back;
    private final byte[] frame = new byte[GameWindow.WIDTH * GameWindow.HEIGHT];
    private GameRecognizer reader;

    @Before public void setup() {
        reader = new GameRecognizer(load(CHECK), load(SETTINGS), load(NOTICE),
            load(GUIDE_ICON), load(MENU), load(MAP), load(BATTERY), load(BACK));
    }

    private Bitmap asset(int id) {
        return BitmapFactory.decodeResource(RuntimeEnvironment.getApplication().getResources(), id);
    }

    private PatchMatcher load(int id) {
        Bitmap img = asset(id);
        int w = img.getWidth(), h = img.getHeight();
        int[] pixels = new int[w * h];
        img.getPixels(pixels, 0, w, 0, 0, w, h);
        return new PatchMatcher(pixels, w, h);
    }

    private void put(int id, int left, int top, float scale) {
        Bitmap src = asset(id);
        int w = Math.round(src.getWidth() * scale), h = Math.round(src.getHeight() * scale);
        Bitmap img = Bitmap.createScaledBitmap(src, w, h, true);
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                int c = img.getPixel(x, y);
                frame[(top + y) * GameWindow.WIDTH + left + x] =
                    (byte) (((c >> 16 & 255) + 2 * (c >> 8 & 255) + (c & 255)) / 4);
            }
        }
    }

    @Test public void blackFlatOrNoisyFramesDoNotTriggerInput() {
        assertEquals(BLANK, reader.detect(frame, false));
        Arrays.fill(frame, (byte) 170);
        assertEquals(OTHER, reader.detect(frame, true));
        new Random(326).nextBytes(frame);
        assertEquals(OTHER, reader.detect(frame, true));
    }

    @Test public void titleMustHaveAllThreeAlignedIcons() {
        put(CHECK, 1200, 470, .67f);
        put(SETTINGS, 1200, 536, .67f);
        assertEquals(OTHER, reader.detect(frame, true));
        put(NOTICE, 1200, 594, .67f);
        assertEquals(TITLE, reader.detect(frame, true));
    }

    @Test public void streetPositionIsFromTheIconAndResetsWhenItDisappears() {
        put(MENU, 1196, 32, .75f);
        assertEquals(OTHER, reader.detect(frame, true));
        put(GUIDE_ICON, 974, 32, .75f);
        assertEquals(STREET, reader.detect(frame, true));
        assertEquals(992, reader.guideX, 2);
        assertEquals(48, reader.guideY, 2);
        assertEquals(BLANK, reader.detect(frame, false));
        assertEquals(-1, reader.guideX);
        assertEquals(-1, reader.guideY);
        Arrays.fill(frame, (byte) 0);
        put(MENU, 1196, 32, .75f);
        put(MAP, 1160, 230, .75f);
        assertEquals(STREET, reader.detect(frame, true));
        assertEquals(-1, reader.guideX);
    }

    @Test public void batteryAloneCannotConfirmGuide() {
        put(BATTERY, 1060, 26, .67f);
        assertEquals(OTHER, reader.detect(frame, true));
        put(BACK, 58, 16, .67f);
        assertEquals("battery " + load(BATTERY).find(frame,798,6,1196,94,.2) +
            " back " + load(BACK).find(frame, 24,0,142,86,.2), GUIDE, reader.detect(frame, true));
    }

    @Test public void onePixelOffsetKeepsButtonLocation() {
        put(MENU, 1197, 33, .67f);
        put(GUIDE_ICON, 975, 33, .67f);
        assertEquals(STREET, reader.detect(frame, true));
        assertEquals(991, reader.guideX, 1);
        assertEquals(47, reader.guideY, 1);
    }

    @Test public void delayedInputIsRejectedEvenIfTheGameStillHasFocus() {
        assertTrue(GameWindow.fresh(100, 2100));
        assertFalse(GameWindow.fresh(100, 2101));
        assertFalse(GameWindow.fresh(101, 100));
        assertFalse(GameWindow.fresh(-1, 100));
    }
}
