package io.github.remielle.assistant;

/** 只根据新采样的画面推进任务。点击成功不等于页面已经出现。 */
final class Flow {
    enum Goal { PREVIEW, STREET, GUIDE }
    enum Scene { BLANK, OTHER, TITLE, STREET, GUIDE }
    enum Action { WAIT, ENTER, OPEN_GUIDE, SUCCESS, TIMEOUT }
    static final long LIMIT_MS = 150_000;
    final Goal goal;
    final long started;
    private volatile Scene previous = Scene.BLANK;
    private long lastSample = -1;
    private volatile boolean entered;
    private volatile boolean opened;

    static Goal goalFrom(String raw) {
        for (Goal candidate : Goal.values()) {
            if (candidate.name().equals(raw)) return candidate;
        }
        return Goal.PREVIEW;
    }

    String waitMessage() {
        if (goal == Goal.PREVIEW) return "正在确认国服画面";
        if (opened) return "已点手册，等待确认页面";
        if (entered) return "已点进入游戏，等待街区画面";
        return goal == Goal.GUIDE ? "正在寻找快捷手册入口" : "正在识别登录页或街区";
    }

    String successMessage() {
        return switch (goal) {
            case PREVIEW -> "已确认国服画面";
            case STREET -> "已确认进入街区";
            case GUIDE -> "已确认打开快捷手册";
        };
    }

    String timeoutMessage() {
        if (opened) return "未能确认快捷手册已打开，任务超时";
        if (goal == Goal.GUIDE && previous == Scene.STREET) return "未找到稳定的快捷手册入口";
        if (entered) return "未能确认进入街区，请手动检查游戏登录和更新。";
        return "识别超时，请先手动登录、处理公告或更新，再重试。";
    }
    private Action terminal;
    private int previousX, previousY;

    Flow(Goal goal, long now) {
        this.goal = goal;
        started = now;
    }

    void breakSequence() {
        previous = Scene.BLANK;
        previousX = previousY = -1;
        lastSample = -1;
    }

    Action step(Scene scene, int x, int y, long now) {
        if (terminal != null) return terminal;
        if (now - started >= LIMIT_MS) return terminal = Action.TIMEOUT;
        boolean stable = scene == previous && lastSample >= 0
                && now - lastSample >= 420 && now - lastSample < 4500;
        boolean guideStable = GameWindow.guideArea(x, y) && GameWindow.guideArea(previousX, previousY)
                && Math.abs(previousX - x) < 6 && Math.abs(previousY - y) < 6;
        previous = scene;
        previousX = x;
        previousY = y;
        lastSample = now;
        if (!stable || scene == Scene.BLANK) return Action.WAIT;
        if (goal == Goal.PREVIEW) return terminal = Action.SUCCESS;
        if (!entered && !opened && scene == Scene.TITLE) {
            entered = true;
            return Action.ENTER;
        }
        if (scene == Scene.STREET) {
            if (goal == Goal.STREET) return terminal = Action.SUCCESS;
            if (!opened && guideStable) {
                opened = true;
                return Action.OPEN_GUIDE;
            }
        }
        if (goal == Goal.GUIDE && opened && scene == Scene.GUIDE) return terminal = Action.SUCCESS;
        return Action.WAIT;
    }
}
