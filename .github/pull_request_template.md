## 做了什么

<!-- 一两句话。标题开头：加了新本事写“功能：”，大换代写“大版本：”，其余不写（packaging/version.py 按标题定版本号） -->

## 为什么

<!-- 他的原话 / 云端数字 / 出错记录。没有证据的改动先别做 -->

## 怎么验的

<!-- 跑了哪些测试（命令 + 结果），全套测试几个过；界面改动贴截图 -->

## 检查

- [ ] 碰没碰信任边界（外来内容进门的地方，见 docs/TRUST_BOUNDARIES.md）？碰了就在表里改那一行
- [ ] 改了规矩或在两种做法里选了一种：写了决策记录（docs/decisions/）
- [ ] 修的是让他吃亏的事：写了复盘（docs/postmortems/）
- [ ] 后台新加的会失败的地方记了运行账本（checkup.mark / fell_back）
- [ ] 没把 Key / Token 放进仓库；没改 docs/TOP_AGENT_PLAN.md
- [ ] 合完在 docs/REVIEW_QUEUE.md 待复验里加一行
