# 梦境日记 · 移动端响应式适配指南

> 适用范围：`frontend/`（React 18 + TypeScript + Vite + Tailwind CSS）。
> 本文档描述现行前端的移动端适配约定与实现现状。旧版基于 `app/static/css/*.css` + Jinja 模板的方案已随旧项目一并移除。

## 1. 技术约定（务必遵守）

- **统一使用 Tailwind 工具类**完成响应式适配，**不新增独立媒体查询 CSS 文件**。
- **断点只用 Tailwind 默认值**，不自定义断点：

  | 前缀 | 最小宽度 | 典型设备 |
  | --- | --- | --- |
  | （无） | 0 | 手机（默认移动优先） |
  | `sm:` | 640px | 大屏手机 / 竖屏平板 |
  | `md:` | 768px | 平板 |
  | `lg:` | 1024px | 桌面 |
  | `xl:` | 1280px | 大桌面 |

- **移动优先**：先写手机样式，再用 `sm:`/`md:` 递进覆盖。
- **设计令牌保持一致**：颜色与圆角/阴影来自 `tailwind.config.js` 的 `theme.extend` 与 `src/index.css` 的 `:root`，**不要随意改主题色**。
- 组件类集中在 `src/index.css` 的 `@layer components`：`.container-page` / `.card` / `.btn` / `.input-field` / `.form-label`。使用时以组合类书写，如 `className="btn btn-primary"`。

## 2. 全局基础（`index.html` + `src/index.css`）

- **视口**：`<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />`
  `viewport-fit=cover` 是使用 `env(safe-area-inset-*)` 安全区域变量的前提（iOS 刘海屏 / PWA 独占模式）。
- **防止 iOS 聚焦缩放**：所有表单控件字号不得小于 16px。`.input-field` 已是 `text-base`；自定义 `textarea` / `input` 用 `text-base sm:text-sm` 写法，保证手机端 16px、桌面端更紧凑。
- **点击高亮**：`body` 设置 `-webkit-tap-highlight-color: transparent`，避免移动端点击出现灰色块。
- **安全区域**：
  - Header：`pt-[env(safe-area-inset-top)]`
  - Footer 底部版权行：`pb-[env(safe-area-inset-bottom)]`

## 3. 触摸目标（≥44×44px）

Apple HIG / Material 均建议可点击元素最小 44×44px。判断标准是**可点击热区**，不一定是视觉尺寸。

实现手法：

- 显式尺寸：`h-11 w-11`（44px）用于图标按钮、强度选择等。
- 视觉小但热区大：用伪元素扩大热区而不改变外观，例如开关按钮追加 `relative before:absolute before:-inset-3 before:content-['']`。
- `.btn` 基类为 `px-5 py-2.5` + 默认行高，实际高度约 45px，通常已达标；仅在显式设了更小高度时才需要处理。

## 4. 现有响应式能力（已实现，作为参考范式）

| 位置 | 文件 | 处理方式 |
| --- | --- | --- |
| 全站布局 | [Layout.tsx](file:///d:/MyProjects/dream_diary/frontend/src/components/Layout.tsx) | `md:` 断点切换桌面导航 / 汉堡菜单；Footer 四列 `grid-cols-1 sm:grid-cols-2 lg:grid-cols-4` |
| 落地页 | [Landing.tsx](file:///d:/MyProjects/dream_diary/frontend/src/pages/Landing.tsx) | Hero `py-20 md:py-28`、卡片 `p-10 md:p-14`、标题 `text-3xl md:text-5xl`、特性 `grid-cols-1 md:grid-cols-3`、按钮 `flex-col sm:flex-row` |
| 记录向导 | [Record.tsx](file:///d:/MyProjects/dream_diary/frontend/src/pages/app/Record.tsx) | 情绪网格 `grid-cols-2 sm:grid-cols-4` |

## 5. 页面适配清单

各受保护页面统一使用 `max-w-2xl mx-auto` 内容宽度，移动端主要处理「过大留白」与「窄屏挤压」。

### 5.1 通用
- 页面外层纵向留白：`py-16` → `py-10 md:py-16`
- 卡片内边距：`p-6` → `p-4 sm:p-6`；`p-8` → `p-4 sm:p-8`；占位/空态 `p-10` → `p-8 sm:p-10`
- 按钮组：窄屏全宽堆叠，宽屏恢复行内 → 容器 `flex flex-col gap-3 sm:flex-row`，按钮 `w-full sm:w-auto`

### 5.2 Dashboard
- 欢迎区按钮组窄屏全宽。
- 梦境卡片（`DreamCard`）内边距 `p-4 sm:p-6`。
- 数据控制卡片按钮 `w-full sm:w-auto`。

### 5.3 Analysis
- 分区卡片 `Section` 内边距 `p-4 sm:p-6`。
- 追问输入行：窄屏 `flex-col`（输入框在上、发送按钮在下且全宽），`sm:` 起恢复 `flex-row` 且按钮底部对齐。
- 反馈按钮组 `flex flex-wrap gap-3`。

### 5.4 Community
- 卡片（`CommunityCardView`）内边距 `p-4 sm:p-6`；互动栏 `flex flex-wrap gap-x-4 gap-y-2`。
- `Modal` 内容区 `p-4 sm:p-6`，`max-h-[85vh] overflow-y-auto`。
- 详情评论输入行：窄屏纵向堆叠、提交按钮全宽。

### 5.5 Record
- 步骤指示器：`flex-wrap` + 缩小内边距/连接线（`px-3 sm:px-4`、`w-4 sm:w-6`），避免 320px 溢出。
- 情绪强度按钮：`h-11 w-11`（44px）。
- 分享开关：视觉尺寸不变，用 `before:-inset-3` 扩大热区至 44px。
- 向导卡片 `p-4 sm:p-8`。

## 6. 模态与弹窗

- 遮罩：`fixed inset-0 z-50 flex items-center justify-center p-4`。
- 面板：`w-full max-w-lg card bg-white p-4 sm:p-6 max-h-[85vh] overflow-y-auto`。
- 键盘可达：`role="dialog"` + `aria-modal="true"`，Esc 关闭。

## 7. 无障碍与可用性

- 图标按钮必须有 `aria-label`（如汉堡菜单 `${t('nav.openMenu')}`）。
- 开关用 `role="switch"` + `aria-checked`；选择类按钮用 `aria-pressed`。
- 尊重系统「减弱动画」：遵循 `prefers-reduced-motion`（Tailwind 的 `motion-reduce:` 变体）。
- 焦点可见：交互元素保留 `focus:ring-2 focus:ring-primary-*`。

## 8. PWA 与安全区域

- `manifest.webmanifest` 提供可安装性；`theme-color` 为 `#6b5ddb`。
- 独占模式下用 `env(safe-area-inset-*)` 避让刘海与底部横条（见第 2 节）。

## 9. 测试建议

- **设备宽度**：320 / 360 / 375 / 390 / 414 / 768 / 1024px。
- **重点回归**：汉堡菜单开合、向导步骤切换、模态滚动、追问/评论输入不触发 iOS 缩放、横屏下无障碍滚动。
- **验证方式**：`npm run dev` 后用浏览器设备模拟；改动后跑 `npm run build` 确认类型与构建通过。

## 10. 待办与后续

- 手势导航（滑动返回 / 侧滑菜单）尚未实现。
- 离线缓存策略（Service Worker）与推送通知未实现。
