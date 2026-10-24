# slides-build —— 离线幻灯片渲染器（主题 A）

```
node slides-build/render-slides.mjs <input.md> <output.html> [--check] [--pdf]
```

- **语法说明书**：`SLIDES-SPEC.md`（每个版式都有可复制样例，写底稿前必读）
- **主题样式**：`theme-a.css`（外置，渲染时读入并内联；底稿不许自带 `<style>`）
- 生成**单文件离线** HTML：KaTeX 公式与字体、图片全部 base64 内嵌，双击可开、零网络请求
- 页面 1280×720（16:9）。`←`/`→`/空格翻页，`f` 全屏，`g` 跳转
- `--check`：无头 Edge 量每页 `scrollHeight` vs `clientHeight` 与块公式横向出血，两个计数都应为 0
- `--pdf`：顺带用 `--print-to-pdf` 出 PDF，MediaBox 960×540，一页一屏

## 模式

| 参数 | 用途 |
| --- | --- |
| `?notes=1` | 显示逐页讲稿备注（`<!-- 备注: … -->`），默认隐藏、打印永远隐藏 |
| `?shot=1` | 单页截图模式：不缩放（1 CSS px = 1 截图 px），配合 `--force-device-scale-factor=2` 得 2560×1440 |
| `#n` | 直接跳到第 n 页 |

## 版式

`cover` `process` `formula` `bullets`（默认） `figure` `table` `closing`，另有 `appendix` 标记。
页首写 `<!-- layout: formula -->` 选择，细节见 `SLIDES-SPEC.md`。

## 样例

版式样例在 `SLIDES-SPEC.md` 正文里，每个版式一段，可直接复制成页。`pages/_demo/` 是开发期临时样例，
**不在交付内**（重跑 `node slides-build/build-deck.mjs` 不需要它）。要复现某版式，把 SPEC 里对应那段
存成 `pages/_试.md` 再渲染即可。
