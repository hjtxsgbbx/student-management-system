# 连续动效与教学洞察工作台实施计划

> **For agentic workers:** 按 superpowers:executing-plans 分任务实施；已获持续开发授权。代码改动必须经独立review，浏览器套件分进程。

**Goal:** 同时提升连续动画流畅度、视觉质量和教师工作流能力，以真实运行证据验收。
**Architecture:** 保留Spring Boot/MyBatis/原生JS；motion由单共享RAF与缓存图元驱动；看板用现有聚合API，本地筛选/比较/导出。
**Tech Stack:** Java17、Canvas2D、CSS、Python Playwright、H2/MySQL。
**Spec:** ../specs/2026-12-12-fluid-studio.md。

## Global Constraints

保留现有未提交改动；不操作18179共享预览、不改真实数据库。运行时无外部CDN。教师/学生可见范围及分数公布语义保持一致。范围完整通过后才完成goal。

## Review Focus

跨刷新率的轨迹速度；RAFID为0；系统reduce时停绘/恢复；低性能降级；筛选URL恶意输入；刷新迟到会话隔离；CSV公式；控制区不被动态层覆盖。

### Task 1: 基线与研究
- [x] 实测最终旧包RAF/绘制/长任务基线，保存场景截图。
- [x] 深读MDN/web.dev/开源看板官方资料并映射采用项。

### Task 2: 教学洞察功能
- [x] worker仅修改gradebook.js看板段、新board-studio.css、新board_studio_ui_test.py，先写红灯再开发。
- [x] 课程/状态/文本筛选、排序、比较视图、任务链接、URL状态、刷新、CSV及边界测试。

### Task 3: 动效与画面
- [x] 主线程修改atmosphere.js/css及新studio.css，测试先行移除30fps瓶颈、缓存、时间一致性。
- [x] 精修登录/概览构图、纸翼与轨迹、卡片反馈。
- [x] 同环境测量前后结果，失败或质量下降继续修。

### Task 4: 集成与交付
- [x] 接线index/runner；独立代码review修复。
- [x] H2及MySQL完整套件、文档与差异门禁。
- [x] 最终真实桌面/窄屏截图、视频/GIF及性能证据，更新预览/报告。
