# AnimaChouka 自定义节点完整手册

- **节点源码**：[custom_nodes/ComfyUI-AnimaChouka/__init__.py](../custom_nodes/ComfyUI-AnimaChouka/__init__.py)
- **前端脚本**：[custom_nodes/ComfyUI-AnimaChouka/web/anima_chouka_seed.js](../custom_nodes/ComfyUI-AnimaChouka/web/anima_chouka_seed.js)
- **ComfyUI 分类 / 显示名**：分类 `anima`，显示名 **「Anima 抽卡（角色固定）」**

<p align="center">
  <img src="../assets/workflow-part1-prompt.png" alt="AnimaChouka 节点与左半区连线实景" width="760" />
</p>

该节点把早期需要 33 个节点手动串联的字符串拼接、`Raffle` 白/黑名单筛选、画幅切换与调试显示全部封装为一个单一节点，提供 **16 个输入参数（11 必填 + 5 选填）** 与 **5 个输出端口**。

---

## 一、输出端口（5 个）

| 端口 | 类型 | 说明 |
|---|---|---|
| `positive` | `STRING` | 拼装完成的完整正面提示词（含角色锚点、随机 tag、场景、光照、镜头、质量、画风、色调等） |
| `negative` | `STRING` | 最终负面提示词（在夜间抽卡时会自动追加排亮词） |
| `picked_tags` | `STRING` | 本次从 Danbooru 词库抽到的原始 tag 列表（纯调试参考，可接 `ShowText` 查看） |
| `width` | `INT` | 根据 `composition_mode` 与 `size_scale` 自动计算出的画布宽度（8 的倍数） |
| `height` | `INT` | 对应的画布高度（8 的倍数） |

标准 11 节点接法：

```text
AnimaChouka.positive ──▶ CLIPTextEncode (正面).text
AnimaChouka.negative ──▶ CLIPTextEncode (负面).text
AnimaChouka.width    ──▶ EmptyLatentImage.width
AnimaChouka.height   ──▶ EmptyLatentImage.height
```

> [!TIP]
> 工作流画布里的 `EmptyLatentImage` 预设 `1024 × 1024` 只是未连线时的兜底值。当 `width` / `height` 端口连上后，最终出图尺寸完全由 `AnimaChouka` 动态决定。

---

## 二、输入参数全表（16 个）

### 必填参数（11 个）

| 参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `seed` | `INT` | `0` | 抽卡种子（范围 `0` – `0xFFFFFFFFFFFFFFFF`）。前端扩展会自动提供「🎲 刷新随机种子」按钮 |
| `artists` | `STRING` | `tantanmen72\|tantanmen72\|@konya karasue\|@konya karasue` | 画师池，用 `\|` 分隔；支持通过重复次数控制抽中概率 |
| `min_tags` | `INT` | `10` | 单次从 Danbooru 词库最少抽取的 tag 数量（`1–50`） |
| `max_tags` | `INT` | `18` | 单次从 Danbooru 词库最多抽取的 tag 数量（`1–50`） |
| `whitelist_categories` | `BOOLEAN` | `True` | 开启后仅保留 23 个安全分类的 tag，屏蔽画风突变或杂项词 |
| `scene_mode` | `COMBO` | `random` | 场景主题模式（7 项可选） |
| `composition_mode` | `COMBO` | `random` | 构图与画幅分流模式（4 项可选） |
| `pose_mode` | `COMBO` | `random` | 姿势兜底模式（5 项可选） |
| `style_mode` | `COMBO` | `random` | 画风渲染模式（13 项可选） |
| `identity` | `STRING` | `gemini_cat, 1girl, solo, cat ears, cat tail, ...` | **角色固定核心词**（多行文本），始终拼接在最前方且受冲突保护 |
| `style` | `STRING` | `multi-tone shading, thin brown outlines, ...` | 自定义画风长文（仅在 `style_mode = custom` 时生效） |

### 选填参数（5 个）

| 参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `negative` | `STRING` | 内置长串 `DEFAULT_NEG` | 负面提示词模板（多行文本；留空则自动回退到内置默认值） |
| `tone_mode` | `COMBO` | `random` | 独立色调模式（5 项可选） |
| `building_boost` | `BOOLEAN` | `True` | 命中城市/高楼类场景时自动追加建筑玻璃反光与结构优化词 |
| `size_scale` | `FLOAT` | `1.0` | 分辨率缩放倍率（`1.0–2.0`，步长 `0.25`），受长边 `2048` 封顶保护 |
| `item_chance` | `FLOAT` | `0.25` | 额外手持/随身物品出现概率（`0.0–1.0`，步长 `0.05`） |

---

## 三、替换角色 LoRA 与自定义服装指南

这套节点和工作流设计的核心目标就是**「角色可替换 + 服装可自由定制」**，可以按需求采用以下两种方式：

### 方式 1：替换角色但保持随机抽卡（自动换装 + 随机场景）

1. 在工作流的 `LoraLoaderModelOnly` 节点更换你自己的角色 LoRA 文件并调整强度（Anima 常见 `0.6–0.75`）；
2. 修改 `AnimaChouka` 的 **`identity`** 参数，填入新角色的触发词与固定外貌（例如发色、瞳色、种族特征、固定饰品）；
3. 直接跑图即可。由于内置了 `_conflict()` 保护，抽卡池绝不会抽出发色/瞳色词来覆盖你的新角色。

### 方式 2：固定角色并指定特定服装（半自定义 / 精控）

- **轻量自定义服装**：直接在 `identity` 末尾加上你指定的服装词（例如 `..., wearing black pleated skirt, white cardigan, ribbon tie`），想再纯洁一点的话可以把 `min_tags` / `max_tags` 调小（如 `4–8`）减少额外衣物词抢戏。
- **完全手动精控**：如果希望 100% 按照自己写的服装与动作分镜出图、不希望 Danbooru 随机抽到其他服饰 tag，可以在主力工作流里直接断开 `AnimaChouka` 的文本连线，直接在正/负面 `CLIPTextEncode` 节点手写完整提示词（开发历程中也记录了纯手写分支 `anima_自由填词` 的配置思路）。

---

## 四、各 `mode` 枚举选项详解

### 1. `scene_mode`（7 项）

```text
random / modern / scifi / fantasy / nature / urban_outdoor / none
```

- `random`：在 `modern / scifi / fantasy / nature / urban_outdoor` 5 大主题池里随机抽取；
- `none`：不生成场景描述（适合纯人物立绘测试）。
- 除此之外，另有 55% 概率从词库 `physical_locations` 分类（约 596 条）中再叠加一条辅助环境词。

### 2. `composition_mode`（4 项，同时决定输出画幅）

```text
random / portrait / scenery / poster
```

| `composition_mode` | 构图池倾向 | 输出尺寸池（`width × height`） |
|---|---|---|
| `scenery` | 极远景 / 环境叙事 / 航拍小人 | 横屏池：`1344×768` / `1216×832` / `1536×640` / `1344×832` |
| `poster` | 大留白 / 居中海报视觉 | 竖屏池：`832×1216` / `768×1344` / `896×1152` / `1024×1024` |
| `portrait` | 半身 / 特写 / 肖像 / 七分身 | 通用池 `SIZE_POOL`（含 `1024²`、`2:3`、`3:4`、`768×1344` 等横竖 7 档） |
| `random` | 随机抽取 `portrait / poster` 之一（不再抽 `scenery`，避免角色被压成远景小点） | 通用池 `SIZE_POOL` |

### 3. `pose_mode`（5 项）

```text
random / standing / sitting / lying / dynamic
```

节点会先检查本次抽到的 `picked_tags` 中是否已经包含站、坐、躺、跳等姿势词；**只有当随机 tag 里没有姿势时**，才从 `pose_mode` 对应的池子里补一个姿势，避免姿势冲突打架。

### 4. `style_mode`（13 项）

```text
custom / random / random_multi / multi_tone / multi_tone_warm / multi_tone_cool /
anime_cel / painterly / watercolor / retro90s / minimal / dark_drama / ink_wash
```

- **`custom`**：使用你在 `style` 参数里手写的长文描述；
- **`random`**：在 7 种扩展画风池（`anime_cel` / `painterly` / `watercolor` / `retro90s` / `minimal` / `dark_drama` / `ink_wash`）里随机抽一种（不包含 `multi_tone*`）；
- **`random_multi`**：专门在 `multi_tone` / `multi_tone_warm` / `multi_tone_cool` 三个多色调变体里随机；
- **`multi_tone` / `multi_tone_warm` / `multi_tone_cool`**：同一套多色调模板的三个变体，其中 warm / cool 会额外注入暖色 / 冷色阴影与高光（`warm-tinted shadow colors, warm highlights` / `cool-tinted shadow colors, cool highlights`），不再是逐字节相同的三份文本；
- **其他具体项**：直接套用对应的内置画风模板（此时会忽略 `style` 文本框内容）。

### 5. `tone_mode`（5 项）

```text
random / muted / warm / cool / natural
```

色调与画风**独立解耦**：`random` 会在冷调、暖调、低饱和柔和与自然色调之间自由搭配。

- 色调池**只描述整体调色板**，不含光照 / 时间词（时间与天气由 `TIME_POOL` / `WEATHER_POOL` 单独控制），避免出现「正午 + 冷月光」这类自相矛盾；
- `_conflict()` 会额外拦截所有 `*_theme` 主题色 tag，因此 `tone_mode` 是改变整体配色的唯一开关。

---

## 五、核心底层机制揭秘

### 1. 画师权重池写法（`|` 分隔 + 重复加权）

源码使用 `rng.choice([a.strip() for a in artists.split('|') if a.strip()])` 进行等概率抽取：

| 想要的效果 | `artists` 写法 |
|---|---|
| 两位画师 50% / 50% | `tantanmen72\|tantanmen72\|@konya karasue\|@konya karasue` |
| 画师 A 占 75%，画师 B 占 25% | `A\|A\|A\|B` |
| 锁定单画师测试画风 | `@konya karasue` |

### 2. 23 类安全白名单（`ALLOWED_CATS`）与角色保护（`_conflict()`）

开启 `whitelist_categories = True` 后，节点从 `taglists-general.txt` 随机抽取一行，最多尝试 30 次直到满足 `len(cand) >= max(3, min_tags)`：

- **只放行 23 个安全分类**：包含服饰配饰（`clothes_and_accessories`）、背景物件（`background_objects`）、动作姿势、表情情绪、单/双手持有物品、物理地点、光照 VFX 与机位构图等。
- **剔除危险分类**：例如主动移除 `artstyle_technique`，避免突然抽到 `chibi` / `oekaki` 导致画风失控；黑名单 `BLACKLIST` 同时过滤多人词（`multiple_girls`、`2girls`）、`monochrome`、`pointy_ears` / `elf_ears`、断手词（`disembodied_hand`）、会被视角池接管的镜头词，以及与单人角色卡语义冲突或会引入多余主体 / 伪影的 `kiss` / `kissing` / `muscular` / `afterimage`；相机距离池也已移除 `extreme long shot`。
- **`_conflict()` 防跑脸过滤**：自动丢弃任何以 `_hair` / `_eyes` 结尾的 tag、含括号的角色来源词、`*_background` 词与肤色词（如 `pale_skin`、`dark_skin`），保护 `identity` 永远不被随机词污染；此外所有 `*_theme` 主题色 tag 也会被丢弃，避免绕过 `tone_mode` 随机改整体配色。

### 3. 完整提示词拼接顺序

节点最终按以下顺序用 `, ` 拼装 `positive`：

1. `artist`（画师）
2. `identity`（角色固定特征与自定义服装）
3. `picked`（随机抽取并把 `_` 转为空格后的 Danbooru tags）
4. `scene` + `env_extra`（主题场景 + 55% 概率叠加的环境词）
5. `time_of_day` + `time_boost`（85% 概率时间词；昼夜互斥强化）
6. `weather`（75% 概率天气词）
7. `item`（按 `item_chance` 概率追加手持/随身物品）
8. `pose_tag`（仅当 `picked` 未包含姿势时补足）
9. 镜头组合（`comp, angle, gaze` 必带 + 95% 构图法则 + 70% 光学镜头 + 55% 相机距离）
10. `QUALITY_WORDS`（内置质量词：`masterpiece, best quality, ..., score_9, score_8, year 2025`）
11. `style_text`（画风描述）+ `tone_text`（色调描述）
12. `BUILDING_BOOST`（条件触发，见下文）

### 4. 条件触发优化：建筑增强 & 昼夜互补

- **建筑增强（`building_boost`）**：仅当 `scene`、`env_extra` 或 `picked` 中包含城市、街道、高楼、天台、桥梁等关键词（`BUILDING_HINTS`）时，才会在末尾追加玻璃幕墙与阳光反射描述（`BUILDING_BOOST`），绝不污染自然风景图。
- **夜间自动排亮**：当抽到 `night / midnight / evening / dusk / twilight / blue hour` 时，正面注入 `NIGHT_BOOST`（低照度暗调），同时**负面自动追加 `NIGHT_NEG`**（屏蔽 `bright day / daylight / sunlight`），确保夜景氛围拉满。
- **白天强化按场景收敛**：抽到白天时间词时不再无条件注入强光词，`DAY_BOOST` 减弱为 `daylight, soft sunlight, even illumination`；若场景、天气或抽到的 tag 已经足够亮（雪地、冰原、沙漠、海滩、云海、月面、盐湖、花田等 `BRIGHT_SCENE_HINTS`），则完全不再追加，避免过曝发白。

### 5. `size_scale` 与长边 `2048` 封顶防黑边

当 `size_scale > 1.0` 时，宽高同步放大；若放大后的最长边超过 `MAX_SIDE = 2048`，会按比例整体收口至长边不超过 `2048`，并四舍五入对齐到 **8 的倍数**，避免超大画布边缘注意力退化产生黑边。

---

## 六、前置词库与运行排查

`AnimaChouka` 按以下优先级查找 `taglists-general.txt` 与 `categorized_tags.txt`：

1. 环境变量 `ANIMA_CHOUKA_LISTS_DIR`
2. 同级插件目录 `<ComfyUI>/custom_nodes/ComfyUI-Raffle/lists/`
3. 本节点自身目录 `<ComfyUI>/custom_nodes/ComfyUI-AnimaChouka/lists/`

**常见小问题**：
- 抽到不满意的图时，只改动 `AnimaChouka` 的 `seed` 即可换一套词条；如果想保留这套好看的提示词微调动作细节，保持 `AnimaChouka.seed` 不变，只改 `KSampler.seed`。
- 若遇到 `FileNotFoundError`，请确认已安装 `ComfyUI-Raffle` 词库或已正确设置环境变量 `ANIMA_CHOUKA_LISTS_DIR`。
