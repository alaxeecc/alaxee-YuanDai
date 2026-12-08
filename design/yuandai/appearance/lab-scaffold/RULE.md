# 硬性规则（违反即删除并上报用户）

1. **林离（米哈游《BSide: Olivia Lin》）的截图不进本仓库、不用于生图参考、不出现在任何提交里。** 版权是米哈游的；PREFERENCES 里它的唯一作用是“理解用户喜欢什么感觉”。
2. **真人照片不进本仓库。** 她的所有参考图、建模底图必须是生成图（Kolors / Qwen-Image / ComfyUI）。将来若训练 LoRA，训练集中含任何真人照片的，一律不进。
3. **不放凭证。** `.env`、Key、token、密码、Cookie。
4. **权重不进 git。** LoRA / 底模等 >100MB 文件只能放 Releases；git 里只放清单（sha256 / 大小 / 来源 / 许可证）。
5. **定稿制。** 只有用户明确点头“这张行”后才能放进 `references/approved/`；实验过程图不进。
6. **许可证留痕。** 每个第三方模型/素材的来源和许可证记在主仓库 `design/yuandai/appearance/models/MANIFEST.md`；不确定的不用。
7. **MetaHuman 资产**：Epic 的许可证条款对 MetaHuman 产出物有规定，任何把她在 UE5 里的造型打包分发的行为，先查 Epic 最新 EULA；默认只放她的渲染成片（render)，不放 MetaHuman 原始资产。
8. **不替用户授权。** 本仓库任何文件的存在，都不构成向任何人授予使用、复制、训练、再分发的许可。
