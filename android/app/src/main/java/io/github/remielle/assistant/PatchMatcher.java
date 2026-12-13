package io.github.remielle.assistant;

/** 在局部区域计算归一化相关。按每一档缩放后的像素中心预计算 12×12 采样点。 */
final class PatchMatcher {
    private static final int N = 12, COUNT = N * N;
    private static final int[] SCALES = {67, 75, 60, 84, 94};
    private final Scale[] scales = new Scale[SCALES.length];

    PatchMatcher(int[] pixels, int w, int h) {
        int[] gray = new int[w * h];
        for (int i = 0; i < gray.length; i++) {
            int c = pixels[i];
            gray[i] = ((c >> 16 & 255) + 2 * (c >> 8 & 255) + (c & 255)) / 4;
        }
        for (int i = 0; i < SCALES.length; i++) {
            scales[i] = new Scale(gray, w, h, SCALES[i]);
        }
    }

    private static final class Scale {
        final int width, height;
        final int[] offsets = new int[COUNT];
        final double[] kernel = new double[COUNT];

        Scale(int[] pixels, int w, int h, int percent) {
            width = Math.round(w * percent / 100f);
            height = Math.round(h * percent / 100f);
            double sum = 0, variance = 0;
            for (int i = 0; i < COUNT; i++) {
                int x = ((2 * (i % N) + 1) * width) / (2 * N);
                int y = ((2 * (i / N) + 1) * height) / (2 * N);
                offsets[i] = y * GameWindow.WIDTH + x;
                double sx = (x + .5) * w / width - .5, sy = (y + .5) * h / height - .5;
                int x0 = (int) sx, y0 = (int) sy;
                int x1 = Math.min(w - 1, x0 + 1), y1 = Math.min(h - 1, y0 + 1);
                double fx = sx - x0, fy = sy - y0;
                double upper = pixels[y0 * w + x0] * (1 - fx) + pixels[y0 * w + x1] * fx;
                double lower = pixels[y1 * w + x0] * (1 - fx) + pixels[y1 * w + x1] * fx;
                sum += kernel[i] = upper * (1 - fy) + lower * fy;
            }
            for (int i = 0; i < COUNT; i++) {
                kernel[i] -= sum / COUNT;
                variance += kernel[i] * kernel[i];
            }
            if (variance < 1) throw new IllegalArgumentException("无效的游戏模板");
            double norm = Math.sqrt(variance);
            for (int i = 0; i < COUNT; i++) kernel[i] /= norm;
        }

        double correlation(byte[] frame, int x, int y) {
            int base = y * GameWindow.WIDTH + x;
            int sum = 0, square = 0;
            double dot = 0;
            for (int i = 0; i < COUNT; i++) {
                int c = frame[base + offsets[i]] & 255;
                sum += c;
                square += c * c;
                dot += c * kernel[i];
            }
            double norm = square - (double) sum * sum / COUNT;
            if (norm < COUNT * 144 || dot <= 0 || dot * dot < .16 * norm) return 0;
            return dot / Math.sqrt(norm);
        }
    }

    record Hit(int x, int y, double score) {}

    Hit find(byte[] frame, int left, int top, int right, int bottom, double threshold) {
        Hit best = null;
        for (Scale scale : scales) {
            int maxX = right - scale.width, maxY = bottom - scale.height;
            for (int y = top; y <= maxY; y += 2) {
                for (int x = left; x <= maxX; x += 2) {
                    double coarse = scale.correlation(frame, x, y);
                    if (coarse < .4) continue;
                    // 只在相似的区域补查奇数坐标，避免把整帧扫描开销增加四倍。
                    for (int v = Math.max(top, y - 1); v <= Math.min(maxY, y + 1); v++) {
                        for (int u = Math.max(left, x - 1); u <= Math.min(maxX, x + 1); u++) {
                            double score = (v == y && u == x) ? coarse : scale.correlation(frame, u, v);
                            if (score <= threshold) continue;
                            threshold = score;
                            best = new Hit(u + scale.width / 2, v + scale.height / 2, score);
                            if (score > .999) return best;
                        }
                    }
                }
            }
        }
        return best;
    }
}
