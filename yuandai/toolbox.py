"""她的工具箱：哪些工具一直在手边、哪些收在组里、什么时候该拿哪个（顶级 Agent 第 3 条“工具瘦身”）。

他 12-06 说：“她得自己知道什么选什么”。所以不是程序按情境替她挑工具，而是：
- 常用的二十个以内一直在她的工具列表里（READY 以外的内置工具都收进下面的组）；
- 收起来的每一组在系统提示里写一行：组里有什么、什么时候用（GROUPS）——她自己看、自己决定打开哪组；
- 几种容易拿错的（找文件三个、上网三种、命令前台 / 后台、四种“记下来”），写一段“怎么选”（CHOOSE）。
她知道名字直接调用收起来的工具也行：程序照做，顺手把那组打开（下一步就看得到参数）。

为什么收：每问一次模型都要把全部工具说明发一遍。12-06 新装的她有 44 个工具、两万两千多字，本机模型每次冷启动都要先读完；
云端免费模型按字数限速；说明越多越容易拿错（docs/TOP_AGENT.md 第 3 条）。
收哪些按云端 14 天真实调用次数定（12-06 查的）：run_command 1813 次、read_file 858、web_search 443……一直在手边；
start_command 20 个任务、search_chats 10 个、draw_image 5 个、call_him 不到 4 个……收起来。
"""
from __future__ import annotations

# 收起来的内置工具：组名 → (什么时候用, [工具名])。没写在这里的内置工具一直在列表里。
# 做项目的她（ventures.register_worker_tools）用的 venture_log / flip_* 不在这里：那是她做项目时的主要工具，一直在手边。
GROUPS: dict[str, tuple[str, list[str]]] = {
    "后台命令": ("要跑好几分钟的命令（装依赖、编译、长测试、开服务）放到后台跑、回头看输出、停掉；"
                 "run_command 跑太久自己转到后台后，也用这里的 check_command 看", ["start_command", "check_command", "stop_command"]),
    # 12-07：派出去查（research）要一直在手边，二十个装不下——set_reminder 云端 14 天只用了 3 次，收进这组
    "提醒和答应的事": ("到点提醒他（set_reminder）；看一看、取消已经定下的提醒和答应他以后做的事（答应新的用 promise_later，它一直在）",
                       ["set_reminder", "list_reminders", "cancel_reminder", "cancel_later"]),
    "翻以前的记录": ("他问以前聊过什么、你说过什么、他最后怎么定的（search_chats）；一件事里前面读过的原文眼前只剩摘要了，"
                     "要说出里面的具体内容（task_recall，一个字都没丢）", ["search_chats", "task_recall"]),
    # 12-08 P0 并行子代理：新工具先收起来（按真实调用次数定去留，和 start_command 同规矩）；她点名直接调用也照做
    "分头干活": ("同时查/读几件互不相干的事、长任务想拆块：delegate 拆 1–3 件分头去干（只读助手并行跑、各交回一份报告，"
                 "一个任务最多派两轮；改文件跑命令动手的事不给它）", ["delegate"]),
    "提议和建议": ("向他提议一件事（建议、方案、“要不要我……”）或记录他对提议的答复时用 propose："
                 "拒绝过的不再提，除非写清这次变了什么", ["propose"]),
    "做文档": ("要给他做一份 Word / PDF / 表格文件时（写在回答里的一段字不用它）", ["make_document"]),
    "画画": ("他想要一张图（画画、头像、壁纸、插画），或者你想画点什么给他看", ["draw_image"]),
    "唱歌": ("他让你唱歌、点歌", ["sing"]),
    "技能": ("把这次摸索出的做法存成技能、或者看技能里附带的文件（用技能还是 load_skill，它一直在）",
             ["save_skill", "read_skill_file"]),
    "你自己的项目": ("看、开始、暂停你自己在做的项目（赚钱的路子、长期的事），改项目的规矩", ["list_ventures", "start_venture",
                                                                                  "venture_control", "venture_terms"]),
    "平台账号": ("要用他在某个平台（闲鱼、小红书……）的账号做事，或者给自己装一个开源工具：看装了什么、装上、拿掉", ["platform_status", "connect_platform",
                                                                                  "disconnect_platform"]),
    "账号密码本": ("网站要登录时找他存过的账号密码（find_login），他给了新的账号密码就存进去（save_login）——密码只进这里",
                   ["find_login", "save_login"]),
    "修你自己": ("你自己的程序出了毛病（不是他的项目）：记下来让新版修好，或者看以前记过的", ["fix_myself", "my_fixes"]),
    "工作副本": ("在副本里改完他的项目：合并回去（workbench_finish）或者不要了（workbench_discard）",
                 ["workbench_finish", "workbench_discard"]),
    "怎么叫他": ("他让你换个叫法时（“以后叫我××”）", ["call_him"]),
}

# 常见的外部服务（MCP）：组名 → 什么时候用。没写的只列工具名。
MCP_WHEN = {
    "browser": "要登录、要点按钮填表、页面要等脚本才出来、要看页面长什么样时用浏览器；只要读一段公开的文字用 web_fetch 更快",
    "github": "看或改 GitHub 上的仓库、PR、Issue、Actions（他自己电脑上的代码用 read_file / run_command）",
    "windows": "操作他电脑上的桌面程序和窗口（点、打字、截图、看窗口里有什么）；只是跑命令用 run_command",
    "unreal": "在 Unreal 编辑器里做事",
    # 免费版只有 1 台：先看有没有再建；删了文件就没了，要先问他；exec 一次最多 10 分钟，久的放后台（nohup … > x.log 2>&1 &）
    "instabox": ("你自己的 Linux 云电脑：他电脑上没有的、装了会弄乱他电脑的、要跑很久的、要 Linux / Docker / 安卓的放那里做。"
                 "只有 1 台：先 list_machines，没有才 create_machine；用完 suspend_machine；delete_machine 会把文件全删掉，先问他。"
                 "exec 一次最多 10 分钟，久的用 nohup 放后台、写日志再回头看"),
}

# 容易拿错的几种：一行一种，只放她手边真有的（ToolRegistry.lazy_prompt 按工具在不在过滤）
CHOOSE = [
    (("find_files", "search_files", "list_files"),
     "找文件：知道文件名（或一部分）用 find_files；要找哪个文件里写了某句话用 search_files；看一个文件夹里有什么用 list_files。"),
    (("web_search", "web_fetch"),
     "上网：不知道网址先 web_search；有网址、只要读页面上的文字用 web_fetch{browser}。"),
    (("web_fetch", "research"),
     "要读好几个网页才能答的（调研、比较、找资料）：用 research 派出去查，网页原文不进你的上下文、只交回报告（标了 ⚠️ 的没核对上，"
     "要用先自己读原文确认）；只查一个事实、或者知道看哪一页，直接 web_search / web_fetch。"),
    (("run_command", "start_command"),
     "命令：几十秒能跑完的用 run_command；要跑好几分钟的用 start_command 放到后台（后台命令组）。"),
    (("research", "delegate"),
     "要拆开分头干的：几件互不相干的事同时查/读、或者长任务想拆块，用 delegate 拆 1–3 件派出去（只读助手并行、各交回报告）；"
     "只查网页且要核对原文的用 research。"),
    (("remember", "task_note", "promise_later", "set_reminder"),
     "记下来：关于他的、以后一直用得上的用 remember；这件事做到哪了用 task_note；答应他以后去做的用 promise_later；"
     "到点提醒他用 set_reminder（提醒和答应的事组）。"),
]


# 这些工具的结果是程序自己说的话（不是文件内容、网页、命令输出），里面点名的收起来的工具要打开（ToolRegistry.open_mentioned）。
# 读文件、搜文件、上网、外部服务的结果不看：她改自己的代码时读到 tools.py，不能把所有组都打开。
PROGRAM_TALK = {"edit_file", "write_file", "make_document", "start_command", "check_command"}
# run_command 只看转到后台的那种（“命令跑了……转到后台接着跑，用 check_command 看”）
HANDED_OFF = "转到后台"

BROWSER_HINT = "；要登录、点按钮、看页面样子用浏览器（browser 组）"


def group_of(name: str) -> str:
    """内置工具收在哪一组（一直在手边的是 ""）。"""
    for g, (_when, names) in GROUPS.items():
        if name in names:
            return g
    return ""


__all__ = ["GROUPS", "MCP_WHEN", "CHOOSE", "BROWSER_HINT", "PROGRAM_TALK", "HANDED_OFF", "group_of"]
