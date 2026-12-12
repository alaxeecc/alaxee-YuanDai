# 提示词库说明

- `prompts.yaml` 是唯一要改的文件；改提示词 = 加新版本，不覆盖旧条目。
- 抽卡记录（哪轮哪张被选中）不进这里；它在 [`../../look/PREFERENCES.md`](../../look/PREFERENCES.md)。
- 这里记的是**能再复现出同一张脸方向**的提示词与参数，不是审美笔记。

## 怎么新增一条

1. 先在 `../experiments/LOG.md` 记这次干什么（抽什么方向、几张）。
2. 跑出来满意后，把 prompt 原文 + 参数 + 尺寸写进 `prompts.yaml`，`status: draft`。
3. 同一条重复跑两次都能过脸型检验（正面/侧面/3-4）后，升 `tested` 并记 dispersion（seed 范围、出图数）。
4. 定稿（进了 `references/approved/` 或他点头要 A 这张）后升 `approved`。

## 已知缺口（不编，缺就空着）

- 抽卡各风格的实际正向原文没存——PREFERENCES 只记了选择结果，不含 prompt 文本。
- 定脸 KR 1 属于哪家模型（Kolors / Qwen-Image）没记。
- 身材 A 方向的组合提示词没生图实测（`status: draft`）。
