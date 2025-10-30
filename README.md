# Snake Arena

经典贪吃蛇的浏览器实现，使用原生 HTML5 / CSS / JavaScript（Canvas 2D）构建，无需任何构建工具即可运行。

## 快速开始

- 直接在桌面环境双击 `index.html`，或右键选择默认浏览器打开。
- 使用 VS Code Live Server / `npx serve` 等轻量 HTTP Server，可获得自动刷新体验。

## 操作指南

- `↑ ↓ ← →` 或 `W A S D`：控制蛇的移动方向（无法瞬间反向）。
- `空格 / Enter`：开始或继续游戏。
- `P`：暂停/继续。
- `R`：重新开始当前回合。
- 顶部状态栏还提供：开始/暂停按钮、重新开始按钮、速度切换（慢/中/快）和音效开关。

## 游戏机制

- 默认网格为 20×15，画布逻辑尺寸 640×480，页面宽度 ≥1024px 时等比缩放。
- 吃到食物加 10 分并增长一节，撞墙或自撞触发 Game Over。
- 最高分存储在浏览器 `localStorage`，刷新后仍会保留。
- 主循环使用 `requestAnimationFrame` + 时间累积实现固定步长（6/10/14 格每秒）。

## 参数调整

- 修改速度：编辑 `game/engine.js` 中的 `SPEED_PRESETS` ，按需增删档位或调整 `stepsPerSecond`。
- 调整网格尺寸：在 `main.js` 创建 `GameEngine` 时传入的 `gridWidth` / `gridHeight`。
- 自定义颜色或布局：编辑 `styles.css`。

## 代码结构

- `index.html`：页面骨架、状态栏、控制按钮与画布。
- `styles.css`：深色主题样式与响应式布局。
- `main.js`：入口脚本；初始化引擎、渲染器与输入管理，驱动主循环。
- `game/engine.js`：核心逻辑（状态机、碰撞检测、得分、食物刷新、音效事件）。
- `game/render.js`：Canvas 渲染层，负责绘制网格、蛇与食物。
- `game/input.js`：键盘与按钮监听，分发操作。
- `game/storage.js`：高分的持久化读写封装。

## 浏览器兼容

现代桌面浏览器（Chromium、Firefox、Safari 15+）均可运行。若启用了严格隐私模式导致 `localStorage` 被禁用，游戏仍可进行但最高分不会保存。

祝玩得愉快，欢迎在此基础上继续拓展新玩法！🎮
