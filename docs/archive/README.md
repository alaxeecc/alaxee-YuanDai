# 归档索引（docs/archive/）

> 原则：**移档，不下盘**。`docs/archive/` 里的文件还在仓库里、还能搜到，只是挪出现行目录，免得接手的人把历史当现行。要复活某条，`git log --follow` 追回去。
> 废案怎么归档的完整契约见 `docs/DEV_MAP.md` 底部「归档一条废弃路线」。

| 文件 | 原位置 | 移入时间/原因 | 现行位置 |
|---|---|---|---|
| `DEVELOPMENT_ROADMAP.md` | `docs/` | 2026-12-02 被 `docs/PLAN_2026-12.md` 取代（P0–P? 能力建设路线，只作历史记录） | `docs/PLAN_2026-12.md` |
| `NEXT_STEPS.md` | `docs/` | 2026-12-02 被 `docs/PLAN_2026-12.md` 取代（“赚到真钱”后，其余方向冻结） | `docs/PLAN_2026-12.md` |
| `PLAN_ONLINE_STARMAP_MOOD.md` | `docs/` | 2026-12-04 DSH 五插件的星图心情方案，讨论后没走这条路 | —（星图/情绪现在散在 `yuandai/starmap.py`、`yuandai/mood.py`；心情线未接） |
| `PROJECT_STATE_2026-11.md` | `PROJECT_STATE.md` 底部 | 2026-12-04 主人说进度文件太长（11 月的 137 条，原文件 145KB→16KB） | `PROJECT_STATE.md` |
| `PROJECT_STATE_2026-12-early.md` | `PROJECT_STATE.md` 中部 | 2026-12-08 他说仓库整体梳理干净（12-02～12-05 段） | `PROJECT_STATE.md` |
| `her-notes/` | `docs/` | 2026-12-06 #305 清理时远黛她写的四份文档挪进来（按主人许可） | — |
| `2026-12/SELF_IMPROVEMENT.md` | `docs/SELF_IMPROVEMENT.md` | 2026-12-09 清理：已停用的第一版自我改进（2026-11-28 停用：要按钮、要点批准、“过于死板”），教训都在文件里 | 现行机制：`docs/EVOLVE.md` + `docs/EVOLVE_ROADMAP.md` |

2026-12-09 同批删掉的（**不入档，只留 git 历史**）：`design/ui/icon-concepts/`（6 个图标方向候选，3.1M）、`design/ui/icon-yuanshan/{svg_v15/,make_v15.py,preview_v15.png}`（桌面图标 v15，12-04 “先放一放”，零引用）、`design/ui/mockups/v2/`（改版诊断草图——REDESIGN.md 自己判词：结构像工具软件）。要看去 `git show <hash>` 或检索历史 `03a65f7` 及以前。
