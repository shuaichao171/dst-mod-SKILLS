# DST 隔离客户端测试流程

无头专服跑不出画面，也不加载纯客户端模组。[../scripts/dst_client_run.py](../scripts/dst_client_run.py) 在无头专服之外再启动一个**隔离的图形客户端**，让它自动进服并执行客户端行为脚本，同时按窗口截图。下面这些都在它的覆盖范围内：

| 目标 | 用到的能力 |
| --- | --- |
| 纯客户端模组（`client_only_mod`） | `--client-mod` 只启用在隔离客户端里，`--mod-config` 可给它传配置 |
| UI / HUD / 弹窗 | `TEST.CheckWidget`：存在、可见、在屏幕内、文字、贴图在图集里；配合 `TEST.Shot` 截图 |
| 客户端 ↔ 服务端 RPC | 两端各一个行为脚本：被测模组的 RPC 由脚本触发，两端分别断言；`TEST.Signal` / `TEST.WaitSignal` 用来同步步骤 |
| 物品栏贴图 | `TEST.CheckInventoryImage`：以 replica 给出的 atlas/image 为准，检查图集确实包含该区域 |
| 制作栏贴图 | `TEST.CheckRecipeIcon` 检查配方图标；`TEST.OpenCrafting(配方名)` 打开制作栏详情后截图 |
| 手持贴图 | 服务端 `TEST.Equip`，客户端 `TEST.CheckSymbolOverride(..., "swap_object", build, symbol)`，再用 `TEST.Shot{target=ThePlayer}` 截特写 |
| 地面动画 | 服务端 `TEST.SpawnNearPlayer`，客户端 `TEST.FindEntity` + `TEST.CheckAnim`（bank/build/anim、可见包围盒、动画时长），再截特写 |
| 物品贴地 | 服务端 `TEST.SpawnAtPlayer` 把物品放在玩家脚下，客户端 `TEST.CheckGroundContact` 检查动画最低点是否贴着地面，再截一张脚下特写，用玩家的脚当参照人工比对 |
| 资源缺失 | 运行器扫描客户端日志：就绪后出现 `Could not find anim/atlas/region` 等资源缺失行，判为失败 |

纯服务端逻辑仍然用 [headless-workflow.md](headless-workflow.md)，因为它更快，也不弹窗口。本流程只在需要客户端的地方使用。

## 前提与对本机的影响

- Windows 系统，Steam 已登录并在运行，装有 Pillow。整个过程需要 1～3 分钟，期间会开一个游戏窗口。窗口被其他窗口挡住时仍能截图，但不要把它最小化。
- 可以和你正在玩的联机版客户端同时运行（实测多开可行）。测试专服离线、只绑 127.0.0.1，占用的端口避开常用端口，不会和你玩的服冲突；同一账号不能两次进同一个服，但测试客户端只进测试专服，与你在别的服里游玩互不影响。
- 为了不打扰你游玩，默认：测试客户端以不激活方式启动、窗口压到最底层；如果它仍抢到前台，运行器会立刻把焦点还给原来的窗口（`result.json` 的 `focus` 记录抢焦点和归还的次数）；专服和测试客户端以低于正常的优先级运行（`--priority below_normal`，可选 `idle`/`normal`）。想看着测试窗口跑时加 `--foreground`。两个客户端同时运行会多占 CPU、显卡和内存，配置吃紧时游玩可能掉帧；Steam 会显示游戏在运行。`result.json` 的 `other_clients_running` 记录启动时已有几个联机版客户端在运行。
- 每次运行都会临时创建 `bin64/steam_appid.txt`，结束后只删除本次创建的那一个。不放这个文件的话，exe 会经 Steam 重新启动，并弹出“带自定义参数启动”的确认框。如果文件原本就存在，运行器不会改动它。
- 客户端的存储、设置、modindex 都放在 `%LOCALAPPDATA%\Temp\altwf_client\<run_id>`，结束后删除，不会碰你的存档、设置和模组启用列表。之所以放在这么短的路径下，是因为客户端存档路径超过 260 字符就会保存失败。
- `--out` 也要尽量短，例如 `<项目>/_ai_work/client`。专服存档的路径会在 `--out` 之后再加约 70 个字符；路径过长时，`result.json` 的 `notes` 里会给出提示。
- 客户端可能按游戏自身逻辑清理 `mods/` 下的旧 `workshop-*` 条目。运行器不能可靠判断订阅与可加载状态，因此先只读检查整个 `mods/`：任何大小写形式的 `workshop-*` 条目、不可读目录或重解析点都会阻止运行；检查发生在创建测试输出、复制快照和启动进程之前，并在启动专服与客户端前再次核对。遇到此提示时，用 `--game-home` 显式指向无这些条目的独立/干净游戏目录，不删除或批量移动现有 `mods/`。被拒绝的运行不会改动这些目录，也无需恢复。

## 命令

```text
python scripts/dst_client_run.py \
    --mod <依赖> --mod <被测模组> [--client-mod <纯客户端模组>] [--mod-config cfg.json] \
    [--server-behavior server.lua] --client-behavior client.lua --out <项目>/_ai_work/client
```

常用参数：`--character`（默认 `wilson`）、`--window 1280x720`、`--sound`（默认静音）、`--priority`、`--foreground`、`--timeout`、`--connect-timeout`、`--ignore-asset-error <正则>`、`--keep-staged`、`--keep-client-storage`（排查时保留隔离目录）、`--dry-run`。

退出码与无头运行器一致：passed 0 / failed 1 / 环境或参数错误 2 / invalid 3 / interrupted 4。

运行顺序：

1. 只读预检游戏 `mods/`，通过后才快照模组、生成驱动模组并写独立集群。
2. 启动专服，等世界就绪。
3. 预写隔离客户端的设置（窗口化、静音、关闭两处模组警告，否则进服会卡在弹窗上）和 modindex（纯客户端模组）。
4. 以 `-offline +connect 127.0.0.1:<端口>` 启动客户端；驱动模组会自动选角色。
5. 专服在测试玩家加入后执行服务端脚本，客户端在玩家激活后执行客户端脚本。
6. 两端都 `TEST.Done()` 后，用 WM_CLOSE 关闭客户端、`c_shutdown(false)` 关闭专服；确认进程已停止后才清理有所有权记录的快照。活跃锁、旧版快照、后继 PID 无法核验或控制器崩溃残留都不自动删；与无头运行器共用[所有权和清理锁](headless-workflow.md#7-关服清理与交付)。随后清理本次 `steam_appid.txt` 和隔离目录。

## 行为脚本 API

两端都有：`TEST.Check / Equal / Near / Metric / Log / After / WaitFor / Invalid / Done`，以及跨端用的 `TEST.Signal(name, data)`、`TEST.WaitSignal(name, timeout, fn(data))`。

- `TEST.WaitFor(name, predicate, timeout, fn)`：每 0.1 秒检查一次 `predicate()`，为真时调用 `fn`；超时则记一条失败断言并结束本端。
- 信号走驱动模组自带的 RPC，数据会被编码成 JSON，因此只能传表、字符串、数字。被测模组自己的 RPC 由脚本照常调用。
- 每一端都必须在所有断言之后调用 `TEST.Done()`。服务端调用 `Done` 时会移除它通过 `TEST.Spawn` 生成的实体，所以要等客户端截完图再结束（参考样例里的 `client_finished` 信号）。

服务端（`TEST.player` 是测试玩家）：

| API | 作用 |
| --- | --- |
| `TEST.Spawn(prefab, x, z)` | 生成实体；省略坐标时生成在玩家身边 |
| `TEST.SpawnNearPlayer(prefab, dx, dz)` | 在玩家身边 (dx, dz) 处生成 |
| `TEST.SpawnAtPlayer(prefab)` | 生成在玩家脚下同一位置（查贴地用） |
| `TEST.Give(prefab)` / `TEST.Equip(prefab)` | 生成后放进背包，或直接装备 |

客户端：

| API | 作用 |
| --- | --- |
| `TEST.CheckWidget(name, w, {text=})` | 检查控件存在、可见、在屏幕内；可选检查文字（容器控件会到子控件里找）；图片控件还会检查贴图是否在图集里 |
| `TEST.WidgetInfo(w)` | 返回位置、屏幕尺寸、文字、atlas/texture |
| `TEST.CheckInventoryImage(name, ent)` | 用 `replica.inventoryitem` 的 `GetAtlas/GetImage` 加上 `TheSim:AtlasContains` 检查物品栏贴图 |
| `TEST.CheckRecipeIcon(name, recipe)` | 用 `recipe:GetAtlas()` 和 `recipe.image` 检查制作栏图标 |
| `TEST.CheckAnim(name, ent, {bank=, build=, anim=})` | 检查 bank/build/当前动画、`GetVisualBB` 包围盒、动画时长；同时记一条指标 |
| `TEST.CheckGroundContact(name, ent, {ref=, tolerance=})` | 检查物品是否放在参照实体（默认玩家）脚下，以及当前帧画面最低点离地是否不超过 `tolerance`（默认 0.15，正值表示陷进地面，负值表示悬空）；同时记录参照实体的最低点 |
| `TEST.CheckSymbolOverride(name, ent, symbol, build, sym)` | 检查符号覆盖。引擎返回的是哈希，函数内部会用 `hash()` 比较 |
| `TEST.AtlasHas(atlas, image)` | 底层图集查询，返回 `ok, 说明` |
| `TEST.FindEntity(prefab, radius)` | 找最近的同 prefab 实体，不含背包里、手上的 |
| `TEST.FindEntityAt(prefab, x, z, radius)` | 在指定坐标附近找；服务端可以用信号把坐标传过来，用来区分同名的多个实体 |
| `TEST.OpenCrafting(recipe)` / `TEST.CloseCrafting()` | 打开制作栏，并显示指定配方的详情 |
| `TEST.FocusCamera(distance)` | 拉近镜头，默认 12 |
| `TEST.Shot(name, opts, fn)` | 等 `settle` 秒后截图，再等 `hold` 秒调用 `fn`。`opts.target` 是实体、`opts.widget` 是控件时，会额外以它为中心裁一张图（`half` 为裁剪半宽像素，`height` 为取景中心离地的高度） |

截图保存在 `<out>/<run_id>/shots/<name>.png` 和 `<name>_crop.png`。截图记录里会带上画面的亮度均值和方差；方差极低时会提示“可能截到黑屏或加载画面”。

## 判定

| 状态 | 条件 |
| --- | --- |
| interrupted | 专服世界没就绪、客户端没进入世界（看 `logs/client_log.txt` 的 `[Connect]` 行）、超时、需要的一端没有 `Done`，或行为通过后进程非零退出/被强制结束/后继 PID 的退出无法核验 |
| invalid | 专服或客户端没有加载应加载的模组（全客户端模组、纯客户端模组、驱动模组），脚本标了 `Invalid`、没有任何断言，或请求的截图没有完整取得有效 PNG（含请求的裁剪） |
| failed | 有断言失败、脚本报错，就绪后日志出现 LUA ERROR，或客户端就绪后日志出现资源缺失 |
| passed | 行为断言通过、请求的截图文件完整、两端正常退出；视觉观感仍待独立复核 |

`result.json.validation` 分开保留 `behavior`（日志与断言）、`screenshots`（请求数、有效数、失败原因与 `visual_review`）及 `processes`（退出码、关闭请求与异常原因）。已有断言失败仍报告 failed；行为通过但截图失败为 invalid，进程收尾异常为 interrupted。正常 WM_CLOSE 或 `c_shutdown(false)` 后退出码为 0 可通过，不把助手正常收尾当成崩溃；DONE 后的非零退出与强杀不会被忽略。`screenshots.status=captured` 只证明文件证据可用，`visual_review=pending` 不应被当作画面验收完成。

资源缺失时，客户端日志里显示的常是 `FROMNUM`：客户端只拿到了名字的哈希，看不到原名。要定位具体是哪个资源，结合断言名和截图来判断。`IsCurrentAnimation` 只比较动画名，即使 bank 缺失也可能返回真，所以要看包围盒和动画时长那两项断言。

确实无法避免的无关告警，用 `--ignore-asset-error` 精确过滤，并在报告里写明。

## 贴地判定

物品放在玩家脚下后，截图里可以直接拿脚和物品比对，看两者是不是落在同一条地面线上。数值判定则以地面平面为准：

- `AnimState:GetVisualBB()` 的 y 轴向下为正，第 4 个返回值是当前帧画面的最低点，以实体原点为参照。原点就是地面，玩家的脚底也画在这个平面上。
- 最低点离地面在 ±0.15 以内算贴地。正值表示陷进地面，负值表示悬空。
- 玩家自身的最低点会随姿势变化（实测 0.09～0.40），所以只作为指标记录，不作判定基准。
- 实测：借用原版长矛动画的物品最低点为 0.055，判为贴地；停住的蚊子（飞行生物）为 -0.428，判为悬空。
- 包围盒只反映当前帧。动画里本来就有离地帧（弹跳、漂浮）时，要按需调大 `tolerance`，或者在合适的帧再检查。物品掉进水里会走漂浮动画，要单独写用例。

## 观感复核

断言只能证明“资源存在、挂载正确、出现在屏幕上”，证明不了“画得对、比例合适、没有错位”。截图要人工看，或交给识图子代理 `vision` 检查，例如：

```text
python <工作流>/scripts/call_agent.py vision "检查这张《饥荒》截图里手持物品是否正确贴在手上、有无错位或缺失" -i shots/held_item_crop.png
```

报告里要分开写：断言结果、截图复核结论，以及没有覆盖到的部分（多人同步、真实网络延迟、手柄输入、其他分辨率等）。

## 样例与离线测试

- 真机样例：[../tests/fixtures/client_sample/](../tests/fixtures/client_sample/)。
  - `sample_mod`：HUD 面板、借用原版长矛资源的物品、配方、模组 RPC，另有一个故意缺资源的物品。
  - `sample_client_mod`：纯客户端徽标，徽标文字由配置项决定。
  - `server.lua` + `client.lua` 是正例，在 build 762172 上实测 34 项断言全部通过，共 5 张截图（含脚下贴地特写），耗时约 2 分钟。
  - `negative_server.lua` + `negative_client.lua` 是反例，预期结果是 failed：缺失的 build、包围盒、物品栏贴图、悬空的蚊子共 5 项断言失败，另记下 5 条资源缺失。
- 离线测试：在 `mod-skills` 目录下运行 `python -m unittest discover -s dst-dedicated-server-testing/tests`，用假专服（`fake_server.py`）和假客户端（`fake_client.py`）跑完整流程，不会启动游戏。

样例命令（在 `dst-dedicated-server-testing` 目录下）：

```text
python scripts/dst_client_run.py --mod tests/fixtures/client_sample/sample_mod \
    --client-mod tests/fixtures/client_sample/sample_client_mod \
    --mod-config tests/fixtures/client_sample/mod_config.json \
    --server-behavior tests/fixtures/client_sample/server.lua \
    --client-behavior tests/fixtures/client_sample/client.lua --out <短路径>
```
