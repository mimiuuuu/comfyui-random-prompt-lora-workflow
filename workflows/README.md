# 工作流发布与依赖清单

为确保仓库里提供的每一份工作流都能清晰区分稳定度与用途，**本目录收录 3 个稳定版工作流（`draw/`）与 1 个实验版工作流（`experimental/`）**。

---

## 一、已发布的稳定工作流（`draw/`）

| 工作流 | 节点数 | 定位与特点 | 采样参数 |
|---|---|---|---|
| [draw/anima_抽卡_角色固定_超分版.json](draw/anima_抽卡_角色固定_超分版.json) | **15** | **基础主力版 (v1)**：可替换角色 LoRA 锁定外貌 + `AnimaChouka` 结构化 Danbooru 随机抽卡 + `VRAM_Debug` 超分前卸显存 + RealESRGAN 4x 放大缩回 2x | 30 步 / CFG 5.0 / `er_sde` / `beta` |
| [draw/anima_抽卡_角色固定_超分版_优化.json](draw/anima_抽卡_角色固定_超分版_优化.json) | **18** | **优化版 (v1-opt)**：在主力版基础上更换采样器，并补齐 1024 原图另存与本次 tag 的显示/落盘 | 21 步 / CFG 4.4 / `euler` / `simple` |
| [draw/anima_抽卡_角色固定_原图几何_人物精修版_v2.json](draw/anima_抽卡_角色固定_原图几何_人物精修版_v2.json) | **43** | **✅ 稳定推荐版 (v2，已脱敏)**：A 轨原版一采 + 唯一 1 遍 RealESRGAN → `Orig_2K` 锁定规整几何；SAM3 自动人物遮罩 + B 轨自适应人物柔美精修（大特写自动跳过）+ 无损贴回 | A 轨 30 步 / CFG 5.0；B 轨 `0.58/0.28` + `CFGZeroStar` + `Shift=2.5` |

> [!TIP]
> 新上传的 **v2 稳定版** 与 **v3 实验版** 均已完成脱敏：角色 LoRA 设为占位 `your_character_lora.safetensors`，`identity` 设为 `"your_trigger_word, 1girl, solo, long silver hair, blue eyes, hair ribbon"`，`artists` 留空。导入后替换这两处即可使用。

> [!TIP]
> 如果你偶尔只想快速跑 1K 构图而不希望等超分步骤，无需更换工作流：在 ComfyUI 画布选中超分相关节点按 `Ctrl+B` 跳过（Bypass），将 `VAEDecode` 直接连到 `SaveImage` 即可。

---

## 二、优化版相对主力版改了什么

| 项目 | 主力版（15 节点） | 优化版（18 节点） |
|---|---|---|
| 采样器 / 调度器 | `er_sde` / `beta` | `euler` / `simple` |
| 步数 / CFG | 30 / 5.0 | 21 / 4.4 |
| 负面提示词 | 内置长串 | 精简为通用质量词（去掉与色调参数对冲的词） |
| 输出 | 仅 2x 超分图 | 2x 超分图 + 1024 原图 + 本次 tag 显示/落盘 |
| 额外依赖 | — | `ComfyUI-Custom-Scripts`（`ShowText` / `SaveText`） |

> [!NOTE]
> 采样器是这一版最大的质量收益来源：固定抽卡种子与采样种子的同种子对照中，`er_sde` 会出现多出黑猫、手指畸形与圆形伪影，`euler` 四组（21/30 步、CFG 4.4/5.0、`simple`/`beta`）全部干净；步数与 CFG 在 `euler` 下无可见差别，因此取更快的 21 步 / 4.4。

---

## 三、稳定工作流环境依赖

### 1. 自定义节点插件

| 插件包 | 提供节点 | 说明 |
|---|---|---|
| [ComfyUI-AnimaChouka](../custom_nodes/ComfyUI-AnimaChouka/README.md) | `AnimaChouka` | 本仓库自带，负责 16 参数结构化抽卡与动态画幅计算 |
| `ComfyUI-Raffle` | — | 提供前置词库 `lists/taglists-general.txt` 与 `lists/categorized_tags.txt`（也可通过环境变量 `ANIMA_CHOUKA_LISTS_DIR` 指定） |
| `ComfyUI-KJNodes` | `VRAM_Debug` | 超分前强制清空缓存并卸载主模型，保证 8 GB 显存不爆 |
| [`ComfyUI-Custom-Scripts`](https://github.com/pythongosssss/ComfyUI-Custom-Scripts) | `ShowText\|pysssss`、`SaveText\|pysssss` | 仅优化版需要：显示本次抽到的 tag，并追加写入 `output/anima_chouka_tags.txt` |

### 2. 模型文件（需自行放入 ComfyUI 对应目录）

- `unet/` 或 `diffusion_models/`：`anima-base-v1.0.safetensors`
- `clip/`：`qwen_3_06b_base.safetensors`（⚠️ `CLIPLoader` 的 `type` 必须设为 `stable_diffusion`）
- `vae/`：`qwen_image_vae.safetensors`
- `loras/`：任意 Anima 角色 LoRA（v2 稳定版与 v3 实验版已脱敏为占位 `your_character_lora.safetensors`，默认权重 `0.65`；请替换为你的角色 LoRA）
- `upscale_models/`：`RealESRGAN_x4plus_anime_6B.pth`

### 3. 稳定版 v2 额外依赖

- **插件**：`ComfyUI-Easy-Sam3`、`ComfyUI-Impact-Pack`、`ComfyUI_LayerStyle`、`ComfyUI-Custom-Scripts`
- **模型**：`sam3.1_multiplex_fp16.safetensors`（SAM3 人物分割）、`anima-highres-aesthetic-boost.safetensors`（公共美学 LoRA，B 轨权重 `0.28`）、Ultralytics 人脸检测模型

---

## 四、实验版本工作流（`experimental/`）

| 工作流 | 节点数 | 定位与核心链路 |
|---|---|---|
| [experimental/anima_抽卡_角色固定_写实场景_电影镜头版_v3.json](experimental/anima_抽卡_角色固定_写实场景_电影镜头版_v3.json) | **61** | **🧪 实验版 (v3，已脱敏)**：二次元人物 × 写实实拍背景 × 电影镜头景深（5 大分组） |

### v3 五大模块流程
1. **① Anima 一采 + 单遍 RealESRGAN → `Orig_2K`**
2. **② `SAM3` + `DepthAnythingV2` + `AnimaCleanPlatePrep` + 单次 `ViTMatte(local)`**（防渗底板 + 闭合/突出手持物保护 + 发丝抠图）
3. **③ B 轨自适应二次元人物精修**（仅人物，大特写自动跳过）
4. **④ `Z-Image-Turbo` 全图 Clean Plate 材质化（`denoise=0.56`）+ `AnimaLightComposite` 物理打光融合**
5. **⑤ `AnimaOpticalLens V2` 连续条状焦平面 35mm 电影镜头**（可开关，附焦平面等高线预览）

### v3 额外依赖与 8GB 显存说明
- **额外插件**：`comfyui_controlnet_aux`（`DepthAnythingV2Preprocessor`）、`ComfyUI_LayerStyle`（`LayerMask: MaskEdgeUltraDetail V2`）、`ComfyUI-AnimaChouka` 全套 5 节点（需 `pip install -r custom_nodes/ComfyUI-AnimaChouka/requirements.txt`）
- **额外模型**：`depth_anything_v2_vitl.pth`、`z_image_turbo_int8_convrot.safetensors`、`qwen_3_4b_fp4_mixed.safetensors`（`CLIPLoader` 类型 `lumina2`）、`ae.safetensors`
- **8 GB 显存保护**：工作流内关键切换点共部署 **3 次 `VRAM_Debug` 自动卸载**（Anima→抠图、抠图→Z-Image、Z-Image→合成），避免跨底模显存溢出。

> [!WARNING]
> **实验版已知局限（请按需选用）**：
> - `v3` 在**柔和光影、花田、大景深类**场景表现较好；
> - 在**高反差强逆光、光滑反光地面、不锈钢反射或紧贴亮窗的透明反光手持道具**（如玻璃饮料瓶）场景下，后期“先抠后贴”架构存在物理上限，可能出现 `ViTMatte` 穿透透明物体或反光不连续现象；
> - 全局无遮罩 `Z-Image-Turbo (denoise=0.56)` 在复杂几何场景下仍可能轻微改写原图结构（更强结构锁定方案仍在探索中）；
> - 使用前请在节点内替换 `your_character_lora.safetensors`、`identity` 与可选的画师 tag。

---

## 五、其他未上传的早期测试分支说明

开发过程中还曾测试过无超分直出 / 纯手写 / 画风批量 / `MiaoMiao` 底模及早期四步精修链等分支，目前均已归档或在对应文档中记录思路与参数：

- **无超分直出 / 纯手写 / 画风批量 / MiaoMiao 底模分支**：见 [开发历程与演进记录](../docs/dev-journey.md)
- **四步精修链思路（手涂快修 / SAM3 自动遮罩 / FLUX 换背景 / Qwen 重打光）**：见 [实验性精修链笔记](../docs/refine-pipeline.md)
