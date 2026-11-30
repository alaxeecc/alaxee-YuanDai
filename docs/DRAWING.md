# 她会画画（#107）

他选的：**免费云端**——硅基流动的画图模型 Kolors（快手“可图”，`Kwai-Kolors/Kolors`）。
快（十几秒一张）、不占显卡（本机大脑照常跑），和语音识别、语音克隆用**同一个硅基流动的 Key**，不用再申请。
没选本机画图：要先把大脑模型从显卡里挪开，慢，以后需要再加。

## 0. 硅基流动报 402“余额不足”（他第一次试画就遇到，#109）

- Kolors 本身免费，但硅基流动要求**账户实名、余额不能是负的**；欠费或没实名时，所有模型（包括免费的）都回
  `402 {"code":30001,"message":"Sorry, your account balance is insufficient"}`。这是账号层面的拒绝，不是 Key 错（Key 错是 401）。
  解决：到 cloud.siliconflow.cn 看“实名认证”和“余额”（欠费就充到不欠）。
- 所以加了第二家免费的：**魔搭 ModelScope 的 Qwen-Image**（通义千问画图，画质更好，图里的中文字也能画）。
  魔搭账号绑定实名的阿里云账号后每天有免费次数（以魔搭页面为准）；要排队，二三十秒到一分钟一张。Key 在 https://modelscope.cn/my/myaccesstoken 。
- 两家填了哪家就用哪家；都填了先用硅基流动，它账号不能用（402/401/403）或太忙（429/5xx/超时）就自动换魔搭。
  账号不能用的那家记 10 分钟，这期间直接用另一家，不再先撞一次。描述被内容审核拦下不换（换了也一样）。

## 1. 怎么用

- 聊天里说“给我画一张……”“做个头像 / 壁纸”，她用工具 `draw_image` 自己写画面描述去画，画好发在聊天里（和她发图一样，点开看大图）。
  她也可能偶尔主动画点什么给他看（提示里让她“像真人那样偶尔画”，别每次都画）。
- 尺寸：方图（1024×1024，默认）、竖图 3:4（960×1280）、手机壁纸 9:16（720×1280）、长图 1:2（720×1440）、横图（1280×960）。
  前四个是 Kolors 文档推荐的；横图不在推荐里，被拒就自动退回方图并告诉她。
- 设置 → 能力 → 权限 下面的“画画”卡片：两家各一行（有没有 Key、暂时不能用的原因、去拿 Key、粘贴保存），写一句描述试画一张。
- 打电话时让她画也行：画好的图照样出现在聊天里。

## 2. 实现（`yuandai/painter.py`）

- `Painter(env, media_dir, transport)`：`POST https://api.siliconflow.cn/v1/images/generations`，
  `model=Kwai-Kolors/Kolors`、`num_inference_steps=25`、`guidance_scale=7.5`，默认反向词“低质量，模糊，变形，多余的手指……”。
  国内地址直连（`NET.route` 不走代理）；超时 120 秒。
- 返回的图片地址**一小时就失效**：拿到马上下载，存到 `data/media/img-YYYYMMDD-HHMMSS-xxxxxx.png`
  （和他发来的图同一个地方、同样的名字），所以 `look_at_image` 能看、`【图片：文件名】` 能发、`/api/media/…` 能打开。
- Key：每次画时现读 `.env` + 环境变量里的 `SILICONFLOW_API_KEY`，填了马上能画，不用重启。
- 水印：硅基流动默认在图上加“AI 生成”标识；按他们的规定，去掉就得自己另加标识，所以不去掉。
- 出错说人话：没 Key（去哪填）、401 Key 不对、403 可能要实名或欠费、429 画太快、503/504 太忙、内容审核拦下、超时、连不上。
- 接进她（`agent.py`）：
  - 服务里设了 `agent.painter` 才有 `draw_image` 工具（评估等场合没有）；有 Key 时系统提示“不只打字”里多一行告诉她会画画。
  - 工具返回“画好了：文件名……要给他看就单独写一行【图片：文件名】”。
  - 她画了却忘了写【图片：…】：这句话的回答自动带上最后画的那张（只看这句话里画的，不会把旧图再发一遍）。
  - `draw_image` 算只读工具：不触发“做完后自动检查”，接着做时可以重画。
- 魔搭：`POST https://api-inference.modelscope.cn/v1/images/generations`（头 `X-ModelScope-Async-Mode: true`，`model=Qwen/Qwen-Image`、`size`）
  拿到 `task_id`，每 3 秒 `GET /v1/tasks/{id}`（头 `X-ModelScope-Task-Type: image_generation`）直到 `SUCCEED`（取 `output_images[0]`）或 `FAILED`，最多等 3 分钟。
  Key 存在 `.env` 的 `MODELSCOPE_API_KEY`。
- 接口：`GET /api/paint`（两家的状态、尺寸、这次画了几张）、`POST /api/paint/key {service, api_key}`（写进 .env）、
  `POST /api/paint/test {prompt, size}`（试画）。

## 3. 测试

`tests/test_painter.py`（网络全是假的）：画好马上存、请求参数、没 Key / 没描述、401/403/429/503/500 的说法、横图退回方图、
回复里没图 / 下载的不是图 / 超时、工具返回的话、聊天里画了忘了写也发出去且下一句不重发、没 Key 不提、设置接口填了 Key 马上能画；
#109：402 换魔搭并记住、只有硅基流动时 402 说清楚查什么、魔搭排队 / 失败 / 429 / 403、两家都不行两句都说、描述被拦不换、填魔搭 Key 的接口。

## 4. 还没有的

- 照着一张图改（Kolors 支持传参考图）、一次画几张挑、本机画图。
- **没在他电脑上验证**：真的硅基流动账号能不能调 Kolors（是否要实名）、速度、画出来的质量、她写的描述好不好。
