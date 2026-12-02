# 蕾米埃尔应用图标制作记录

- 日期：2026-12-02。
- 用途：蕾米埃尔小助手 0.25.0 的窗口、启动器与安装器图标。
- 方式：内置 `image_gen` 工具，生成模式，开启透明背景；未调用 CLI/API 备用方式。
- 参考 1：`official/01.gif` 第一帧，仅参考蕾米埃尔的角色身份与 Q 版特征。
- 参考 2：`hero-light.jpg`，仅参考角色身份、发型、羽饰与服装。
- 官方来源：[绝区零物料分享](https://www.taptap.cn/moment/829776654774569802?group_id=330333)。
- 成品：`app-icon.png`；仅做格式与尺寸转换后输出 `../logo.ico`，包含多尺寸图层。
- 原有六套动画 GIF 与看板娘交互未作为编辑对象。

## 最终提示词

```text
Use case: logo-brand. Asset type: production Windows desktop application icon for 蕾米埃尔小助手 / RemielleAssistant, no lettering. Both images are reference images for character identity only. Reference 1 is an official chibi of Remielle Dan from Zenless Zone Zero; reference 2 is her official wallpaper. Create ONE polished square app icon, 1024x1024, with genuinely transparent space outside a rounded-square lavender and pearl-white tile. The character must unmistakably be the SAME Remielle from these references: short pink bob with side-swept fringe, lavender ribbon/metal hair details, the white feather-like ornament near the right temple, warm pink eyes, and her distinctive white and pale-violet feathered outfit. Center a cute elegant chibi head-and-shoulders portrait filling most of the tile, friendly subtle smile and bright open eyes. Keep the hair silhouette and white feather ornament distinct. A few simplified pearl feather shapes behind her and a soft violet glow may support the portrait, but preserve a strong clean silhouette at 16, 24, 32 and 48 pixels. Professional anime illustration, crisp clean edge, soft cel shading, restrained palette of rose pink, cool lilac and ivory, deep purple outlines. No text, initials, numbers, watermarks, logos, generic star as the main symbol, extra characters, weapons, clutter, multiple icon variants or sheet. The existing animated mascot is not an edit target; this is a separate original application icon based on the references.
```
