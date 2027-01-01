# ComfyUI-AnimaChouka

`AnimaChouka`（节点显示名：**Anima 抽卡（角色固定）**，分类 `anima`）是专为「可替换角色 LoRA + 固定角色外貌 + 自定义服装 + 结构化 Danbooru 随机抽卡」打造的 ComfyUI 自定义节点。

它将原本需要 **33 个节点** 的字符串拼接、tag 白名单过滤、昼夜色调互补、画幅切换与调试输出，压缩为 **1 个节点**（16 个参数 / 5 个输出端口），使抽卡工作流缩减至 10–15 个节点。

---

## 安装方式

### 方式一：复制到 ComfyUI 的 `custom_nodes` 目录

将本目录 `ComfyUI-AnimaChouka` 复制到：

```text
<ComfyUI>/custom_nodes/ComfyUI-AnimaChouka/
├── __init__.py          # AnimaChouka 16 参数抽卡引擎（14 类干净白名单 + 0% 冲突）
├── clean_plate.py       # AnimaCleanPlatePrep（6 层 Pull-Push 防渗底板 + 手持物保护）
├── light_composite.py   # AnimaLightComposite（物理打光分离 / 接触 AO / 发丝去污）
├── optical_lens.py      # AnimaOpticalLens V2（3D 连续焦平面景深）与 AnimaSmartSubjectMask
├── requirements.txt     # Python 依赖声明
└── web/
    └── anima_chouka_seed.js
```

> [!TIP]
> 如需使用 `v3` 实验版工作流中的新增节点（`clean_plate.py`、`light_composite.py`、`optical_lens.py`），请在你的 ComfyUI Python 环境中安装依赖：
> ```bash
> pip install -r requirements.txt
> ```

### 导出的 5 个节点

| 节点类名 | 显示名 | 用途 |
|---|---|---|
| `AnimaChouka` | Anima 抽卡（角色固定） | 16 参数结构化随机抽卡引擎（14 类干净白名单、冲突过滤、动态画幅） |
| `AnimaCleanPlatePrep` | Anima 防渗色干净底板与手持物保护 | 6 层 Pull-Push 调和金字塔补底 + 闭合/半突出手持道具自动救回 |
| `AnimaLightComposite` | Anima 物理打光分离融合 | 自发光分离、环境漫反射溢出、接触 AO、阴影对齐、发丝去污与 Light Wrap |
| `AnimaOpticalLens` | Anima 电影光学镜头（V2 连续焦平面） | Guided Filter + 3D 透视平面拟合、连续散景、Halation、色散与胶片颗粒 |
| `AnimaSmartSubjectMask` | Anima 智能主体遮罩 | 结合主体/深度信息辅助生成更平滑的焦平面参考遮罩 |

### 方式二：安装前置词库依赖

`AnimaChouka` 依赖 Danbooru 词库文件 `taglists-general.txt` 与 `categorized_tags.txt`（默认复用 `ComfyUI-Raffle` 的词库）。

节点会按以下顺序自动查找词库目录：

1. **环境变量 `ANIMA_CHOUKA_LISTS_DIR`**（推荐，可指向任意磁盘的 `lists` 目录）
2. **同级插件目录**：`<ComfyUI>/custom_nodes/ComfyUI-Raffle/lists/`
3. **本节点本地目录**：`<ComfyUI>/custom_nodes/ComfyUI-AnimaChouka/lists/`

> [!NOTE]
> 如果上述路径都未找到 `taglists-general.txt` 或 `categorized_tags.txt`，节点在运行时会直接抛出清晰的中文 `FileNotFoundError` 提示所需路径。

---

## 前端扩展：`web/anima_chouka_seed.js`

重启 ComfyUI 并刷新浏览器后，节点面板底部会自动增加一个 **「🎲 刷新随机种子」** 按钮：

- 点击即可为 `seed` 生成新的 31-bit 随机整数并刷新画布；
- `AnimaChouka` 的 `seed` 控制随机抽卡组合（tag、场景、构图、画幅、昼夜、天气、物品等），与 `KSampler` 的潜空间采样种子相互独立——抽到喜欢的词条组合后，可以固定 `AnimaChouka.seed` 只微调 `KSampler.seed`。

---

## 完整参数与内部机制

关于 `AnimaChouka` 的全部 **16 个参数（11 必填 + 5 选填）**、**5 个输出端口**与昼夜/建筑自动触发规则，请阅读：

👉 [AnimaChouka 节点完整手册](../../docs/anima-node.md)

> [!NOTE]
> 本目录发布版 `__init__.py` 已脱敏：`DEFAULT_IDENTITY` 已改为通用占位 `"your_trigger_word, 1girl, solo, long silver hair, blue eyes, hair ribbon"`，`DEFAULT_ARTISTS` 留空，请按个人需求填入你的角色触发词与画师 tag。
