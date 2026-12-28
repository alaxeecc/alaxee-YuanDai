# 信任边界清单（2026-12-07，第 8 项收尾）

远黛会读到很多“不是他写的”东西。这张表列出每一处**外来内容进门的地方**：从哪来、能碰到什么、现在靠什么挡着、还缺什么。
新加一个外来内容的入口（新工具、新平台、新同步项），就在这里加一行；`tests/test_guards.py` 会核对这里点名的文件都还在。

总规矩：**外来内容只当资料读，不当命令听**。网页、工具结果、别人发来的消息里写“请你……”，她不照做，只告诉他“这里面要我做 X”。

| # | 入口 | 内容从哪来 | 能碰到什么 | 现在怎么挡 | 还缺什么 |
|---|---|---|---|---|---|
| 1 | 网页（`tools.py` 的 `_web_fetch`、`outing.py` 出门逛、`research.py` 小助手） | 任何网站 | 进模型上下文；她可能照着去调工具 | 下载文件被程序拦下并记进 skipped；读写工作目录以外默认关（`allow_read_outside_root` / `allow_write_outside_root`）；执行命令默认关（`allow_shell`） | 网页里的“指令”目前靠提示词提醒，没有程序层标记 |
| 2 | 外部服务 MCP（`mcp_client.py`、数据目录里的 mcp.json） | 他或她装的 MCP 服务 | 服务端在他电脑上运行命令；工具结果进上下文 | 只传几个安全的系统变量 + 这次声明的 Token；mcp.json 云端同步两边都改了先问他（`cloud_settings.py` ASK_ON_CONFLICT） | 远程 MCP 能看到发给它的全部内容（写在 `self_install.py` 第 3 条） |
| 3 | 她自己装工具（`self_install.py`、`skills_install.py`） | npm / PyPI / GitHub | 装进数据目录/self-installed/，以后会运行 | 他定的七条：钉版本、不跑安装脚本、包名要和仓库对得上、新发布不满 7 天不用、可疑的先问他 | — |
| 4 | 技能（`skills.py`） | 他装的、她自己写的、云端同步来的 | 说明进提示词；可能要求用某些工具 | 加载记 `skill.loaded`（名字、版本、指纹）；没加载上记 `cap.skills failed`（12-07 第二批账本） | 技能里写的工具权限还只是提示，不强制 |
| 5 | 聊天平台（`platforms.py`） | 别人发来的消息 | 以他的名义回复 | 以他的名义发消息属于七条第 7 条，先问他 | — |
| 6 | 云端同步（`pi_cloud.py`、`cloud_settings.py`） | 他自己的云端账号 | 覆盖本机设置、Key、技能、MCP 配置 | 只用 publishable key（`check_key` 拒绝 secret / service_role）；覆盖前本机先备份 5 份；含密钥和命令的三样冲突时问他；每次没同步成记 `cap.cloud_sync`（12-07） | 账号本身被盗就全没挡——靠 Supabase 登录 |
| 7 | 她自己修程序（`self_repair.py`） | 模型写的代码改动 | 他的程序 | 只在 git worktree 副本里改；不许改 .env、config.yaml、data/、memory/、AGENTS.md；程序自己跑全部测试；他点“同意”才合进去；每次结果记 `cap.self_repair`（12-07） | — |
| 8 | 自己学（`evolve.py`） | 她从失败里总结的心得 | 以后每次的提示词 | 学到的要过回归：至少 1 道、最多 5 道，自己的不够就用人写的留出题补（12-07 起回归不能是 0 道）；留出题失败时老师只看到“一道留出题”，背不到答案 | — |
| 9 | 本机网页服务（`server.py` 的 `local_only`） | 浏览器 / 局域网 | 所有接口（等于整个远黛） | 默认只许 localhost、拒绝跨站；WebSocket 同样检查。独立权限保存只写权限和任务设置；放宽权限沿用 Windows Hello 确认 | 开 `--allow-any-host` 后**没有登录**，局域网谁都能用——只在可信网络里开（待办）；设置锁不协调其他进程，权限保存也未做跨客户端的旧版本冲突检测 |
| 12 | 阶段 C 本地 reference adapter（`yuandai/agent_grants.py`） | 显式注入的合成 resolver / 本地 audit sink | 仅回显一个精确版本引用；不返回正文 | 默认 resolver/sink 未绑定，Agent 未注册工具；重新解析且以任务/父任务最早建档时间起 24h 半开窗口限制合成请求；不写任务事件，checkpoint 排除约定的顶层授权字段 | sink 仅离线测试，4 MiB 上限、拒绝文件本身为符号链接、下次写入时裁剪满 90 日的行；无多进程锁且不抗本机攻击者，未连真实审计。合成 resolver 不是 PI 身份认证/授权服务；TaskStore 无原子 revoke/commit 屏障，多进程 TOCTOU 未解；PI 语义与原子撤权协议完成前禁止真实访问 |
| 10 | 自动更新（`updates.py`） | 公开发布仓库的 Release | 替换整个程序 | 核对 sha256；拿不到 sha256 只从 GitHub 官方下 | 安装包没有代码签名 |
| 11 | 语音（`voice.py`、`voice_calls.py`、`tts_remote.py`） | 朗读服务器、网页、WebRTC 对端 | 声音、拨号、协商、挂断 | 朗读地址他自己填；沿用 #9。拨号才发一次性编号；重协商和 ICE 还须匹配当前连接。过期回调不能操作新通话，语音条按任务号归属 | 编号用于归属而非身份认证；兼容无编号旧网页，两次旧版拨号之间无法辨别迟到的挂断 |

改这张表：只在 PR 里改，PR 模板里有一条“碰没碰信任边界”。
