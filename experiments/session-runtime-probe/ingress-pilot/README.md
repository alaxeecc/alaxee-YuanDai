# 已批准的无数据库入口验证：本地准备与通道停点

**`LOCAL_NO_DATABASE_OBSERVER_PASS_CLOUD_NOT_RUN`；本地观察器 L01–L10 10/10，云端 0/12。不是托管入口通过，也还不是可上传部署包。**

## 1. 本次批准覆盖什么

用户审查固定提交 `cd6dd1b422d662992d6f8318d4d045e5d9bc104e` 的 [HOSTING_PLAN 第 6 节](../node/HOSTING_PLAN.md#6-下一项具体待批方案无数据库入口验证)后明确回复“批准”。因此以下**有条件范围已获准，不再重复申请**：

- 最多一个新的专用 Vercel Hobby 项目／一个受保护测试部署；最多 **12 次我方外部请求**，串行、无自动重试／重定向跟随／续跑，包括初始未启用和最后关闭核对。
- 独立托管入口与无数据库观察器；平台托管 TLS 可作为待验证 TCB 的一部分，**不降低原始 path／重复关键头等要求**，不能等价保留就停止。
- 结束撤回本单元测试部署；仅对本次新建、确认无其他用途／依赖／数据的项目作限定清理。不能确认关闭／删除就报告残留，不动其他资源。
- **前置条件仍有效：** 实际适用的免费计划／用途与余量、上传前退出可选模型训练共享、安全部署与访问保护通道。缺一不创建、不上传。

不是账号代注册／代接受条款、PG／Secrets／真实 Auth、原 Worker20槽、未来 PG20槽、产品上线或 PI-2 许可。原 Worker 预算仍 **0/20**。原资源／数据库／认证／记忆均未访问或修改。

## 2. 本轮实际实现

[observer.mjs](observer.mjs)是独立 Node HTTP/1 观察器库，只导入 `node:http`／`node:tls`：

- 不自行监听、不读取环境、不发现项目／目标，不导入原应用、PG、SQL、第三方依赖或网络客户端；默认未启用，可信宿主显式提供精确 HTTPS origin 和仅诊断开关，并立即快照。
- 在 Node **实际交付**的 `req.url`／`rawHeaders` 上检查精确原始路径／Host、方法、Origin、重复关键头及正文声明；不通过 parsed body helper 或 Web Request 的规范化 URL 重新构造原始输入。
- 正文最多32 bytes、handler观察起整体1秒；单调时间复核，fatal UTF-8，拒绝 BOM／空白／重复JSON字段／非规范命令；超限、超时和中断封闭。响应同样有界，写入等待也有1秒上限。
- 返回固定诊断码／布尔值，全部可回读响应均503、不缓存、无Cookie／重定向，无请求值反射／原始错误日志。任何输入都不调用原合成步骤，不使用或发放真实身份、Cookie、MAC或数据库材料。正文step只是规范bytes的形状观察，不执行原20槽、不记账或扩展外部发送额度；云端12次须由后续受控执行器独立强制。

**观察不等于准入。** 为诊断可读取带转发头的有界样本，但结果明确为 `FORWARDING_UNVERIFIED`，并不是接受它进入原应用。`input_shape_matches`只说交付的输入形状，不含平台来源／原始wire保留证明；所有结果始终固定 `platform_provenance_proven=false`、`raw_wire_preservation_proven=false`、`application_enabled=false`，验收／当前性／授权／服务也均false。即使是真实Node TLS socket，也只观察存在，不能替代平台部署绑定和上游入口证据。

**没有修改原 [direct-TLS listener](../node/listener.mjs)或删除其任何检查。** 原处理器、PG／证书／channel-binding、SQL、manifest／lock、原 Worker 及所有旧报告逐字保留。当前没有平台可信引导、上传产物或云端执行器；不会用合成origin／假context伪造已完成这些部分。

## 3. 本地针对性结果（不是12次云验证）

[test.mjs](test.mjs)用4个完全自有的短命回环Node HTTP server及真实HTTP／TCP客户端，不模拟Vercel／TLS终止器，不启动PG／原Worker。最终 [独立报告](../verification/ingress-observer-validation.json)：**10 passed／0 failed／0 not run，exit 0**。

| 方法 | 最终实际覆盖 |
|---|---|
| L01–02 | 默认／坏配置禁用；配置快照不能被外部对象修改激活、换origin或停用既有诊断；规范bytes仍只是观察 |
| L03–04 | 查询／绝对URL／归一化路径／尾斜杠／编码路径／错方法／Host／Origin／媒体格式；真实rawHeaders中的重复Host、Content-Type、Cookie、Origin、MAC及Authorization拒绝 |
| L05–06 | 明文回环上伪造Forwarded／X-Forwarded-Proto不变成TLS或来源证明；无效UTF-8、BOM、重复JSON字段、额外空白与非规范step拒绝 |
| L07–08 | chunked 33bytes拒绝，真实停滞触发1秒期限，受控中断正文后handler结算且无成功发送；不是自然托管故障／SQL取消证明 |
| L09–10 | 合成Cookie／Authorization／MAC不回显，也不回显Host／path／body；全部自有handler／server／socket结算或关闭 |

最终仅本轮 **34 个回环请求／34 个handler启动与结算，峰值1；4个server关闭，handler／socket残留0；PG连接与外部目标请求0**。自审补充禁用配置不可变激活及单调期限测量后重新执行新套件，计数只指最终一轮，不将两轮相加。Node finish不证明客户端／平台收到，也不是托管实例全局排空。

[verify.mjs](verify.mjs)只用Node标准库、清空继承环境的子进程、15秒／256KiB输出上界；不创建临时账号／文件夹或下载依赖。报告绑定3个新源码、18个保留文件，复核原主／原生／Node报告的19／9／15输入有效，**不重跑／重写旧套件**，不把新10项和旧14/14、20/1/6或原生计数相加。导入／源码边界检查不是OS级网络隔离或供应链审计。

复现仅新本地观察器（在 `experiments/session-runtime-probe`，已存在Node22，不安装Python或任何依赖）：

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node --check ingress-pilot/observer.mjs
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node --check ingress-pilot/test.mjs
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node --check ingress-pilot/verify.mjs
env -i PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 LC_ALL=C.UTF-8 TZ=UTC NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node ingress-pilot/verify.mjs
```

该命令不能接收外部URL、凭据或部署参数，也不生成上传包。不要运行根 `verify.mjs` 覆盖原 Worker 失败报告。

## 4. 当前需要的一组用户侧准备

本轮实际调用 `list_connector_tools("vercel")` 返回 **`disconnected`**。没有查询任何账号／项目、读取本机CLI凭据或环境中的秘密；不会通过其他app、GitHub集成或命令行缓存绕过。批准不等于账号已连接，连接也不等于免费／隐私条件已经满足。

请一次性准备以下事项，**不需要提供Token、密码、Cookie、账单截图或SQL**：

1. **账号／用途：** 如需注册，由你在Vercel自行完成并决定接受其条款；确认本次为个人／非商业验证、使用Hobby而非trial Pro／付费团队，本轮免费额度可用。不加卡／开试用／升级／付费附加项；先不要创建项目、导入Git仓库或部署。
2. **数据偏好：** 上传前在 **Team Settings → Data Preferences** 退出可选模型训练／第三方训练共享，并确认该团队的设置已生效；只需告知完成，不贴含私人信息的设置页。官方说明退出只对未来共享生效，也不等于退出全部服务改进用途：[1](https://vercel.com/changelog/updates-to-terms-of-service-march-2026) [2](https://vercel.com/legal/terms)。
3. **受控通道：** 在Arena连接并为本会话启用 **Vercel**。Agent随后只查看必要工具目录、单元所需的非秘密计划／保护能力；若实际工具不能安全建立一个最小、初始受保护、无数据库部署，就停在本地，不让你手拼请求／上传整仓／粘贴凭据。

完成后告知“Vercel已连接，Hobby个人非商业验证，数据偏好已退出”；若有一项不适用／不确定，如实告知即可。**不是再次申请本次资源范围的批准。** 账号与偏好属于用户控制动作，代码正确性、最小上传清单、保护／精确origin／部署绑定、12次发送前记账／停止及撤回由Agent负责。

## 5. 继续点与不能声称的结果

通道和前置事实落实后，才按实际工具能力完成生产可信引导／最小产物与受保护部署准备；不得用本地库直接当Vercel部署包。云端观察必须区分平台拒绝／应用观察／信息丢失，最多12次串行发送。无法等价保留原始path／重复关键头、无法证明来源／关闭或费用不满足就停，不能靠删检查或上传秘密试通。

当前条件批准**尚未完成云端部分**：创建／上传／部署／外部探测／Secrets／SQL均0，无本轮云资源或清理残留；云端12次尚未消耗。原Worker失败与0/20仍保留，不自动接PG或申请更多服务。真实Auth、同源Console、Owner／Actor／Grant、业务／记忆／恢复及整个PI-1验收和PI-2仍未放行；一位伙伴与壁纸式世界目标不变。当前交付见 [PROJECT_STATE](../../../PROJECT_STATE.md)。
