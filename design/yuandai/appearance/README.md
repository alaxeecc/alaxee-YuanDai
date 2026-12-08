# 远黛 · 视觉体系（appearance）

> 2026-12-08 建立。她的形象、模型、动画、渲染、提示词的**规范与真相**都放这里；
> 大图、glb、LoRA、UE 成片这些二进制资产放公开仓库 **`alaxeecc/yuandai-visual-lab`**（公开 = 可读，**不 = 授权分发**；她的形象是用户的私人财产）。
> 品牌层（图标 / logo / 字体 / 时段图标）在 [`design/alaxee-kit/`](../../alaxee-kit/)，两件事的分工：**alaxee-kit = 远黛这个产品怎么看起来**，**appearance = 远黛这个人本人长什么样**。

## 单一真相源（哪个东西只有一个家）

| 东西放哪 | 内容 | 规矩 |
|---|---|---|
| `design/yuandai/appearance/`（本目录，本仓库） | 文字档案：设定、提示词、工作流、模型清单、实验LOG | 只放文本，永远不超过几百 KB |
| [`design/yuandai/look/`](../look/)（本仓库） | 选脸历史：每一轮抽卡、他的反馈原话、建模底图、LOOK 迭代 | 只增不改，选脸过程的档案，不搬走 |
| `alaxeecc/yuandai-visual-lab`（公开仓库） | 定稿资产：`references/{face,body,approved}/`、`turnaround/`、`renders/`（UE/ComfyUI 成片）、`mesh/`（glb）、`models/`（>100MB 走 Releases，不进 git） | 占位脚手架在 [`lab-scaffold/`](lab-scaffold/)——Arena 的令牌没有写权限（2026-12-08 实测 403），由他本人推上去（步骤见 README 末尾） |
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

## 怎么把 lab-scaffold 推上 yuandai-visual-lab（他本人做）

Arena 的 GitHub 令牌对 `alaxeecc/yuandai-visual-lab` 没有写权限（2026-12-08 实测 git push → 403；`gh api` 读接口正常，因为它是公开仓库）。
在他的电脑上：

```powershell
git clone https://github.com/alaxeecc/yuandai-visual-lab.git
cd yuandai-visual-lab
copy <仓库>\design\yuandai\appearance\lab-scaffold\LAB-README.md README.md
copy <仓库>\design\yuandai\appearance\lab-scaffold\RULE.md RULE.md
copy <仓库>\design\yuandai\appearance\lab-scaffold\gitignore.txt .gitignore
mkdir references\face, references\body, references\approved, turnaround, renders, mesh, models
copy <仓库>\design\yuandai\appearance\lab-scaffold\models-README.md models\README.md
echo. > references\face\.gitkeep
echo. > references\body\.gitkeep
echo. > references\approved\.gitkeep
echo. > turnaround\.gitkeep
echo. > renders\.gitkeep
echo. > mesh\.gitkeep
echo. > models\.gitkeep
git add -A; git commit -m "初始化远黛视觉资产档案：公开仅为可读，非分发授权；定稿制 + 硬规则"; git push
```

推完告诉我，我把本文件里指向 lab 的每处都钉上 commit hash。往 lab 里**放她的图**是另一件事——每张都要他点头，指令由他发。

## 目录

```
appearance/
├─ character/      # 她本人：profile（完整设定）、face、hairstyle、body
├─ prompts/        # 提示词与版本（prompts.yaml + 说明）
├─ workflows/      # ComfyUI 工作流（JSON 放这里；跑通流程见 workflows/README.md）
├─ models/         # MANIFEST.md（模型清单，不含权重）
├─ experiments/    # LOG.md（抽卡轮次一句话索引 → look/ 看全文）
└─ README.md      # 你现在看的
```
