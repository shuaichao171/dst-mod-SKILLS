# 原版角色拆件参考库

## 入口与范围

参考库位于工作流根目录下的 `references/dst/vanilla_characters/`，由 `DST_CHARACTER_REFERENCE_DIR` 指定；只有本机绝对路径登记在宿主 `private/paths.md`。打开库根 `INDEX.md` 浏览角色与拆件总览，机器索引为 `catalog.json`。参考素材不放在 `private/`。

2026-12-04 按本机安装版 `databundles/scripts.zip` 中的 `DST_CHARACTERLIST` 与默认 `*_none` skin 映射，收录 **19 位可玩角色、54 个 build、5,720 张 PNG**：

- 19 个默认外观。
- 11 个基础状态：年龄、体型、变形、开花及强化态。
- 22 个默认幽灵，包括 Woodie 的三个变形幽灵。
- 2 个自然成长覆盖 build：Wilson 胡子与 Webber 蛛丝胡子。

没有把收藏皮肤、物品、伙伴生物或技能特效混入角色范围。清单和输入资源均保存 SHA-256；数量对应这个安装快照，不作为所有游戏版本的恒定人数或帧数。

## 默认外观与补充状态

各 build 位于 `builds/<build>/`，目录内包含同名 SCML、按 symbol 分目录的 PNG、`_contact_sheet.png`、`_source_reference.json` 与 `_reference_audit.json`。

| 角色 ID | 默认 build | 其他基础状态或成长覆盖件 |
| --- | --- | --- |
| `wilson` | `wilson` | `beard` |
| `willow` | `willow` | — |
| `wolfgang` | `wolfgang` | `wolfgang_mighty`、`wolfgang_skinny` |
| `wendy` | `wendy` | — |
| `wx78` | `wx78` | — |
| `wickerbottom` | `wickerbottom` | — |
| `woodie` | `woodie` | `werebeaver_build`、`weregoose_build`、`weremoose_build` |
| `wes` | `wes` | — |
| `waxwell` | `waxwell` | — |
| `wathgrithr` | `wathgrithr` | — |
| `webber` | `webber` | `beard_silk` |
| `winona` | `winona` | — |
| `warly` | `warly` | — |
| `wortox` | `wortox` | — |
| `wormwood` | `wormwood` | `wormwood_stage_2`、`wormwood_stage_3`、`wormwood_stage_4` |
| `wurt` | `wurt` | `wurt_powerup` |
| `walter` | `walter` | — |
| `wanda` | `wanda` | `wanda_young`、`wanda_old` |
| `wonkey` | `wonkey` | 隐藏可玩角色，按游戏源码收录 |

幽灵与角色的精确对应见 `catalog.json`，不要拼接名字猜测：例如 Wurt 是 `ghost_wurt`、Walter 是 `ghost_walter`，不带 `_build`。

## 画新分件时怎么用

1. 用户指定的目标 SCML 和运行时实际 Build 仍优先。本库用于选同职责、相近服装/头发结构的原版参考，不要求新角色匹配某一套固定 PNG 数。**本库只作位置参考**：取 symbol/帧号、画布、pivot、部件位置、肢体大致大小和摆放形状，不取任何外观（见[人物拆件的原版参考使用边界](../SKILL.md#原版参考的使用边界用户要求2026-12-05)）。
2. 从 `INDEX.md` 选角色与状态，先查看 `_contact_sheet.png`，再打开原尺寸的 `headbase`、`headbase_hat`、`torso`、`face` 与实际发型部件。
3. 头部不附脖子、衣领或肩膀，保留下颌/后脑轮廓。头颈挂点不代表头图要补颈柱；先单独检查头件，再检查与躯干的接缝。具体对照见[旺达](wanda-young-reference.md)与[Wilson](wilson-reference.md)。
4. 头发、五官、帽子替换、裙摆、手脚归属按实际 PNG 和目标 SCML 判断。旺达头底包含部分头发，Wilson 的主要发束独立；不能把一种结构强加给全体角色。
5. 保留源画布、透明留白、半透明像素与 pivot。不要把原版 PNG 按 alpha bbox 紧裁、批量删除低 alpha 边缘、视觉居中或把超界 pivot 夹进 `0..1`。`bbox` 用于检查可见范围，不替代原点契约。
6. 原版只是结构与位置参考，用户三视图是唯一的外观参考：脸型、发型、五官、服装和四肢造型都按三视图设计。用 ImageGen 绘制时不传原版 PNG 或原版拼装图作画面参考，只传由原版转成的中性灰剪影/包围框作位置引导。

## 数据与验证边界

- 本库从安装资源的 `build.bin` 和匹配图集恢复 PNG、画布、symbol、帧号及 pivot。动态 build 与对应 `.dyn` 图集配对后导出，缺图会报错，不制造透明占位来充数。
- 自动导出的 SCML **仅为 Build 素材清单与原点参考，没有动作时间轴**。它们不是原版作者的可编辑骨架，不证明姿态、遮挡层级、帧号到方向的对应或游戏内效果。需要动作时另找匹配动画包。
- PNG 的帧持续范围展开为独立编号，保留原图集解码结果；DXT 是有损源格式，不宣称恢复作者的未压缩原画。
- `roster_plan.json` 保存来源脚本成员与行号、原 ZIP/动态资源路径及哈希；`_source_reference.json` 记录每套来源、完整配对包与导出范围；`_reference_audit.json` 记录图片哈希、实际尺寸、透明状态、pivot 和完整性检查。
- `default_heads_overview.png` 是19个默认外观的头部/代表部件对照，`heads_overview.png` 包含54个build；均不是完整角色装配图。每套另有完整部件总览。
- 全量结构检查与代表性目视检查分开记录；不能把“全部 PNG 可解码”写成“每帧美术、动作或游戏加载都已验证”。

## 维护与复建

游戏素材、配对资源包与索引统一放在工作流 `references/dst/`。先前用户提供的旺达、Wilson 样本分别保存在同级 `wanda_young/`、`wilson/`，不被自动导出覆盖。本机来源路径在私有路径表登记，素材清单只引用占位名。

库内 `_tools/` 保存本次导出、独立检查和索引脚本。导出器按显式 `roster_plan.json` 校验安装文件哈希；来源变化或已有未验证目录会报错，不覆盖旧库。游戏更新后先重新核对 `DST_CHARACTERLIST` 和默认 skin/形态映射，再导入新的快照并更新目录、数量与校验记录。

图集适配器依据 [dyn_decrypt 的固定版本源码](https://github.com/UNOWEN-OwO/dyn_decrypt/blob/1c61bbbd09810aeb35b72a265bc52208fdbbe081/main.py)（MIT）；完整来源与许可证保存在库内 `_tools/decode_dyn_sources.txt`、`_tools/decode_dyn_LICENSE.txt`。PNG/SCML 导出复用工作流 `dst-asset-tools`，不修改安装资源。
