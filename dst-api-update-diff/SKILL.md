---
name: dst-api-update-diff
description: Compare Don't Starve Together Lua source across game updates and assess mod compatibility. Use when a new DST build changes data/scripts, when checking removed or changed functions, components, stategraphs, brains, actions, netvars, world-generation data or UI classes, or when generating a source snapshot and migration report.
---

# DST API 更新差异分析

保存轻量源码快照，按公共钩子、签名、调用点和模组依赖分层比较，不修改游戏源码。

## 工作流

1. 确定旧版与新版 data/scripts 根目录，或使用此前由脚本生成的快照；记录游戏构建与日期。
2. 用 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/snapshot-dst-source.ps1 ...` 生成文件哈希、声明式与赋值式 Lua 函数、Prefab、组件、Brain、SG 和关键 API 索引，再以相同方式运行 `scripts/compare-dst-snapshots.ps1` 生成文件级变化表；显式的进程级 Bypass 只作用于本次命令，兼容禁止直接执行本地 `.ps1` 的 Windows 环境。
3. 比较新增、删除、重命名和内容变化，先检查 modutil.lua、entityscript.lua、networkclientrpc.lua 等公共边界。
4. 针对目标模组搜索其使用的函数、字段、组件、事件、标签和原版 Prefab，建立受影响清单。
5. 对内容变化文件做语义检查：参数、返回值、主客机分支、保存结构、状态名和调用顺序。
6. 按必然破坏、高风险、行为变化、低风险和未影响分类，并给出最小迁移与回归测试。
7. 更新基线前保留旧快照和报告，直到目标模组在新版本完成验证。

## 源码锚点

- modutil.lua、mods.lua、entityscript.lua、stategraph.lua、brain.lua。
- actions.lua、componentactions.lua、netvars.lua、networkclientrpc.lua。
- prefabs/、components/、brains/、stategraphs/、map/、widgets/。
- 目标模组自身的 require、hook、字段和字符串使用点。

## 不变量

- 快照和比较只读访问游戏 data/scripts。
- 快照输出和比较报告必须是源码树外的 `.json`；比较报告不得覆盖任一输入快照。
- 写入时要求输出路径及源码根的已有祖先不含 symlink/junction，遇到链接请使用实际物理路径；仅比较快照而不写报告不受此限制。输出先在同目录独占暂存，写完后替换目录项，既有输出可更新且不会通过硬链接改写另一文件。不支持其他进程并发替换这些目录的场景。
- 新快照使用 schema 2，`source_root="data/scripts"` 只表示逻辑根，不记录本机安装路径。比较器兼容 schema 1 的旧绝对根记录；不要公开旧文件。schema 2 写报告时显式传入 `-OldSourceRoot` / `-NewSourceRoot`，用于只读源码边界核验，不写进报告；仅输出比较结果时无需本机根。报告仅记录输入快照文件名和 SHA-256。
- 文件哈希变化不等于 API 破坏，必须检查目标调用契约。
- 函数索引必须覆盖 function Name(...) 与 Name = function(...) 两种常见定义形式；抽查 modutil.lua 中的 env.Add* 包装器，避免漏掉模组公开边界。
- 不要把内部字段稳定性等同于公开 API 保证。
- 无法获得旧源码时明确基线限制，不伪造差异。

## 验证

- 报告中的每项影响都能链接到差异文件和模组使用点。
- 关键网络、存档、SG 与世界生成变化有专门回归项。
- 脚本在不存在目录、空目录和相同目录时给出明确结果；比较器拒绝非数组文件表、非规范相对 `/` 路径、忽略大小写后的重复路径、无效 SHA-256 和无效 `source_root` 的损坏快照。

## 按需资源

- 运行 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/snapshot-dst-source.ps1 -Root <data/scripts> -OutputPath <snapshot.json>` 生成可比较快照。
- 运行 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/compare-dst-snapshots.ps1 -OldSnapshot <old.json> -NewSnapshot <new.json>` 比较两个快照；保存报告时再加 `-OutputPath <report.json> -OldSourceRoot <旧源码根> -NewSourceRoot <新源码根>`。源码根可为已归档位置，不要求读取旧源码内容；必须提供真实对应根，不能把占位符当路径。
- 需要影响分级时读取 references/update-assessment.md。
