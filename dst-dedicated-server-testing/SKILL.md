---
name: dst-dedicated-server-testing
description: Run isolated native headless tests and isolated graphical-client tests for Don't Starve Together mods, and validate dedicated servers or multi-shard clusters. Use for automated in-engine regressions, runtime behavior, saves, Master and Caves, client-only mods, UI, client-server RPC, inventory/crafting icons, held swaps, ground animations and screenshots.
---

# DST 无头测试、隔离客户端测试、专用服务器与多分片验证

根据要验证的行为选择运行端。无头测试使用原生专服运行游戏逻辑；隔离客户端测试在此基础上再启动一个自动进服的图形客户端，执行客户端脚本并截图；Master、Caves 和真实客户端分别记录进程、配置与结果。

## 选择测试方式

| 目标 | 方式 |
| --- | --- |
| 组件、动作、AI、状态机、碰撞、世界逻辑、存档的自动回归 | 原生无头专服与测试驱动；先完整读 [references/headless-workflow.md](references/headless-workflow.md) |
| 洞穴、分片通信、迁移与分片持久化 | 按需启动 Master、Caves，分别记录日志；需要自动执行时同时使用通用无头流程 |
| 纯客户端模组、UI、客户端↔服务端 RPC、Replica 数据、物品栏/制作栏贴图、手持贴图、地面动画与贴地 | 隔离客户端测试；先完整读 [references/client-workflow.md](references/client-workflow.md) |
| 重连、多人、真实网络延迟与预测手感 | 专服加真实客户端手工编排，按目标覆盖网络条件 |
| 音效、观感 | 隔离客户端截图后由人工或识图代理复核；声音仍需人工听 |

只启动覆盖当前改动所需的端与场景；纯服务端逻辑优先用无头测试（快、不弹窗），只在需要客户端的地方用隔离客户端测试；单分片用例不要求额外启动 Caves。

## 无头测试脚本

单分片离线回归直接用 `scripts/dst_headless_run.py`，不要每次重写控制器：

```text
python scripts/dst_headless_run.py --mod <依赖模组> --mod <被测模组> --behavior <用例.lua> --out <目标项目>/_ai_work/headless
```

- 每次生成唯一 run_id；被测模组以 SHA-256 清单校验后复制到 `mods/_altwf_<run_id>_<n>`，另生成测试驱动模组；独立集群、独立 ugc 目录、仅局域网合法端口（10998–11018）。
- 行为脚本用全局 `TEST`：`Check / Equal / Near / Metric / Log / Spawn / After / Invalid / Done`，全部断言之后必须 `TEST.Done()`。
- 判定：passed / failed（断言失败、脚本报错或就绪后日志出现 LUA ERROR）/ invalid（被测模组没加载、标记无效或零断言）/ interrupted（超时、进程提前退出、非零退出或强制结束）。`result.json` 的 `validation` 分开记录行为结果和进程收尾；正常请求关服并以 0 退出不算异常，收到 DONE 不会掩盖异常退出。结果在 `<out>/<run_id>/results/result.json` 与 `events.jsonl`，原始日志在 `logs/`。
- 结束时发 `c_shutdown(false)`，超时才终止本次启动的进程；确认已停止后默认删除本次拥有的快照（`--keep-staged` 保留）。两种运行器都登记所有权并全程持锁；`--list-stale` 列出候选与判定，`--remove-stale` 只删所有权匹配、明确已停止且能取得锁的快照。仅有 `_altwf_` 前缀、控制器崩溃、状态不明或含重解析点的目录只列出，不自动删除；详见 [清理边界](references/headless-workflow.md#7-关服清理与交付)。
- 用 `--mod-config` 传配置项，`--allow-sandbox-escape` 仅在模组确需读写集群目录外文件时使用。洞穴、多分片和真实客户端仍按下方工作流手工编排。
- 离线测试（假专服 / 假客户端，覆盖两个脚本）：`python -m unittest discover -s dst-dedicated-server-testing/tests`；真机冒烟样例：`tests/fixtures/sample_mod` + `tests/fixtures/smoke_behavior.lua`（build 761239 实测约 80 秒通过）。

## 隔离客户端测试脚本

需要客户端时用 `scripts/dst_client_run.py`：先检查所选游戏目录的 `mods/`。发现任何 `workshop-*` 条目、目录不可读或为重解析点时，在复制快照或启动进程前拒绝运行；显式用 `--game-home` 指定无这些条目的独立/干净游戏目录，不删除或批量移动用户现有模组。预检通过后，专服与无头脚本相同，另以独立存储启动图形客户端，自动连服选人，两端各跑一个行为脚本并截图：

```text
python scripts/dst_client_run.py --mod <被测模组> [--client-mod <纯客户端模组>] [--server-behavior server.lua] --client-behavior client.lua --out <项目>/_ai_work/client
```

- 客户端 TEST API 在无头 API 之外增加 `CheckWidget / CheckInventoryImage / CheckRecipeIcon / CheckAnim / CheckGroundContact / CheckSymbolOverride / FindEntity / FindEntityAt / OpenCrafting / FocusCamera / Shot`；服务端增加 `TEST.player / SpawnNearPlayer / SpawnAtPlayer / Give / Equip`；两端用 `Signal / WaitSignal` 同步。
- 判定在无头规则上增加：客户端没进世界为中断，客户端没加载应有模组为无效，客户端就绪后日志出现资源缺失为失败。请求的截图捕获失败、PNG 损坏或裁剪缺失时为无效，不能整体 passed；`validation` 分开记录行为、截图证据与进程收尾。截图在 `shots/`；文件捕获成功不等于观感已验收，仍需人工或当前宿主图片能力复核。
- 运行期间会开一个游戏窗口，可与你正在玩的联机版客户端并存：默认不激活、窗口置底、抢到焦点立即归还，并以低优先级运行；临时 `bin64/steam_appid.txt` 和隔离客户端目录在结束时删除。`--out` 保持短路径。前提、API、贴地判定和对本机的影响详见 [references/client-workflow.md](references/client-workflow.md)。
- 真机样例：`tests/fixtures/client_sample/`（正例 34 项断言 + 5 张截图；反例验证缺资源与悬空会判失败）。

## 工作流

1. 确认游戏版本、模组与依赖、运行端、预期结果和测试范围；本机路径从工作流私有配置读取。
2. 核对 modinfo 的 client_only_mod、all_clients_require_mod、版本和依赖是否符合纯客户端、全客户端必装或客户端可不安装的服务器部署方式；不要依赖当前加载器不识别的 server_only_mod。
3. 新建隔离测试 Cluster、存储目录和端口；复用已有测试世界前备份。按需先启动 Master，再启动 Caves，记录进程身份与启动日志。
4. 按选定方式运行测试驱动或连接真实客户端，观察实际状态与行为。无头自动测试的编排、对照、判定、修复复测和清理遵循通用流程。
5. 按改动选择建世界、保存重载、分片往返、断线重连、回滚、空服运行或版本不一致等用例。
6. 分别检查各端第一条错误；正常关服，确认本次启动的进程退出，再汇总通过、失败、无效和未执行项。
7. 只在用户明确要求时修改实际生产 Cluster 或发布配置。

## 源码锚点

- networking.lua：StartDedicatedServer、客户端连接与重置。
- shardnetworking.lua、shardindex.lua：多分片。
- mods.lua、modindex.lua：服务器模组加载和版本。
- serverpreferences.lua、worldsettingsutil.lua。

## 不变量

- 不要把本地主机测试等同于专服测试。
- 区分语法检查、模拟测试、原生无头执行、隔离客户端测试（断言 + 截图复核）与真实多人验证；结论限于实际运行的层级和场景。
- 测试驱动与正式模组分开；调用实际被测代码，保留原生行为，记录所有会影响结果的环境调整。
- 不要在未经确认的生产 Cluster 上回滚、再生世界或改配置。
- 令牌、cluster_token、密码和用户数据不得写入 Skill、日志摘要或提交。
- 每个进程的日志和时间戳分别保存，避免混淆根因。

## 验证

- 选定的运行端和场景完成预设断言；环境或驱动不成立的用例标为无效。
- 涉及存档、分片或网络时，相关重载、迁移或客户端用例达到预期。
- 报告包含版本与源码指纹、配置、实际运行方式、指标、失败和未执行项；分享前脱敏本机路径及敏感日志。
- 已确认本次进程退出，测试配置与临时模组未混入正式发布内容。
