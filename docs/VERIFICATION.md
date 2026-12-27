# 分层验证与批次合并

决定记录见 [0025-batch-verification](decisions/0025-batch-verification.md)。这里写怎么执行。

## 不变的红线

- 独立审查、模块专项、GitHub `fast` 快测都不能省；复用只省重复运行，不降低任何通过条件。
- 只在自己的功能分支提交，不直接推 `main`、不强推、不代合他人 PR；合并仍按用户授权顺序。
- 正式交付以 GitHub 远端 `main` 的 SHA 与文件树为准；本地或临时副本的结果不能替代远端核对。
- 不提交验证日志、临时副本或凭据；证据写进 PR 说明/评论或本机未跟踪账本。

## L0–L3 分层

| 层 | 什么时候跑 | 跑什么 | 说明 |
|---|---|---|---|
| L0 改动自检 | 每次改完、推送前 | `git diff --check`；按改动路径选直接相关的小测试集；守门/文档检查 | 分钟级；只证明这一小片，不代表整批 |
| L1 模块专项 | 模块有改动时 | 该模块的隔离验收或专项脚本；网页改动跑对应浏览器用例 | 如记忆 `scripts/memory_acceptance.py`、网页 `tests/e2e/memory_evidence.mjs --browser` |
| L2 合并前快测 | 命中 `paths` 的 PR 推送、基线更新后 | GitHub `pre-merge-gate` 的 `fast`（含批次工具回归，清单以工作流为准） | 对“PR 合入当前 main 后的合并结果”跑；必须绿灯。仅更新 main 不会自动重跑，需重新触发并核对合并树 |
| L3 批次全量 | 一批改动合并前只跑一次（及必要节点） | `python -B scripts/verify.py --ui`：全量 pytest、主流程自检、四档隔离交互、界面体检 | 只在已冻结的批次集成树上跑；同批不再重复 |

路径与最小测试集示例（L0/L1；不是穷举，按实际改动增删）：

- 记忆：`tests/test_memory_scope.py`、`tests/test_memory_prompt_history.py`、`tests/test_dialog_focus.py`、`tests/test_checkup.py`、`tests/test_turn_memory.py`、`tests/test_task_memory_evidence.py`；模块专项 `python -I -B -X utf8 scripts/memory_acceptance.py`（必要时加 `--weekly-readonly`）。
- PI 同步：`tests/test_pi_sync_integrity.py`、`tests/test_pi_cloud.py`、`memory/supabase/test.mjs`。
- 网页：`tests/e2e/memory_evidence.mjs --browser` 或对应页面用例；界面/布局变更还要跑 L3 里的 UI 检查。
- 守门/文档：`tests/test_context_contracts.py`、`tests/test_guards.py`、`python scripts/context_audit.py --check`。

## 批次集成步骤

1. 确认待合 PR 清单和用户授权的合并顺序；每一条都应有独立的审查结论。
2. 预演合并并固定树哈希。可用辅助脚本（从有完整 Git 对象的工作树运行，不碰工作树和分支）：

   ```powershell
   python scripts/batch_verify.py combine --main origin/main `
     --pr <PR1 的 head 提交> --pr <PR2 的 head 提交> `
     --out "$env:TEMP\yd-batch-$([guid]::NewGuid())" `
     --venv-from .venv --node-modules-from tests/e2e
   ```

   常用等价 Git 预演：`git merge-tree --write-tree <main> <PR head>`，记录每一步的 tree OID 与最终 tree OID。脚本模拟 squash：每个合成结果只以此前累计 main 为父提交，不把 PR head 留作祖先；这对“PR2 基于 PR1”的批次很重要。预演有冲突就停，不在冲突上跑全量。
3. 在隔离目录（第 2 步的 `--out` 或临时 `git init`+`read-tree`/`checkout-index`）跑 L3。`--out` 要用工作树之外的不存在路径，输出目录及父路径不能经过链接/junction。脚本先在同级临时目录完整物化，再以 no-replace 原子重命名发布；Windows/Linux 目标若被并发创建则拒绝覆盖。脚本的 Git 子进程不继承调用者的仓库定位、索引、对象库或命令级配置环境变量，避免改写原工作树暂存区；SHA-1/SHA-256 临时仓库格式与源仓库一致。发布前会核对临时树身份，发布后复核输出身份；仍接受极短的检查与重命名竞态窗口。若中途失败，脚本保留临时树并打印路径；本次创建的父目录也会保留并报告。`--node-modules-from` 复制依赖，`--venv-from` 共享现有环境（Windows 原生 junction，其他平台符号链接），仅用于可信代码。
4. L2、L1、独立审查齐全且 L3 通过后，按授权顺序合并（squash）。每合一条先 `git fetch origin main`，核对 `origin/main^{tree}` 等于第 2 步记录的对应中间树；全部合完核对等于已验证的终树。
5. 若远端树与预演树不一致（例如 main 前进了、冲突解决方式不同），停止并重新预演；只对差异层补验，必要时对新终树再跑 L3。

## 验证结果复用

一条证据至少写清：**完整树 OID**（`git rev-parse <commit>^{tree}`）、**层与测试集**、**命令**、**平台**、**结果摘要**、**时间**、**PR/提交**。

只有以下全部相同才可复用：树 OID 相同、层/命令/测试集摘要相同、平台相同；任一不同就不复用。独立审查与模块专项不能拿复用代替。

- 正式证据：写进 PR 描述/评论或交付记录，供远端核对。
- 本机证据：`python scripts/batch_verify.py record/check` 写入 Git 公共目录的 `verification-evidence.json`（未跟踪，不进仓库；可用 `YD_VERIFY_LEDGER` 指向别处）。

```powershell
python scripts/batch_verify.py record --tree <tree-oid> --suite L3 `
  --command "python -B scripts/verify.py --ui" --selection "tests + UI" `
  --result pass --summary "<pytest 结果；UI 自检/体检结果>" --pr 462
python scripts/batch_verify.py check --tree <tree-oid> --suite L3 `
  --command "python -B scripts/verify.py --ui" --selection "tests + UI"
```

`check` 只有在同一完整 tree OID、同一测试集、同一平台存在 `pass` 记录时才返回 0；输入可用 commit 或 tree 表达式，但记录和查询都会先解析为完整 tree OID。返回 1 表示要重新跑。`fast` 的测试集标识用 `.github/workflows/pre-merge-gate.yml` 当前路径限定下的文件清单。账本读改写由跨进程锁保护，命令和测试集字符串按原样摘要（空白不折叠）。

## 合并与出包解耦

合并门槛是 L2 + 批次 L3 + 独立审查 + 模块专项，不等安装包构建。L2 由 `.github/workflows/pre-merge-gate.yml` 的 `paths` 触发；验证规则、决策、脚本和 PR 模板在该路径内，因此改动它们会跑 `fast`，纯设计稿仍不跑。合并到 `main` 后的 `trigger-release` 只是异步通知；通知成功不等于安装包已经构建。批次中间产生的 `main` 不是发布版本；最终交付状态看 release 仓库实际构建结果，并以最终已验树核对。

## 什么时候不走批次

- 单个高风险改动、修改记忆写入/迁移/安全边界、或用户明确要求逐条全测时，该 PR 单独跑 L3，不与其他 PR 共用终树。
- 合并期间 `main` 被别人改动、PR 新增提交、或 CI 路径/快测清单变化时，原证据失效，重新预演并只补验差异层。
