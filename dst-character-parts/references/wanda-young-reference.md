# 旺达年轻态人物拆件参考

用于 DST 玩家角色分件的边界、symbol 和 pivot 对照。角色外观仍以用户的立绘/三视图为准，已有目标 SCML 的结构优先于本样本。

## 素材位置与适用范围

- 素材目录：工作流根目录下的 `references/dst/wanda_young/`，对应 `DST_WANDA_YOUNG_REFERENCE_DIR`；本机绝对路径登记于 `private/paths.md`。
- 入口文件：`wanda_young.scml`。同目录有 15 个 symbol 文件夹、149 张 PNG；样本完整性已核对，无缺图、尺寸不符或全透明占位帧。
- 素材由用户提供并登记为原版旺达年轻态参考；参考库保留完整副本与逐文件 SHA-256，原文件不改动。素材放在 `references/`；来源目录通过 `DST_WANDA_YOUNG_SOURCE_DIR` 在私有路径表中登记。
- **这个 SCML 不是动作骨架**：只有 `bank0/animation0`（33ms），mainline 为空，无 timeline、bone_ref 或 object_ref。它可以提供文件、尺寸、pivot 清单，不能证明装配层级、动作效果、方向映射或 30 FPS 编译结果。

## 先看的图

以下路径均相对于参考目录；实际打开 PNG，不凭名称推断内容。

| 对照目的 | 参考文件 | 已观察到的结构 |
| --- | --- | --- |
| 头部下边界 | `headbase/headbase-0.png`、`headbase/headbase-1.png`、`headbase/headbase-4.png` | 完整下颌收口，没有附带脖子、衣领或肩膀；包含部分头发 |
| 戴帽头部边界 | `headbase_hat/headbase_hat-0.png`、`headbase_hat/headbase_hat-1.png`、`headbase_hat/headbase_hat-4.png` | 同样不带脖子；戴帽版本仍需单独核对轮廓 |
| 背脑轮廓 | `headbase/headbase-2.png` 及对应 `headbase_hat` 帧 | 发髻下方有短小肤色轮廓，不能据此延长为脖子 |
| 领口归属 | `torso/torso-0.png`、`torso/torso-1.png`、`torso/torso-2.png` | 领口和上胸属于躯干；没有证据表明这里必须画一段可见肤色脖子 |
| 五官分层 | `face/face-0.png`、`face/face-4.png`、`face/face-14.png`、`face/face-32-0.png` | 五官/表情是独立覆盖件，不与头底图合成唯一图片 |
| 头发名称的实际含义 | `hair/hair-0.png`、`hair/hair-1.png`、`hair/hair-2.png` | 有钟表帽饰、发束和发髻形态；不能统一解释成一整块长后发 |
| 替换覆盖件 | `swap_face/swap_face-0.png` | 独立眼镜覆盖件，不能按名称当成脸部底色 |

`headbase/headbase-3.png` 与 `headbase_hat/headbase_hat-3.png` 是骨骼样特殊外观，不作为普通方向帧。文件尾号不是已验证的正/侧/背方向表；缺少实际动作或装配参考时，不按序号强行配对。

## 头部不能有脖子

1. 头件的实体轮廓在正常下颌/后脑处结束，不附脖子、颈柱、喉部条带、衣领、肩膀或胸口。保留正常下巴，不通过削平或截短下颌制造“无脖子”。
2. 颈/领连接在躯干侧按目标模板处理。不要把这句话解释成必须新画一截脖子；是否有可见肤色连接由实际造型与装配决定。
3. 逻辑头颈 pivot 不等于头图必须含颈部像素。挂点可以位于轮廓附近或透明区，必要的遮挡通过躯干侧覆盖、层级和配准实现。
4. 通用“隐藏关节补全/10%～15% 重叠”不能越过部件的解剖归属，不能成为给头部增加颈柱的理由。
5. 单件检查先于拼合：正、侧、背和戴帽版本逐张查看下边界；多出的脖子应回到图像编辑工具修正，不能只把它缩短、变透明或塞进衣领。重新检查 pivot 后再验证转头和接缝。

可直接加入头部 ImageGen 提示词：

```text
Draw a detached head sprite only. End the skin silhouette at the complete natural jaw/chin or rear-head contour. No neck, neck stump, neck cylinder, throat strip, collar, shoulders, or torso. Preserve the full chin; do not cut off the lower jaw. The neck/collar connection belongs to the torso-side assembly, not to visible pixels added below this head. Follow the target template for hair and facial-feature layers. Keep genuine transparent padding and the intended attachment pivot.
```

身份参考与结构参考应在提示中分开标注：用户三视图约束角色是谁；旺达对应 PNG 只约束切口、层次与连接方式。不要将旺达的发型、脸型、配色或全部帧数移植到新角色。

## 部件清单与配准

| symbol | 样本 PNG 数 |
| --- | ---: |
| `headbase` / `headbase_hat` | 5 / 5 |
| `face` / `swap_face` / `cheeks` | 42 / 8 / 2 |
| `hair` | 4 |
| `torso` / `torso_pelvis` / `skirt` | 11 / 11 / 5 |
| `arm_upper` / `arm_upper_skin` / `arm_lower` | 7 / 3 / 7 |
| `hand` / `leg` / `foot` | 20 / 11 / 8 |

头发是否并入头底、裙摆如何分层、手与前臂是否分开，都读取目标 PNG/SCML 后决定；此样本中手、腿、脚和裙摆独立。若任务是替换该模板，应保持其路径、画布与 pivot；若只是借鉴拆分，不要求新角色凑齐相同的 149 张图。

SCML 有 6 个超出 `0..1` 的 pivot，不能自动夹到画布内，也不能用视觉居中代替它们。可用本技能的 `scripts/scml_parts_plan.py` 读取清单，用 `scripts/audit_parts.py` 检查文件契约；这些静态检查不会判定“头部是否带脖子”，也不能补足本样本缺失的动作装配证据。
