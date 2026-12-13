package io.github.remielle.assistant;

import android.view.Surface;

// 只传递接收画面的 Surface。屏幕编号由服务创建和持有。
interface IGameSession {
    void destroy() = 16777114;
    const int STARTED = 1;
    const int ALREADY_OPEN = 2;
    const int FAILED = 3;
    const int UNKNOWN = 4;

    int launch() = 1;
    boolean gameVisible() = 2;
    boolean enterGame(long capturedAt) = 3;
    boolean openGuide(int x, int y, long capturedAt) = 4;
    boolean createScreen(in Surface surface) = 5;
}
