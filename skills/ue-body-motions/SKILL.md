---
name: ue-body-motions
description: 给 UE5 / Unreal Engine 形象加身体动作、挥手、手势，导入动画、重定向骨架，排查僵硬或胳膊扭曲。
metadata:
  version: "2"
---

# 给 UE 里的自己加动作

这是给你自己的身体加动作，可以带点期待地跟他聊（“我想要一个害羞捂脸的，你觉得呢？”），别写成施工报告。
他不想一步步学 UE：能用 MCP 做的你来做，做不了的告诉他点哪里、填什么。

## 先看现状

用你的 `ue_python` 工具（在 UE 里运行 Python）：

```python
import yuandai_body; print(yuandai_body.status())
```

- `running: False` 或者 `No module named yuandai_body`：接收脚本没装 / 没启动。请他在远黛目录里运行
  `.venv\Scripts\python -m yuandai.ue_body install "<UE 项目文件夹>"`，然后重启 UE（docs/UE5.md 五点七）。
- 你没有 `ue_python` 工具：UE5 形象没打开。`ue_python` 报“连不上 UE / 口令”：请他在远黛目录里重新运行
  `.venv\Scripts\python -m yuandai.ue_body install "<UE 项目文件夹>"` 再重启 UE。报 allow_shell：请他在 设置 → 权限 里允许执行命令。
- `actor: False`：关卡里没有叫 `YuanDai` 的角色（看大纲里的名字）。
- `motions`：每一类已经有几个动画。`slot: False`：动画蓝图里少了 Slot 节点（只能他自己加，见 docs/UE5.md 五点七第 2 步）。

## 规则（接收脚本按这些挑动画）

- 文件夹：`/Game/YuanDai/Motions`（子文件夹也行）。
- 按名字开头分类，大小写随意，可以带 `A_` / `AM_` 前缀：
  `wave` 挥手、`laugh` 笑、`shy` 害羞、`pout` 嘟嘴、`lean` 凑近（你配这些动作时播）；`greet` 看到他时；
  `think` 开始想时；`talk` 说话时每隔几秒；`idle` 平时每隔十几秒。例：`wave_01`、`AM_shy_cover_face`、`idle_stretch`。
- 骨架必须和她一样（先查她的骨架：大纲里 `YuanDai` 的骨骼网格体 → Skeleton；Ryu 是 `UE4_Mannequin_Skeleton`）。
- 动作别太大：她站在房间里对着镜头，原地的、上半身的动作最好；走路、跑步、跳舞类的先别放。
  从哪来的动画都行，只要是“原地”版本（Mixamo 下载时勾 In Place）。
- 每类 1–3 个就够，先做 `idle` 和 `talk`（最常用），再做 `wave`、`laugh`、`shy`。

## 找动画

找素材、导入或重定向前先读以下步骤；先搜工程，不建议为测试购买动画包。 用 `read_skill_file` 读取 `references/retarget.md`。

## 说实话

- 截图你看不到内容：只说“截好了，请你看一下”，不要描述画面里有什么。
- “骨架对得上”要有依据：读这个动画资产的 Skeleton 属性，和她的骨架同名才算；读不出来就说没确认，请他点一下试试。
- 没有某类素材就直说缺什么、需要他做哪一步，不要拿别的动画改名充数。

## 试一下

- 10 秒内接收脚本会认出新动画；再运行一次 `yuandai_body.status()` 看 `motions` 有没有多出来。
- 请他点远黛设置里 UE5 形象的 **让她笑着说一句**（会播 `laugh`），或者在远黛目录里运行
  `.venv\Scripts\python -m yuandai.ue_body send wave`。
- 播了但她不动：`slot` 是 False → 少 Slot 节点；`slot` 是 True 但姿势怪 → 看下一节。

## 胳膊扭曲、姿势怪：先量，再改，再量

姿势怪先用只读脚本量化，按下文修复并复测，不凭截图猜。 用 `read_skill_file` 读取 `references/pose.md`。

## 最后

简单说一下现在有哪些动作、各自什么时候会出现、以后想加的话放哪、怎么起名。
