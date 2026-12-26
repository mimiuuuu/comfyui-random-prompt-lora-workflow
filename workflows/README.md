# 工作流发布与依赖清单

为确保仓库里提供的每一份工作流都能开箱即用、稳定复现，**本目录只上传经过完整实测的 2 个版本**（15 节点主力版 + 18 节点优化版）。

---

## 一、已发布的稳定工作流

| 工作流 | 节点数 | 定位与特点 | 采样参数 |
|---|---|---|---|
| [draw/anima_抽卡_角色固定_超分版.json](draw/anima_抽卡_角色固定_超分版.json) | **15** | **稳定主力版**：可替换角色 LoRA 锁定外貌 + `AnimaChouka` 结构化 Danbooru 随机抽卡 + `VRAM_Debug` 超分前卸显存 + RealESRGAN 4x 放大缩回 2x | 30 步 / CFG 5.0 / `er_sde` / `beta` |
| [draw/anima_抽卡_角色固定_超分版_优化.json](draw/anima_抽卡_角色固定_超分版_优化.json) | **18** | **优化版**：在主力版基础上更换采样器，并补齐 1024 原图另存与本次 tag 的显示/落盘；角色 LoRA、抽卡引擎与超分链路和主力版完全一致 | 21 步 / CFG 4.4 / `euler` / `simple` |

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
- `loras/`：任意 Anima 角色 LoRA（工作流内预设占位为 `anima_gemini_neko_v1.safetensors`，默认权重 `0.65`，可替换为你的角色 LoRA）
- `upscale_models/`：`RealESRGAN_x4plus_anime_6B.pth`

---

## 四、未上传的实验性分支说明（仅在文档提及）

开发过程中曾尝试过多个衍生/测试分支，目前均属于**个人调整中的实验版本**，稳定性尚未达到公开发布标准，因此本仓库**未收录它们的 JSON 文件**，仅在对应文档中记录设计思路与参数供查阅：

- **无超分直出 / 纯手写 / 画风批量 / MiaoMiao 底模分支**：见 [开发历程与演进记录](../docs/dev-journey.md)
- **四步精修链思路（手涂快修 / SAM3 自动遮罩 / FLUX 换背景 / Qwen 重打光）**：见 [实验性精修链笔记](../docs/refine-pipeline.md)
