package io.github.remielle.assistant;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** 仅接受独立显示器的当前活动，拒绝默认屏、历史任务和相似包名。 */
final class GameWindow {
    static final String PACKAGE = "com.miHoYo.Nap";
    static final int WIDTH = 1280, HEIGHT = 720;
    private static final Pattern DISPLAY = Pattern.compile("^[ \\t]*Display #(\\d+)\\b.*", Pattern.MULTILINE);
    private static final Pattern RESUMED = Pattern.compile(
        "^\\s*(?:topResumedActivity|mResumedActivity|ResumedActivity)\\s*[:=]\\s*(.*)");
    private static final Pattern GAME = Pattern.compile(
        "ActivityRecord\\{[^\\s}]+\\s+u\\d+\\s+" + Pattern.quote(PACKAGE) + "/");

    static boolean hasDisplayList(String activities) {
        return DISPLAY.matcher(activities).find();
    }

    static boolean alreadyOpen(String activities) {
        return GAME.matcher(activities).find();
    }

    static boolean focused(String activities, int target) {
        if (target <= 0) return false;
        boolean inDisplay = false;
        for (String line : activities.split("\n")) {
            Matcher match = DISPLAY.matcher(line);
            if (match.matches()) {
                if (inDisplay) return false;
                inDisplay = Integer.toString(target).equals(match.group(1));
                continue;
            }
            if (!inDisplay) continue;
            if (line.trim().startsWith("Resumed activities") || line.startsWith("ACTIVITY MANAGER")) return false;
            Matcher active = RESUMED.matcher(line);
            if (active.matches()) return GAME.matcher(active.group(1)).lookingAt();
        }
        return false;
    }

    static boolean fresh(long capturedAt, long now) {
        return capturedAt >= 0 && now >= capturedAt && now - capturedAt <= 2000;
    }

    static boolean guideArea(int x, int y) {
        return x >= 920 && x <= 1140 && y >= 15 && y <= 90;
    }
}
