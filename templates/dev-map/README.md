# dev-map · 开发树模板（怎么套到任何仓库）

> 出处：远黛仓库 `docs/DEV_MAP.md`（2026-12-09 落地，从 git log + 文档回填）。这个目录是它的**可复用骨架**。
> 适用：任何用 git + 一些文档的仓库，想有一份长期有效的「开发进度主干」，一眼看到什么做完了、什么卡在等决定、什么废弃了。

## 三个文件

| 文件 | 干嘛 |
|---|---|
| `DEV_MAP.md` | 目标仓库里 `docs/DEV_MAP.md` 的起始内容（图例 + mermaid 主干骨架 + 六种状态 + 更新契约 + 归档说明） |
| `AGENTS.snippet.md` | 粘贴进目标仓库的 `AGENTS.md`（或 `CLAUDE.md`/`CONTRIBUTING.md`）的更新纪律，一段话 |
| `README.md` | 本文件：套用步骤和维护规则 |

## 套用步骤（约 15 分钟）

1. 把本目录的 `DEV_MAP.md` 复制到目标仓库 `docs/DEV_MAP.md`。
2. 把 `AGENTS.snippet.md` 的内容粘贴进目标仓库的 `AGENTS.md`（没有就用 `CLAUDE.md`）。
3. **回填**：`git log --format='%h %ad %s' --date=short | tac`，按「主干分支」认一遍，每个重要节点挂进树里：
   - 分不出分支没关系，先按 3–6 条主线切（比如 主线功能 / 基础设施 / 界面 / 文档与清理），每条挂 3–8 个节点；
   - 证据列写 commit hash / PR 号，不写「可能做了」。
4. 后面每条改动同提交更新树（AGENTS 纪律已经写死）。

## 什么样的节点不该进树

- 流水账（✅「改了个 typo」）。树是**主干**，不是日志——细节去 `git log` 和 `PROJECT_STATE.md`。
- 还没有影子的半个想法。先放脑子里或者 issue；要动才挂 ⬜。
- 依赖别人仓库的外部状态（比如线上服务挂没挂）——写 ⏸ + 等谁。

## 废弃一条路线的标准动作

1. 零引用的原型/草图/候选图：直接删（git 历史可找回）。
2. 文档：`git mv` 进 `docs/archive/<年月>/` + 在该仓 archive 索引加一行（原位置/原因/被谁取代）。
3. 树：节点标 🪓 + 日期 + 一句原因 + 复活方式（`git revert` 哪个提交）。
4. `git grep` 旧路径，链接改成新路径或「见 git 历史」。

## 现在就能用的：直接从 GitHub 拷这个目录（不用新建仓库）

2026-12-09 核验：Arena 的 GitHub 授权无法**新建**仓库，但对现有仓库都有 push/admin 权限。所以模板就放在本仓库里（main 分支），其他项目一条命令套用：

```bash
# 只拿模板文件到你的仓库（推荐）
git clone --depth 1 https://github.com/alaxeecc/alaxee-YuanDai.git /tmp/alaxee-yuan
mkdir -p 你的仓库/docs 你的仓库/scripts
cp /tmp/alaxee-yuan/templates/dev-map/DEV_MAP.md 你的仓库/docs/DEV_MAP.md
cp /tmp/alaxee-yuan/scripts/build_dev_map_html.py 你的仓库/scripts/
cd 你的仓库 && mkdir -p docs && python scripts/build_dev_map_html.py   # 生成 docs/DEV_MAP.html
# 或者一键拉模板目录：npx -y degit alaxeecc/alaxee-YuanDai/templates/dev-map dev-map
```

然后在目标仓库里按上面的「套用步骤」回填、贴 AGENTS 纪律、改主干即可。

## 将来再抽独立模板仓库（可选）

如果哪天 Arena 的 GitHub 授权扩大到所有仓库（或你建好空仓并授权），把这里的文件抽成独立仓库 `alaxee-dev-map-template` 设为 GitHub Template Repository，“Use this template” 一键开。抽取不依赖新决策，文件本来就在这儿。

抽取前至少验证三件：(1) 图例够不够用；(2) 60 节点上限怎么收割；(3) AGENTS 纪律在别家 agent 会话里是否真被遵守。
