# Wilson 人物拆件参考

用于 DST 玩家角色分件的边界、symbol、帽子替换和 pivot 对照。新角色外观以用户设定为准；已有目标 SCML 与实际 PNG 的结构优先于本样本。

## 素材位置与证据范围

- 素材目录为工作流根目录下的 `references/dst/wilson/`，对应 `DST_WILSON_REFERENCE_DIR`；本机绝对路径登记在宿主私有路径表。素材放在 `references/`，来源目录通过 `DST_WILSON_SOURCE_DIR` 登记。
- 入口为 `wilson.scml`。本次样本包含 **15 个 symbol、132 张 PNG**；PNG 数量与 SCML 声明一致，无缺图、尺寸不符或全透明/近全透明占位图。
- **这个 SCML 不是动作骨架**：只有 `bank0/animation0`，`length="33"`、`interval="33"`，mainline 为空，没有 timeline、bone_ref 或 object_ref。可读取文件、尺寸与 pivot，不能从中证明装配层级、动画、帧号对应方向或游戏运行效果。
- 已实际查看全部 `headbase`、`headbase_hat`、`hair`、`hair_hat`、`torso` 帧，以及下表的五官和图标示例。文件尾号不作为未经验证的方向或动作映射。

## 先看的图

以下路径均相对于参考目录；打开实际 PNG 判断内容。

| 对照目的 | 参考文件 | 已观察到的结构 |
| --- | --- | --- |
| 头部下边界 | `headbase/headbase-0.png`、`headbase/headbase-4.png` | 浅色头底、耳部与完整尖下巴；没有附带脖子、衣领或肩膀 |
| 侧面头型边界 | `headbase/headbase-1.png` | 不对称头型、耳部和尖下颌；侧凸与尖下巴不是需要裁掉的颈柱 |
| 戴帽头部边界 | `headbase_hat/headbase_hat-0.png`、`headbase_hat/headbase_hat-1.png`、`headbase_hat/headbase_hat-4.png` | 仍保留下颌与耳部，头顶轮廓与普通头底不同，同样不带脖子 |
| 主要发型分层 | `hair/hair-0.png`、`hair/hair-1.png`、`hair/hair-2.png` | 主要尖簇发型与顺形排线独立于头底 |
| 帽子发型替换 | `hair_hat/hair_hat-0.png`、`hair_hat/hair_hat-1.png`、`hair_hat/hair_hat-2.png` | 独立的较短发型轮廓；按目标模板的实际图形与 pivot 配准，不凭名称裁切普通发型 |
| 领口归属 | `torso/torso-0.png`、`torso/torso-3.png`、`torso/torso-6.png` | 领口、连接上缘与红条纹背心属于躯干；不能把这些区域附加到头件 |
| 五官分层 | `face/face-0.png`、`face/face-4.png`、`face/face-14.png`、`face/face-32.png` | 独立眼睛与其他五官/表情覆盖件，不是完整头底 |
| 图标与身体部件的区别 | `swap_icon/swap_icon-0.png` | 有可见内容的木牌式轮廓图标；不是脸部底图，也不是透明占位 |

`headbase/headbase-3.png`、`headbase_hat/headbase_hat-3.png`、`hair/hair-3.png` 和 `hair_hat/hair_hat-3.png` 呈骨骼样或碎片状特殊外观，不据此认定普通方向或具体运行状态。

## 无脖子与保留下巴

- 头件止于正常下颌/后脑轮廓，不附颈柱、喉部条带、衣领、肩膀或胸口。**保留 Wilson 式尖下巴、耳部和正常侧面头型；无脖子不等于把下颌削平。**
- 颈/领连接从躯干侧按目标模板处理。逻辑挂点可以处于轮廓附近或透明区，不能因为 pivot 名叫头颈连接点就给头图补一截脖子。
- 通用关节遮挡余量不能跨越解剖边界。逐张检查普通头件和帽子版头件，再重组检查接缝；不能仅靠塞入领口或透明遮挡隐藏错误颈段。

## 与旺达样本的区别

Wilson 的主要尖簇发型位于独立 `hair`，并另有 `hair_hat`；旺达年轻态的 `headbase` 已含部分卷发，其 `hair` 还包含钟表帽饰、发束和发髻形态。两者说明：**头发归属由实际 PNG 和目标 SCML 决定，不存在所有角色都必须把头发全部从 headbase 剥离的通用规则。**

Wilson 样本有 `swap_icon`，旺达样本有 `swap_face` 和 `skirt`；不要仅因名称相似就当成同一种覆盖件，也不要把某个角色的帧数强加给另一个角色。

## 部件清单与 pivot

| symbol | 样本 PNG 数 |
| --- | ---: |
| `headbase` / `headbase_hat` | 5 / 5 |
| `hair` / `hair_hat` | 4 / 4 |
| `face` / `cheeks` / `swap_icon` | 33 / 2 / 1 |
| `torso` / `torso_pelvis` | 11 / 11 |
| `arm_upper` / `arm_upper_skin` / `arm_lower` | 7 / 3 / 7 |
| `hand` / `leg` / `foot` | 20 / 11 / 8 |

SCML 有 **6 个超出 `0..1` 的 pivot**，分别属于：

- `torso/torso-6.png`
- `torso/torso-7.png`
- `torso/torso-10.png`
- `foot/foot-4.png`
- `foot/foot-5.png`
- `foot/foot-7.png`

替换该模板时保留文件路径、画布、pivot 和语义挂点，不将超界 pivot 自动夹到画布内，也不使用视觉居中代替它们。仅借鉴结构时，不要求新角色凑齐 132 张图。

同类对照：[旺达年轻态人物拆件参考](wanda-young-reference.md)。
