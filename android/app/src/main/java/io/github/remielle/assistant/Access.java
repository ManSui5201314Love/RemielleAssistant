package io.github.remielle.assistant;

import android.content.Context;
import android.content.pm.PackageManager;
import rikka.shizuku.Shizuku;

/** 不在启动时弹窗，只有用户点开始或主动授权才请求。 */
final class Access {
    static final String MANAGER = "moe.shizuku.privileged.api";
    static final int REQUEST = 207;

    enum State {
        MISSING("需要安装 Shizuku"), OFFLINE("等待 Shizuku 启动"),
        OLD("需要新版 Shizuku"), DENIED("需要授权"), ROOT("请用调试模式启动 Shizuku"),
        READY("Shizuku 已连接");
        final String label;
        State(String label) { this.label = label; }
    }

    static boolean installed(Context context, String pkg) {
        try {
            return context.getPackageManager().getApplicationInfo(pkg, 0).enabled;
        } catch (PackageManager.NameNotFoundException missing) {
            return false;
        }
    }

    static State check(Context context) {
        try {
            if (!Shizuku.pingBinder()) return installed(context, MANAGER) ? State.OFFLINE : State.MISSING;
            if (Shizuku.isPreV11() || Shizuku.getVersion() < 13) return State.OLD;
            if (Shizuku.checkSelfPermission() != PackageManager.PERMISSION_GRANTED) return State.DENIED;
            return Shizuku.getUid() == 2000 ? State.READY : State.ROOT;
        } catch (RuntimeException lost) {
            android.util.Log.w("Shizuku", "无法读取服务状态", lost);
            return State.OFFLINE;
        }
    }
}
