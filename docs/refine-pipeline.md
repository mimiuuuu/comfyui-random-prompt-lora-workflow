# 实验性精修链与 8 GB 显存调优笔记

> [!NOTE]
> **实验状态声明**：本篇记录的四步精修链（快修 / SAM3 自动遮罩 / FLUX 背景重绘 / Qwen 重打光）以及 `MiaoMiao` 换底模分支，目前均为**个人调整中的实验性方案**，效果稳定性与边缘一致性仍在持续打磨中，因此本仓库**暂未上传这些分支的 JSON 文件**（稳定发布的工作流见 [`workflows/draw/anima_抽卡_角色固定_超分版.json`](../workflows/draw/anima_抽卡_角色固定_超分版.json)）。本文仅沉淀已探索出的架构思路与关键参数，方便后续结合 Roadmap 中的「自动采样精修与建筑线条拉直」继续迭代。

<p align="center">
  <img src="../assets/sample-sunset-camera.jpg" alt="手动精修背景效果预览：夕阳观景台" width="620" /><br/>
  <sub><b>手动精修背景阶段性效果预览</b>：保留人物主体与动漫手绘感的同时替换背景与夕阳光影（Roadmap 中「背景自动采样精修与建筑结构拉直」的参考目标）</sub>
</p>

当抽卡工作流已经跑出满意的人物动作与构图，但对**背景杂乱度、建筑透视或光影氛围**不满意时，不再重新盲盒抽卡，而是尝试把成品送入「四步精修链」做定向修饰。

---

## 一、精修链整体架构（文件接力设计）

```mermaid
flowchart LR
    Draw["抽卡主力<br/>(anima_chouka_up_00154_.png)"] --> S0["Stage 0: 快修<br/>(手涂遮罩 + 0.30 低重绘)"]
    Draw --> S1["Stage 1: 自动遮罩<br/>(SAM3 分割 → mask_auto.png)"]
    S1 -->|"输入: 原图 + mask_auto.png"| S2["Stage 2: FLUX 背景重绘<br/>(GGUF Q4 + 4 节点色彩驯化)"]
    S2 -->|"输入: 重绘后成图"| S3["Stage 3: Qwen 重打光<br/>(Edit 2509 + Relight + 4 步加速)"]
    Draw -.->|"只想重打光时可直接跳过 Stage 1/2"| S3
```

### 为什么不用一张巨型连线工作流，而拆成 4 个文件？

- **8 GB 显存刚性约束**：SAM3（1.75 GB）、FLUX GGUF Q4（6.34 GB + 双文本编码器）、Qwen-Image-Edit 2509（19.03 GB fp8）不可能在单张工作流中优雅并存。拆成独立文件并通过 `LoadImage` / `SaveImage` 传递中间产物，每跑完一步即可彻底释放显存。
- **灵活插队与跳步**：构图好但光影差，可以直接把原图送进 Stage 3 重打光；想微调细节则走 Stage 0；需要大换背景才走 Stage 1 → Stage 2。
- **使用代价**：工作流默认加载样例文件名 `anima_chouka_up_00154_.png`（及 `mask_auto.png`），每次换新图精修时，**需要手动在各阶段的 `LoadImage` 节点更换文件名**。

---

## 二、各阶段工作流详解

### Stage 0：`anima_精修_0_快修.json`（15 节点 · 手动轻量档）

> 适用场景：人物已经满意，只想微调背景细节或局部小瑕疵。

```text
LoadImage → ImageScaleBy(1.0) → VAEEncode
                                   ↓
手涂遮罩 → InvertMask → GrowMask(-6) → SetLatentNoiseMask → KSampler(12 步 / CFG 5.0 / er_sde / beta / denoise 0.30)
```

- **操作方法**：在 `LoadImage` 上右键 **Open in MaskEditor**，用画笔涂白需要保护的人物区域。
- **核心参数**：
  - `InvertMask`：翻转后变为「涂过的地方保护不重绘，未涂区域进入重绘」；
  - `GrowMask(-6)`：向内微缩 6 px，多留一点边缘保护防止人物发丝被背景吞噬；
  - `denoise = 0.30` / `12 步`：恰好够微调背景细节，又不会破坏原有画风。

---

### Stage 1：`anima_精修_1_自动遮罩.json`（11 节点 · SAM3 自动分割）

> 适用场景：懒得手涂遮罩，由模型自动把人物与紧贴人物的随身道具一起框进保护区。

```text
LoadImage
   ├─▶ SAM3["person"]      ┐
   ├─▶ SAM3["camera"]      ├─▶ MaskComposite(add) ×2 ─▶ GrowMask(120) ─▶ InvertMask ─▶ SaveImage("mask_auto")
   └─▶ SAM3["a red stool"] ┘
```

- **依赖模型**：`sam3.1_multiplex_fp16.safetensors`（置信度 `0.2`，由 `ComfyUI-Easy-Sam3` 加载并在运行后释放）。
- **核心设计**：
  - 支持同时写多个语义提示词（样例中合并了 `person` + `camera` + `a red stool`），可根据你画面里人物手里的道具或座椅自行修改提示词；
  - **`GrowMask(+120)`**：大幅外扩 120 像素，把紧邻人物边缘的手持道具、桌角或衣物飘带一并划入保护区，避免下一步 FLUX 重绘背景时出现割裂边缘；
  - 输出 `mask_auto.png`（黑 = 保护人物区域，白 = 允许背景重绘区域）。

---

### Stage 2：`anima_精修_2_FLUX背景.json`（17 节点 · 背景替换 + 色彩驯化）

> 适用场景：彻底重绘背景（例如换成透视工整的城市街道、落地窗或建筑群）。

```text
FLUX GGUF Q4 + DualCLIP(clip_l + t5xxl_fp8) + ae.safetensors
   ↓
LoadImage → ImageScaleToTotalPixels(1.2 MP) → VAEEncode
LoadImageMask("mask_auto.png") ──────────────▶ SetLatentNoiseMask
CLIPTextEncode(背景词) → FluxGuidance(3.5) ──▶ KSampler(20 步 / CFG 1.0 / euler / simple / denoise 0.55)
   ↓
VAEDecode → 4 节点色彩链路 → SaveImage("anima_flux_repair")
```

- **8 GB 显存红线**：`ImageScaleToTotalPixels` 设为 **`1.2`**（百万像素）。实测 `1.2` 又快又稳，如果拉到 `2.0` 在 8 GB 显存下极易溢出卡死。
- **灵魂所在：4 节点色彩驯化链路（`ComfyUI_LayerStyle`）**
  直接用 FLUX 生成的背景往往偏写实、饱和度过高，与 Anima 二次元人物格格不入。以下 4 个节点负责把 FLUX 背景「驯化成动漫风」：

  | 节点 | 参数 | 作用 |
  |---|---|---|
  | `LayerColor: ColorAdapter` | `30` | 把 FLUX 重绘区域的色域温和拉回原图整体色调 |
  | `LayerColor: Color of Shadow & Highlight` | `0.99 / 1.02`, `0.25 / 1.02` | 冷暖分离：暗部略偏冷，高光略偏暖 |
  | `LayerFilter: SoftLight` | `0.2`, `-10`, `25` | 柔光叠加，磨平 FLUX 过硬的写实边缘锐度 |
  | `LayerFilter: Film` | `0.5, 0.5, 1.0, 0.3, 0.04, ...` | 电影摄影层：轻度暗角、胶片微颗粒与饱和度收口 |

---

### Stage 3：`anima_精修_3_重打光.json`（16 节点 · Qwen-Image-Edit 重打光）

> 适用场景：构图与背景都满意，但光影平淡，想改成「窗外日落强暖色逆光」「冷色月光」等戏剧化光照。

```text
Qwen-Image-Edit 2509 (fp8) + qwen_2.5_vl_7b + qwen_image_vae
   ├─▶ Relight LoRA (0.6) + Lightning 4-step LoRA (1.0)
   ↓
LoadImage → ImageScaleBy(0.7) ─▶ TextEncodeQwenImageEditPlus(自然语言光照指令)
LoadImageMask("mask_none.png") → InvertMask ──▶ SetLatentNoiseMask
   ↓
KSampler(4 步 / CFG 1.0 / euler / simple / denoise 0.68) → SaveImage("anima_v2_relight")
```

- **关键参数权衡**：
  - **`ImageScaleBy(0.7)`**：将输入分辨率压到约 1M 像素，保证 19 GB 的 fp8 编辑模型在 8 GB 显存机器上不卡死；
  - **`Relight LoRA = 0.6`**：经验甜蜜点；拉到 `0.8+` 光感更猛烈，但画面元素会开始重绘走样；
  - **`Lightning LoRA = 1.0` + `4 步`**：仅需 4 步即可完成高质量光影重构；
  - **`denoise = 0.68`**：在 `0.60`（保守原画风）和 `1.0`（彻底改画风）之间取得平衡；
  - **可选局部保护**：`mask_none.png` 默认全黑（全局参与重打光），如有特殊道具不想被改光，可传入局部白遮罩配合 `InvertMask` 实现局部免打光。

---

## 三、衍生分支：`anima_精修_MiaoMiao抽卡.json`（12 节点）

虽然文件名带着 `精修`，实际上它是**换用衍生底模 `MiaoMiaoHarem_Anima_1.6.safetensors` 的抽卡分支**，保留了与主力工作流对比测画风的参数配置：

| 参数项 | `anima-base-v1.0` 主力线 | `MiaoMiaoHarem_Anima_1.6` 分支 |
|---|---|---|
| 角色 LoRA 权重 | `0.65` | **`0.60`** |
| `AnimaChouka` 画风模式 | `custom` | **`multi_tone`** |
| CFG | `5.0` | **`4.5`** |
| 采样器 / 调度器 | `er_sde` / `beta` | **`euler` / `normal`** |
| 输出保存 | 单路 `anima_chouka_up` | 双路 `miaomiao_chouka` + `miaomiao_chouka_raw` |
