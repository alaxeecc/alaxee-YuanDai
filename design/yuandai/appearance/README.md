# 远黛 · 视觉体系（appearance）

> 2026-12-08 建立。她的形象、模型、动画、渲染、提示词的**规范与真相**都放这里；
> 大图、glb、LoRA、UE 成片这些二进制资产放公开仓库 **`alaxeecc/yuandai-visual-lab`**（公开 = 可读，**不 = 授权分发**；她的形象是用户的私人财产）。
> 品牌层（图标 / logo / 字体 / 时段图标）在 [`design/alaxee-kit/`](../../alaxee-kit/)，两件事的分工：**alaxee-kit = 远黛这个产品怎么看起来**，**appearance = 远黛这个人本人长什么样**。

## 单一真相源（哪个东西只有一个家）

| 东西放哪 | 内容 | 规矩 |
|---|---|---|
| `design/yuandai/appearance/`（本目录，本仓库） | 文字档案：设定、提示词、工作流、模型清单、实验LOG | 只放文本，永远不超过几百 KB |
| [`design/yuandai/look/`](../look/)（本仓库） | 选脸历史：每一轮抽卡、他的反馈原话、建模底图、LOOK 迭代 | 只增不改，选脸过程的档案，不搬走 |
| ~~yuandai-visual-lab（公开仓库）~~ **双仓方案已废弃（12-09 他裁定）** | 视觉资产（参考图、turnaround、UE/ComfyUI 成片、小的 LoRA 清单）**全部放本私有仓库**；超大文件（>100MB 或成批 raw 图）走 GitHub Releases，**不进 git** | 公开仓 `alaxeecc/yuandai-visual-lab` 保留空 README，需要时再建用 |
| `docs/UE5.md`、`docs/WORLD.md`、`docs/VOICE.md` | UE5/MetaHuman 接线、小世界协议、语音 | 实现细节，不搬进来 |

**两层互查：** 本文件和 `character/`、`models/MANIFEST.md` 里凡是指向 visual-lab 的内容，都带 `todo:` 或 `pin@<commit>` 标记——等 lab 里有东西了，把 commit hash 钉上去，避免“指针腐烂”。

## 怎么用

1. **改她之前先改档案**：想换头发/妆造/衣服，先改 `character/*.md`，再出图；出过的图只有进了 `look/`（历史）或 lab 的 `references/approved/`（定稿）才算数。
2. **提示词改一处**：`prompts/prompts.yaml`，带 `version` 字段，改就是加新版本、不覆盖旧版本。
3. **模型**：`models/MANIFEST.md` 只记清单（来源/许可证/sha256/用途）；**权重文件不进任何 git**（GitHub 单文件 100MB 硬限制，且仓库永远变胖）。
4. **实验**：`experiments/LOG.md` 只收一句话结论 + 缩略图（<200KB）；全尺寸原图进 lab 或留本机。

## 不可进任何仓库的东西

- 米哈游《BSide: Olivia Lin》的林离参考截图（**版权是米哈游的**；`look/PREFERENCES.md` 已有此红线，lab 的 `RULE.md` 再写一遍）——理解喜好用，不进仓库、不照着生成她的脸。
- 任何真人照片（她的建模底图全部为生成图；若将来 LoRA 训练素材含真人照片，那些图不进 git、不进 lab、不公开）。
- `.env`、Key、token——永远不进。
- LoRA / 底模权重——进 visual-lab 的 Releases 或留本机，不进 git。

## 双仓方案废弃说明（12-09 裁定）

他说得对：双仓对他毫无意义——『以后可能做默认资源/公开分发这个不考虑，如果需要再建就是了，又不麻烦，就放你这里吧』。所以：

- 她的定稿图、turnaround、UE/ComfyUI 成片、模型清单，**全部存在本私有仓库**（`design/yuandai/` 下）；
- 超大文件（>100MB 或成批 raw）走 **GitHub Releases**（本仓库或 yuandai-releases 的 Release 附件），不进 git；
- 公开的 `yuandai-visual-lab` 保留空壳（只有 README 和他的 Initial commit），需要时再建，不麻烦；
- 原 `lab-scaffold/` 脚手架已删除（2026-12-09，同一 PR）。

## 目录

```
appearance/
├─ character/      # 她本人：profile（完整设定）、face、hairstyle、body；canon-2026-12.md = 两版并存状态（KR 1 他满意沿用 + 主提示词备选）
├─ prompts/        # 提示词与版本（prompts.yaml 带版本、outfits.yaml 换装预设、master-prompt.txt 他的主提示词原文照录 + 说明）
├─ workflows/      # ComfyUI 工作流（JSON 放这里；跑通流程见 workflows/README.md）
├─ models/         # MANIFEST.md（模型清单，不含权重）
├─ experiments/    # LOG.md（抽卡轮次一句话索引 → look/ 看全文）
└─ README.md      # 你现在看的
```
