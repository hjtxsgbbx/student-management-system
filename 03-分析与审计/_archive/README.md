# 归档（勿用于交付）

| 文件 | 是什么 | 为什么还留着 |
|---|---|---|
| `项目演示-成绩管理系统.v1-旧架构.html` | 第一版演示：`100vh` + `scroll-snap` 滚动分页，Swiss Modern 配色 | 对照用。它的分页/缩放会随窗口重排，踩过 4 个 bug 才修好；现行版本改用官方 fixed-stage |
| `build_deck.v1-旧架构.py` | 生成上述 v1 的脚本 | 同上，仅作对照 |

**现行版本**：`03-分析与审计/项目演示-成绩管理系统.html`，
由 `backend/tools/build_deck_stage.py` 生成，校验用 `backend/tools/verify_deck.py`。
