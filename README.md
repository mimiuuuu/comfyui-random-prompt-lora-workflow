<div align="center">

# ComfyUI · Anima 角色固定抽卡工作流

**基于 Anima 底模的「可替换角色 LoRA + 自定义服装 + 结构化随机抽卡」极简稳定工作流与自建节点**

<p align="center">
  <img src="https://img.shields.io/badge/ComfyUI-Workflow_%26_Custom_Node-blue?style=flat-square" alt="ComfyUI" height="22" />
  <img src="https://img.shields.io/badge/Base_Model-Anima_v1.0-purple?style=flat-square" alt="Base Model Anima v1.0" height="22" />
  <a href="custom_nodes/ComfyUI-AnimaChouka/README.md"><img src="https://img.shields.io/badge/Custom_Node-AnimaChouka-orange?style=flat-square" alt="Custom Node AnimaChouka" height="22" /></a>
  <img src="https://img.shields.io/badge/VRAM-8GB_Friendly-brightgreen?style=flat-square" alt="VRAM 8GB Friendly" height="22" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow?style=flat-square" alt="License MIT" height="22" /></a>
</p>

[快速开始](#-快速开始) · [定制角色与服装](#-三步定制你的角色与服装) · [工作流发布说明](#-工作流一览) · [开发历程](docs/dev-journey.md) · [节点手册](docs/anima-node.md) · [未来计划](#-未来计划roadmap)

</div>

---

## ✨ 项目亮点

最初为了给自创的 **Gemini 猫娘（`gemini_cat`）** 角色 LoRA 搭建一套稳定好用的抽卡流，整套工程经历了从 **33 节点手写字符串拼接 → 13 节点极简退路 → 15 节点稳定主力封装** 的完整演进：

- 🎭 **可替换角色 LoRA + 自定义换装**：利用角色 LoRA 与 `identity` 外貌锚点双保险锁定长相；自动过滤随机词库中的发色/瞳色/肤色冲突词，轻松实现**换角色、指定服装、或全随机盲盒换装**。
- 🧩 **逻辑下沉、极简画布**：将原本繁琐的字符串拼接、Danbooru 分类筛选、画幅分流与调试信息全部封装进自建节点 `ComfyUI-AnimaChouka`；现已升级为 **5 节点套件**（新增 `AnimaCleanPlatePrep` 防渗底板、`AnimaLightComposite` 物理打光融合、`AnimaOpticalLens` V2 连续焦平面景深与 `AnimaSmartSubjectMask`）。
- 🎨 **16 参数结构化抽卡引擎**：解耦画师加权池（`|` 分隔）、23 类安全白名单、5 大主题场景、构图画幅联动、姿势兜底、13 种画风模板、昼夜光影互补与条件式建筑增强。
- 💾 **8 GB 显存友好实战调优**：基于 RTX 2070 SUPER（8 GB VRAM）全程实测验证，超分前自动触发 `VRAM_Debug` 卸显存防爆，支持稳定 1K/2K 出图。

---

## 🖼️ 效果展示与画布预览

### 出图样张与背景精修探索（同一角色 LoRA · 不同服装 / 构图 / 画幅）

<table>
  <tr>
    <td align="center" width="40%">
      <img src="assets/sample-sunset-camera.jpg" alt="背景手动精修预览（开发中方向）：夕阳观景台 · 制服相机" height="280" /><br/>
      <sub><b>背景手动精修预览（开发中）</b> · 夕阳观景台（对应 Roadmap 背景自动精修方向）</sub>
    </td>
    <td align="center" width="26%">
      <img src="assets/sample-city-swing.jpg" alt="竖版都市秋千 · 红贝雷帽星空裙" height="280" /><br/>
      <sub><b>竖版抽卡样张</b> · 都市秋千（红贝雷帽 + 星空裙）</sub>
    </td>
    <td align="center" width="34%">
      <img src="assets/sample-closeup-casual.jpg" alt="俯拍近景特写 · 居家穿搭" height="280" /><br/>
      <sub><b>俯拍抽卡样张</b> · 居家白吊带（长发与异色瞳稳定锁定）</sub>
    </td>
  </tr>
</table>

### 15 节点稳定主力工作流画布

<table>
  <tr>
    <td align="center" width="56%">
      <img src="assets/workflow-part1-prompt.png" alt="主力工作流左侧：底模、角色 LoRA 与 AnimaChouka 16 参数引擎" width="460" /><br/>
      <sub><b>左半区</b>：底模 + 可替换角色 LoRA + <code>AnimaChouka</code> 抽卡核心 &amp; 刷新按钮</sub>
    </td>
    <td align="center" width="44%">
      <img src="assets/workflow-part2-sampler.png" alt="主力工作流右侧：KSampler、VRAM_Debug 卸显存与 RealESRGAN 超分保存" width="360" /><br/>
      <sub><b>右半区</b>：<code>KSampler</code> + <code>VRAM_Debug</code> 卸显存 + RealESRGAN 4x→2x 保存</sub>
    </td>
  </tr>
</table>

---

## 🏗️ 整体架构

```mermaid
flowchart LR
    subgraph Input["1. 角色与模型输入"]
        Base["Anima 底模<br/>(anima-base-v1.0)"]
        LoRA["可替换角色 LoRA<br/>(权重 0.65)"]
        Node["AnimaChouka 节点<br/>(16 参数抽卡引擎)"]
    end

    subgraph Draw["2. 15 节点稳定主力工作流"]
        KS["KSampler<br/>(主力 30 步 / CFG 5.0 / er_sde / beta<br/>优化版 21 步 / CFG 4.4 / euler / simple)"]
        VRAM["VRAM_Debug 卸模型<br/>(8G 显存超分保护)"]
        UP["RealESRGAN 4x<br/>→ 缩回 2x 输出"]
    end

    subgraph Refine["3. 实验中的后期精修思路（文档记录，暂未释出 JSON）"]
        R1["SAM3 自动遮罩"]
        R2["FLUX 换背景 + 色彩驯化"]
        R3["Qwen 重打光"]
    end

    Base --> KS
    LoRA --> KS
    Node -->|"positive / negative / width / height"| KS
    KS --> VRAM --> UP
    UP -.->|"实验性精修链（见 docs/refine-pipeline.md）"| R1 -.-> R2 -.-> R3
```

---

## 🚀 快速开始

### 1. 安装自定义节点 `ComfyUI-AnimaChouka`

将本仓库中的 [`custom_nodes/ComfyUI-AnimaChouka`](custom_nodes/ComfyUI-AnimaChouka/README.md) 整个文件夹复制到你的 ComfyUI 插件目录：

```text
<ComfyUI>/custom_nodes/ComfyUI-AnimaChouka/
```

同时确保已安装提供 `VRAM_Debug` 节点的 [`ComfyUI-KJNodes`](https://github.com/kijai/ComfyUI-KJNodes)（用于超分前自动卸载显存）。

> [!NOTE]
> **优化版工作流**额外用到 `ShowText|pysssss` 与 `SaveText|pysssss`（显示本次抽到的 tag，并追加写入 `output/anima_chouka_tags.txt`），需要安装 [`ComfyUI-Custom-Scripts`](https://github.com/pythongosssss/ComfyUI-Custom-Scripts)；只跑 15 节点主力版则不需要。

### 2. 准备 Danbooru 词库

`AnimaChouka` 节点需要读取 `taglists-general.txt` 与 `categorized_tags.txt`（默认复用社区插件 `ComfyUI-Raffle` 的 `lists/` 目录）。按以下任意一种方式配置即可：

1. 安装 `ComfyUI-Raffle`（节点会自动探测同级 `<ComfyUI>/custom_nodes/ComfyUI-Raffle/lists/`）；
2. 或设置环境变量 `ANIMA_CHOUKA_LISTS_DIR` 指向包含上述两个 `.txt` 的目录；
3. 或将两个词库文件直接放进 `ComfyUI-AnimaChouka/lists/`（已被 `.gitignore` 忽略，不用担心误传大文件）。

### 3. 准备模型文件

仓库不包含模型权重，请自行将模型放入 ComfyUI 对应目录（8 GB 显存亲测流畅）：

| 类型 | 推荐文件 | 关键配置提示 |
|---|---|---|
| **UNET 底模** | `anima-base-v1.0.safetensors` | 放置于 `models/diffusion_models/` 或 `models/unet/` |
| **CLIP 编码器** | `qwen_3_06b_base.safetensors` | ⚠️ `CLIPLoader` 的 `type` **必须设为 `stable_diffusion`** |
| **VAE** | `qwen_image_vae.safetensors` | — |
| **角色 LoRA** | 任意 Anima 角色 LoRA（可替换） | 工作流内预设占位为 `anima_gemini_neko_v1.safetensors`，默认权重 `0.65` |
| **超分模型** | `RealESRGAN_x4plus_anime_6B.pth` | 搭配 `VRAM_Debug` 节点先卸显存再放大 4x 并缩回 2x |

### 4. 导入稳定工作流开抽

将 [`workflows/draw/anima_抽卡_角色固定_超分版.json`](workflows/draw/anima_抽卡_角色固定_超分版.json)（15 节点主力版）或 [`workflows/draw/anima_抽卡_角色固定_超分版_优化.json`](workflows/draw/anima_抽卡_角色固定_超分版_优化.json)（18 节点优化版）直接拖入 ComfyUI 画布即可运行；点击节点底部的 **「🎲 刷新随机种子」** 按钮即可一键换词重抽。

---

## 🎭 三步定制你的角色与服装

整套工作流天生支持**换角色、换风格、自定义服装**，只需修改 2 个位置：

1. **替换角色 LoRA**：在 `LoraLoaderModelOnly` 节点切换你的角色 `.safetensors`，按需微调权重（通常 `0.6–0.75`）。
2. **修改外貌锚点（`identity`）**：在 `AnimaChouka` 的 `identity` 文本框填入新角色的触发词与固定体貌特征，例如：
   ```text
   your_trigger_word, 1girl, solo, silver hair, red eyes, hair ribbon
   ```
   节点内置的 `_conflict()` 过滤器会自动拦截随机词库里的 `*_hair`、`*_eyes`、肤色与其它角色名，**只随机补充动作、场景、道具和光影，不污染你设定的角色外观**。
3. **自由控制服装**：
   - **开盲盒随机穿搭**：保持默认即可，节点会从安全分类中自动抽取服饰与配饰组合；
   - **半定制指定穿搭**：把服装描述直接追加在 `identity` 后面（如 `..., sailor uniform, pleated skirt`），并适当调低 `min_tags` / `max_tags`；
   - **完全手动精控**：直接断开 `AnimaChouka` 与 `CLIPTextEncode` 的连线，在文本框手写完整提示词即可（文档中也记录了个人测试用的纯手写分支思路）。

---

## 📦 工作流一览

仓库现按稳定度分目录发布 **3 个稳定版本（`draw/`）+ 1 个实验版本（`experimental/`）**：

| 状态 | 工作流文件 | 节点数 | 定位与说明 |
|---|---|---|---|
| **✅ 稳定发布** | [`workflows/draw/anima_抽卡_角色固定_超分版.json`](workflows/draw/anima_抽卡_角色固定_超分版.json) | **15** | **基础主力版 (v1)**：角色 LoRA 锁定 + `AnimaChouka` 随机抽卡 + `VRAM_Debug` 显存卸载 + RealESRGAN 2x 超分（30 步 / CFG 5.0 / `er_sde` / `beta`） |
| **✅ 稳定发布** | [`workflows/draw/anima_抽卡_角色固定_超分版_优化.json`](workflows/draw/anima_抽卡_角色固定_超分版_优化.json) | **18** | **优化版 (v1-opt)**：采样改为 21 步 / CFG 4.4 / `euler` / `simple`，新增 1024 原图另存、`ShowText` / `SaveText` tag 落盘 |
| **✅ 稳定推荐** | [`workflows/draw/anima_抽卡_角色固定_原图几何_人物精修版_v2.json`](workflows/draw/anima_抽卡_角色固定_原图几何_人物精修版_v2.json) | **43** | **纯二次元推荐版 (v2，已脱敏)**：A 轨原版一采 + 单遍 RealESRGAN 锁定规整几何，SAM3 人物遮罩 + B 轨自适应柔美精修（大特写自动跳过）无损贴回 |
| **🧪 实验版本** | [`workflows/experimental/anima_抽卡_角色固定_写实场景_电影镜头版_v3.json`](workflows/experimental/anima_抽卡_角色固定_写实场景_电影镜头版_v3.json) | **61** | **二次元 × 写实场景电影镜头版 (v3，已脱敏)**：Clean Plate 防渗底板 + 手持物救回 + 单次 ViTMatte + 全局 Z-Image-Turbo 材质化 + 物理打光融合 + `AnimaOpticalLens V2` 连续景深（详见 [`workflows/README.md`](workflows/README.md) 中的依赖与已知局限） |

> [!TIP]
> 新上传的 **v2 稳定版**、**v3 实验版** 与升级版 **`ComfyUI-AnimaChouka/__init__.py`** 均已完成脱敏：默认角色 LoRA 已改为 `your_character_lora.safetensors`，`identity` 已改为 `"your_trigger_word, 1girl, solo, long silver hair, blue eyes, hair ribbon"`，`artists` 已留空，请导入后按需替换。

> [!NOTE]
> **关于其他早期测试分支**：无超分快速直出、自由填词、纯画风批测、`MiaoMiao` 换底模对比以及早期四步精修链笔记仅在 [`docs/`](docs/dev-journey.md) 中保留思路与参数记录。

---

## 📜 开发历程速览

节点数演进：**`31 → 33（手写拼接见顶）→ 13（砍掉重来）→ 15（自建节点 + 8G 超分定型）`**

| 阶段 | 时间 | 核心变化 |
|---|---|---|
| **① 手写拼接期** | 10-28 ~ 11-04 | 31 → 33 节点，`Raffle` + 多段 `StringConcatenate` + 双画幅切换；改一次提示词要动 4–5 个节点 |
| **② 极简退路 & 破局** | 11-06 ~ 11-08 | 动手写下 `ComfyUI-AnimaChouka` 初版与随机按钮；确立 `①–⑩` 中文编号规范并尝试纯手写对照版 |
| **③ 核心引擎进化** | 11-08 ~ 11-10 | 迭代至 42 KB：23 类白名单、角色冲突过滤、城市建筑触发增强、夜间负向排亮、2K 长边 2048 封顶 |
| **④ 抽精分离探索** | 11-11 | 尝试将 SAM3 遮罩、FLUX 背景与 Qwen 重打光拆分测试（作为实验经验记录在文档中） |
| **⑤ 主力版本定型** | 11-13 ~ 11-14 | 加入 `VRAM_Debug` 攻克 8G 显存超分痛点，15 节点主力工作流正式稳定服役 |

👉 阅读完整踩坑与演进细节：[开发历程与设计演进全文](docs/dev-journey.md)

---

## 🗺️ 未来计划（Roadmap）

这套工作流仍在持续迭代，接下来重点推进三个方向的升级：

- [ ] **背景自动采样精修与物理结构校准**：优化自动采样精修链路，重点解决背景建筑物线条易歪斜的问题——将建筑轮廓拉直、对齐真实物理透视结构，同时完整保留原有的动漫手绘画风与色调质感。
- [ ] **「一采 + 二采（Two-Pass）」工作流架构升级**：打破当前「1K 原生一次采样 + 像素级超分」的局限，演进为一采定构图、二采潜空间细化（Latent Hires）的双阶段工作流，进一步拔高画面精度与发丝/服饰纹理细节。
- [ ] **60 秒以内极速出图平衡**：在 8 GB 显存硬件条件下系统性调优采样器选择、步数分配与显存卸载策略，在保证出图质量的前提下将单张完整生成耗时稳定压缩至 **60s 以内**。

---

## 📚 详细文档导航

| 文档 | 内容说明 |
|---|---|
| [docs/dev-journey.md](docs/dev-journey.md) | **开发历程**：设计初衷、五阶段演进细节、8 GB 显存妥协与未来演进拆解 |
| [docs/anima-node.md](docs/anima-node.md) | **AnimaChouka 节点手册**：16 参数全表、5 个输出、23 类白名单与全部内部规则 |
| [docs/refine-pipeline.md](docs/refine-pipeline.md) | **实验性精修链笔记**：SAM3 遮罩、FLUX 换背景色彩驯化、Qwen 重打光思路留档（无 JSON） |
| [workflows/README.md](workflows/README.md) | **工作流与依赖清单**：两个已发布工作流的插件/模型依赖，及未上传实验分支说明 |

---

## 💡 三个使用小贴士

1. **画师池支持重复加权**：用 `|` 分隔画师名，写两遍即概率翻倍（例如 `A|A|A|B` 表示 A 占 75% 权重）。
2. **画幅由 `composition_mode` 自动决定**：`AnimaChouka` 的 `width` / `height` 端口会根据 `scenery`（偏横屏）/ `poster`（偏竖屏）动态选尺寸，连上后画布里的 `1024×1024` 只是兜底。
3. **只想快速看 1K 构图不跑超分**：不用找别的文件，直接在主力工作流里选中超分相关节点按 `Ctrl+B` 跳过（Bypass），把 `VAEDecode` 直连 `SaveImage` 即可。
4. **色调只认 `tone_mode`**：节点会拦截所有 `*_theme` 主题色 tag，色调池也只描述调色板、不含光照/时间词，所以切换 `tone_mode`（`muted` / `warm` / `cool` / `natural`）就是唯一改变整体配色的开关，不会再出现「正午 + 冷月光」这类自相矛盾。

---

## 📄 License

本项目基于 [MIT License](LICENSE) 开源。工作流与节点代码可自由使用与二次修改；**模型权重与第三方角色 LoRA 请遵循其各自原作者的开源协议与使用规范**。
