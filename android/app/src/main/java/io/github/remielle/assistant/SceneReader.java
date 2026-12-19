package io.github.remielle.assistant;

import android.content.res.Resources;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;

final class SceneReader {
    private final GameRecognizer recognizer;
    private final byte[] gray = new byte[GameWindow.WIDTH * GameWindow.HEIGHT];
    private final int[] line = new int[GameWindow.WIDTH];
    int guideX, guideY;

    SceneReader(Resources res) {
        recognizer = new GameRecognizer(
            load(res, R.drawable.title_check), load(res, R.drawable.title_settings),
            load(res, R.drawable.title_notice), load(res, R.drawable.street_guide),
            load(res, R.drawable.street_menu), load(res, R.drawable.street_map),
            load(res, R.drawable.guide_battery), load(res, R.drawable.guide_back));
    }

    private static PatchMatcher load(Resources res, int id) {
        Bitmap bmp = BitmapFactory.decodeResource(res, id);
        int w = bmp.getWidth(), h = bmp.getHeight();
        int[] pixels = new int[w * h];
        bmp.getPixels(pixels, 0, w, 0, 0, w, h);
        bmp.recycle();
        return new PatchMatcher(pixels, w, h);
    }

    Flow.Scene detect(Bitmap frame) {
        int lights = 0, darks = 0;
        for (int y = 0; y < GameWindow.HEIGHT; y++) {
            frame.getPixels(line, 0, line.length, 0, y, line.length, 1);
            int offset = y * line.length;
            for (int x = 0; x < line.length; x++) {
                int c = line[x];
                int value = ((c >> 16 & 255) + 2 * (c >> 8 & 255) + (c & 255)) / 4;
                gray[offset + x] = (byte) value;
                if (value > 80) lights++;
                if (value < 60) darks++;
            }
        }
        Flow.Scene result = recognizer.detect(gray, lights >= 6000 && darks >= 6000);
        guideX = recognizer.guideX;
        guideY = recognizer.guideY;
        return result;
    }

    static Flow.Scene preview(Bitmap frame) {
        int lights = 0, darks = 0;
        for (int y = 8; y < frame.getHeight(); y += 16) {
            for (int x = 8; x < frame.getWidth(); x += 16) {
                int c = frame.getPixel(x, y);
                int value = ((c >> 16 & 255) + 2 * (c >> 8 & 255) + (c & 255)) / 4;
                if (value > 80) lights++;
                if (value < 60) darks++;
                if (lights >= 24 && darks >= 24) return Flow.Scene.OTHER;
            }
        }
        return Flow.Scene.BLANK;
    }
}
