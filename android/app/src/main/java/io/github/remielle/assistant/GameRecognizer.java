package io.github.remielle.assistant;

/** 只接受多个已对齐的界面标志。手册页的电量标志还需要上一步的点击记录。 */
final class GameRecognizer {
    private final PatchMatcher check, settings, notice, guide, menu, map, battery, back;
    int guideX, guideY;

    GameRecognizer(PatchMatcher check, PatchMatcher settings, PatchMatcher notice,
                   PatchMatcher guide, PatchMatcher menu, PatchMatcher map, PatchMatcher battery,
                   PatchMatcher back) {
        this.check = check;
        this.settings = settings;
        this.notice = notice;
        this.guide = guide;
        this.menu = menu;
        this.map = map;
        this.battery = battery;
        this.back = back;
    }

    Flow.Scene detect(byte[] gray, boolean visible) {
        guideX = guideY = -1;
        if (!visible) return Flow.Scene.BLANK;
        PatchMatcher.Hit gear = settings.find(gray, 1160, 502, 1274, 600, .80);
        if (gear != null) {
            PatchMatcher.Hit upper = check.find(gray, 1160, 436, 1274, 528, .78);
            PatchMatcher.Hit lower = notice.find(gray, 1160, 565, 1274, 654, .78);
            if (upper != null && lower != null && Math.abs(upper.x() - gear.x()) < 8
                    && Math.abs(lower.x() - gear.x()) < 8) return Flow.Scene.TITLE;
        }
        if (menu.find(gray, 1140, 4, 1278, 104, .79) != null) {
            PatchMatcher.Hit match = guide.find(gray, 920, 4, 1140, 106, .83);
            if (match != null) {
                guideX = match.x();
                guideY = match.y();
                return Flow.Scene.STREET;
            }
            if (map.find(gray, 1100, 188, 1260, 298, .82) != null) return Flow.Scene.STREET;
            return Flow.Scene.OTHER;
        }
        return battery.find(gray, 798, 6, 1196, 94, .85) != null
            && back.find(gray, 24, 0, 142, 86, .80) != null ? Flow.Scene.GUIDE : Flow.Scene.OTHER;
    }
}
