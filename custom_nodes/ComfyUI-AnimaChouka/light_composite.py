# -*- coding: utf-8 -*-
"""AnimaLightComposite: 物理级打光分离与光影融合合成节点。

解决「二次元角色 × 写实场景」的 5 大贴纸瑕疵（纯数学线性光合成，人物五官 0 畸变）：
1. 腐蚀核心验证 + 纯加色发光层分离（Emissive / Additive Pass）：
   - 腐蚀掉所有 2~4px 细椅背/窗框反光边，只保留真正高热发光核心（手部魔法星光/火球）；
   - 提取超过局部基底表面的纯光增量，以加色方式叠回**完整连续织物化**的写实椅子上，
     射线缝隙里 100% 透出真实绒布肌理，不再锁死平涂色块！
2. 发光溢色投射（Emissive Bounce Spill）：将纯发光层大范围模糊后乘算到周围实拍绒布反照率上。
3. 深度门控接触阴影（Depth-Gated Contact AO）：仅在紧贴角色且深度相近的椅子/地面补柔和阴影，绝不染黑远景天空窗户。
4. 角色暗部黑位与环境色温对齐（Shadow Floor Match）：仅在阴影权重 (1 - lum)^1.8 内轻微对齐黑位/冷暖，保护肤色/眼睛/白衣纯净度。
5. ViTMatte 发丝边缘去色污染（Decontamination）+ 光学包边溢光（Light Wrap）：消除旧平涂底色光晕，让真实背景光柔和包裹发丝边缘。
"""
import cv2
import numpy as np
import torch


def _smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / max(float(edge1 - edge0), 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _gauss_blur_np(arr, sigma):
    if sigma < 0.3:
        return arr
    k = int(np.ceil(sigma * 3.0)) * 2 + 1
    k = max(3, min(k, 255))
    return cv2.GaussianBlur(arr, (k, k), sigmaX=sigma, sigmaY=sigma, borderType=cv2.BORDER_REFLECT_101)


class AnimaLightComposite:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "real_background": ("IMAGE",),
                "orig_anime": ("IMAGE",),
                "alpha_mask": ("MASK",),
                "emissive_strength": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 2.0, "step": 0.05}),
                "emissive_radius": ("INT", {"default": 240, "min": 0, "max": 600, "step": 10}),
                "emissive_spill": ("FLOAT", {"default": 0.45, "min": 0.0, "max": 1.5, "step": 0.05}),
                "light_wrap_strength": ("FLOAT", {"default": 0.28, "min": 0.0, "max": 1.0, "step": 0.02}),
                "light_wrap_radius": ("INT", {"default": 16, "min": 2, "max": 64, "step": 2}),
                "contact_ao_strength": ("FLOAT", {"default": 0.32, "min": 0.0, "max": 1.0, "step": 0.02}),
                "contact_ao_radius": ("INT", {"default": 32, "min": 4, "max": 120, "step": 4}),
                "shadow_match_strength": ("FLOAT", {"default": 0.38, "min": 0.0, "max": 1.0, "step": 0.02}),
                "decontaminate_edge": ("FLOAT", {"default": 0.75, "min": 0.0, "max": 1.0, "step": 0.05}),
            },
            "optional": {
                "depth_map": ("IMAGE",),
            },
        }

    RETURN_TYPES = ("IMAGE", "IMAGE", "IMAGE")
    RETURN_NAMES = ("image", "emissive_pass", "light_debug")
    FUNCTION = "composite"
    CATEGORY = "anima"

    def composite(
        self,
        real_background,
        orig_anime,
        alpha_mask,
        emissive_strength=1.0,
        emissive_radius=240,
        emissive_spill=0.45,
        light_wrap_strength=0.28,
        light_wrap_radius=16,
        contact_ao_strength=0.32,
        contact_ao_radius=32,
        shadow_match_strength=0.38,
        decontaminate_edge=0.75,
        depth_map=None,
    ):
        b, h, w, _ = real_background.shape
        scale = max(h, w) / 2048.0

        out_comp = []
        out_emissive = []
        out_debug = []

        for i in range(b):
            bg_srgb = np.clip(real_background[i].detach().cpu().numpy().astype(np.float32), 0.0, 1.0)
            orig_srgb = np.clip(
                orig_anime[min(i, orig_anime.shape[0] - 1)].detach().cpu().numpy().astype(np.float32),
                0.0,
                1.0,
            )
            if orig_srgb.shape[:2] != (h, w):
                orig_srgb = cv2.resize(orig_srgb, (w, h), interpolation=cv2.INTER_LANCZOS4)
                orig_srgb = np.clip(orig_srgb, 0.0, 1.0)

            a_raw = alpha_mask[min(i, alpha_mask.shape[0] - 1)].detach().cpu().numpy().astype(np.float32)
            if a_raw.shape != (h, w):
                a_raw = cv2.resize(a_raw, (w, h), interpolation=cv2.INTER_LINEAR)
            alpha = np.clip(a_raw, 0.0, 1.0)

            # 深度图归一化（DepthAnythingV2: 亮=近, 暗=远）
            depth_norm = None
            if depth_map is not None:
                d_raw = depth_map[min(i, depth_map.shape[0] - 1)].detach().cpu().numpy().astype(np.float32)
                if d_raw.ndim == 3 and d_raw.shape[2] >= 3:
                    d_gray = 0.299 * d_raw[:, :, 0] + 0.587 * d_raw[:, :, 1] + 0.114 * d_raw[:, :, 2]
                else:
                    d_gray = d_raw[..., 0] if d_raw.ndim == 3 else d_raw
                if d_gray.shape != (h, w):
                    d_gray = cv2.resize(d_gray, (w, h), interpolation=cv2.INTER_LINEAR)
                d_lo, d_hi = np.quantile(d_gray[::4, ::4], [0.005, 0.995])
                depth_norm = np.clip((d_gray - d_lo) / max(float(d_hi - d_lo), 1e-5), 0.0, 1.0)

            # 转线性光空间
            bg_lin = np.power(bg_srgb, 2.2)
            orig_lin = np.power(orig_srgb, 2.2)

            p_bin = (alpha > 0.35).astype(np.uint8)
            dist_from_person = cv2.distanceTransform(1 - p_bin, cv2.DIST_L2, 5)

            # ================================================================
            # 1) 腐蚀核心验证 + 纯加色发光层分离（Emissive / Additive Pass）
            # ================================================================
            emissive_lin = np.zeros((h, w, 3), dtype=np.float32)
            glow_env = np.zeros((h, w), dtype=np.float32)
            spill_vis = np.zeros((h, w), dtype=np.float32)

            if emissive_strength > 1e-4 and emissive_radius > 0:
                scaled_r = max(12.0, float(emissive_radius) * scale)
                lum_orig = 0.299 * orig_srgb[:, :, 0] + 0.587 * orig_srgb[:, :, 1] + 0.114 * orig_srgb[:, :, 2]
                max_orig = orig_srgb.max(axis=2)

                hot = (lum_orig > 0.89) & (max_orig > 0.95) & (dist_from_person <= scaled_r)
                if depth_norm is not None:
                    hot = hot & (depth_norm >= 0.15)

                # 形态学腐蚀：任何 2~4px 细椅背/窗框反光边瞬间归零，仅真正高热魔法星光/火球核心存活
                er_r = max(3, int(round(5.0 * scale)))
                k_er = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (er_r * 2 + 1, er_r * 2 + 1))
                hot_eroded = cv2.erode(hot.astype(np.uint8), k_er)

                # 仅保留紧邻人物（手部/身体 22px 内）的已验证发光核心
                touch_px = max(6, int(round(22.0 * scale)))
                k_touch = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (touch_px * 2 + 1, touch_px * 2 + 1))
                # 稍微膨胀回原核心尺度便于接触判断
                k_back = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (er_r * 2 + 5, er_r * 2 + 5))
                eroded_restored = cv2.dilate(hot_eroded, k_back)
                touch_seed = cv2.dilate(p_bin, k_touch) > 0

                num_l, labels, stats, _ = cv2.connectedComponentsWithStats(eroded_restored, connectivity=8)
                core_mask = np.zeros((h, w), dtype=np.uint8)
                min_core_area = max(12, int(round(60.0 * scale * scale)))
                min_out_px = max(60, int(round(200.0 * scale * scale)))
                touching_ids = set(np.unique(labels[touch_seed]))
                touching_ids.discard(0)
                for lid in touching_ids:
                    if int(stats[lid, cv2.CC_STAT_AREA]) >= min_core_area:
                        comp = labels == lid
                        # 核心必须真正伸出人物外侧，过滤纯白衣袖/发夹等内部高光
                        out_px = int((comp & (alpha < 0.25)).sum())
                        if out_px >= min_out_px:
                            core_mask[comp] = 1

                if core_mask.any():
                    dist_core = cv2.distanceTransform(1 - core_mask, cv2.DIST_L2, 5)
                    glow_env = np.power(np.clip(1.0 - dist_core / scaled_r, 0.0, 1.0), 1.35)
                    # 同时排除远离发光核心的边缘区域，确保不会带出远处的椅背亮边
                    if depth_norm is not None:
                        glow_env = glow_env * _smoothstep(0.12, 0.22, depth_norm)

                    # 在 1/8 分辨率估计非发光局部背景基底（宽核下分位 / 开运算近似，避免星光抬高基底）
                    sw, sh = max(16, w // 8), max(16, h // 8)
                    small_lin = cv2.resize(orig_lin, (sw, sh), interpolation=cv2.INTER_AREA)
                    k_open = max(5, int(round(65.0 * scale / 8.0)))
                    if k_open % 2 == 0:
                        k_open += 1
                    se = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_open, k_open))
                    # 开运算压平高热亮星与射线，得到干净的粉椅表面底色基线
                    base_small = np.stack(
                        [cv2.morphologyEx(small_lin[:, :, c], cv2.MORPH_OPEN, se) for c in range(3)],
                        axis=2,
                    )
                    base_small = _gauss_blur_np(base_small, max(1.2, k_open * 0.28))
                    local_base_lin = cv2.resize(base_small, (w, h), interpolation=cv2.INTER_LINEAR)

                    # 提取同时超过局部底色与真实背景亮度的纯加色光增量（亮天际线自动归零，暗椅星光全额保留）
                    ref_base_lin = np.maximum(local_base_lin + 0.035, bg_lin + 0.035)
                    l_raw = np.maximum(0.0, orig_lin - ref_base_lin)
                    l_max = l_raw.max(axis=2)
                    # 抑制微小噪点，只保留真正的发光射线与核心
                    energy_gate = _smoothstep(0.04, 0.14, l_max)
                    emissive_lin = l_raw * (glow_env * energy_gate)[:, :, None]

                    # 额外保护发光核心本体（仅叠加超出 bg_lin 的增量，防天际线反冲）
                    core_soft = _gauss_blur_np(core_mask.astype(np.float32), max(2.0, 6.0 * scale))
                    emissive_lin = np.maximum(emissive_lin, np.maximum(0.0, orig_lin - np.maximum(0.12, bg_lin)) * core_soft[:, :, None] * 0.85)

            # 2) 将纯发光层大范围模糊投射到周围真实绒布背景上（Emissive Bounce Spill）
            bg_lit = bg_lin.copy()
            if emissive_spill > 1e-4 and emissive_lin.max() > 1e-4:
                spill_sigma = max(8.0, 55.0 * scale)
                # 在 1/4 分辨率模糊极快且无比丝滑
                sw, sh = max(16, w // 4), max(16, h // 4)
                em_s = cv2.resize(emissive_lin, (sw, sh), interpolation=cv2.INTER_AREA)
                em_s_blur = _gauss_blur_np(em_s, spill_sigma / 4.0)
                l_spill = cv2.resize(em_s_blur, (w, h), interpolation=cv2.INTER_LINEAR)
                bg_only_w = (1.0 - alpha)[:, :, None]
                bg_lit = (
                    bg_lit * (1.0 + l_spill * float(emissive_spill) * 2.2 * bg_only_w)
                    + l_spill * float(emissive_spill) * 0.08 * bg_only_w
                )
                spill_vis = np.clip(l_spill.max(axis=2) * 3.0, 0.0, 1.0)

            # ================================================================
            # 3) 深度门控接触阴影（Depth-Gated Contact AO）
            # ================================================================
            ao_vis = np.zeros((h, w), dtype=np.float32)
            if contact_ao_strength > 1e-4 and contact_ao_radius > 0:
                ao_r = max(4.0, float(contact_ao_radius) * scale)
                # 轻微向下偏移（模拟自然顶部/窗户光照下的接地阴影）
                shift_y = int(round(6.0 * scale))
                alpha_shift = np.roll(alpha, shift=shift_y, axis=0)
                alpha_shift[:max(1, shift_y), :] = 0.0
                ao_raw = _gauss_blur_np(alpha_shift, ao_r * 0.55)
                exterior = np.clip(1.0 - alpha, 0.0, 1.0)
                ao_band = np.clip(ao_raw * 1.45, 0.0, 1.0) * exterior

                # 深度门控：仅在与角色边界物理距离相近的物体表面投阴影，绝不染黑远景天空/窗户
                if depth_norm is not None:
                    p_f = (alpha > 0.5).astype(np.float32)
                    d_sigma = max(6.0, ao_r * 1.1)
                    d_num = _gauss_blur_np(depth_norm * p_f, d_sigma)
                    d_den = _gauss_blur_np(p_f, d_sigma)
                    d_edge = d_num / np.maximum(d_den, 1e-4)
                    depth_gate = np.exp(-np.square((depth_norm - d_edge) / 0.13))
                    ao_band = ao_band * depth_gate

                # 发光核心正上方削弱接触阴影
                ao_band = ao_band * (1.0 - np.clip(glow_env * 1.2, 0.0, 1.0))
                bg_lit = bg_lit * (1.0 - float(contact_ao_strength) * ao_band[:, :, None])
                ao_vis = np.clip(ao_band, 0.0, 1.0)

            # ================================================================
            # 4) 角色暗部黑位与环境色温轻度对齐（不改变肤色/眼睛/高光）
            # ================================================================
            char_srgb = orig_srgb.copy()
            if shadow_match_strength > 1e-4:
                r_in = max(8.0, 16.0 * scale)
                r_out = max(28.0, 110.0 * scale)
                ring = (dist_from_person >= r_in) & (dist_from_person <= r_out) & (alpha < 0.1) & (glow_env < 0.25)
                if int(ring.sum()) > 500:
                    bg_p15 = np.quantile(bg_srgb[ring][::4], 0.15, axis=0)
                    orig_p15 = np.quantile(orig_srgb[ring][::4], 0.15, axis=0)
                    delta = np.clip(bg_p15 - orig_p15, -0.12, 0.12)
                    lum_c = (0.299 * char_srgb[:, :, 0] + 0.587 * char_srgb[:, :, 1] + 0.114 * char_srgb[:, :, 2])[:, :, None]
                    shadow_w = np.power(np.clip(1.0 - lum_c, 0.0, 1.0), 1.8) * float(shadow_match_strength)
                    char_srgb = np.clip(char_srgb + delta[None, None, :] * shadow_w, 0.0, 1.0)

            char_lin = np.power(char_srgb, 2.2)

            # ================================================================
            # 5) ViTMatte 半透明发丝边缘去色污染（消除旧平涂底色光晕）
            # ================================================================
            edge_vis = np.clip((alpha > 0.02).astype(np.float32) * (alpha < 0.92).astype(np.float32) * 2.0 * np.minimum(alpha, 1.0 - alpha), 0.0, 1.0)
            if decontaminate_edge > 1e-4:
                opaque_w = _smoothstep(0.82, 0.97, alpha)
                dc_sigma = max(2.0, 6.0 * scale)
                c_num = _gauss_blur_np(char_lin * opaque_w[:, :, None], dc_sigma)
                c_den = _gauss_blur_np(opaque_w, dc_sigma)[:, :, None]
                inner_color = c_num / np.maximum(c_den, 1e-4)
                semi_w = _smoothstep(0.02, 0.25, alpha) * (1.0 - _smoothstep(0.75, 0.95, alpha))
                decont_mix = (semi_w * float(decontaminate_edge))[:, :, None]
                # 只在邻近存在可靠内部像素时替换
                has_inner = (c_den > 0.08).astype(np.float32)
                char_lin = char_lin * (1.0 - decont_mix * has_inner) + inner_color * (decont_mix * has_inner)

            # 线性光空间 Alpha Over 合成
            a3 = alpha[:, :, None]
            comp_lin = bg_lit * (1.0 - a3) + char_lin * a3

            # ================================================================
            # 6) 叠加纯加色发光层（仅叠在背景与半透明边缘，绝不重复冲雾人物本体/白衣/相机！）
            # ================================================================
            if emissive_strength > 1e-4 and emissive_lin.max() > 1e-4:
                shoulder = 1.0 - 0.30 * np.clip(comp_lin, 0.0, 1.0)
                ext_w = (1.0 - alpha * 0.92)[:, :, None]
                comp_lin = comp_lin + emissive_lin * float(emissive_strength) * shoulder * ext_w

            # ================================================================
            # 7) 光学包边溢光（Light Wrap：真实背景光从发丝/轮廓边缘柔和溢入）
            # ================================================================
            lw_vis = np.zeros((h, w), dtype=np.float32)
            if light_wrap_strength > 1e-4 and light_wrap_radius > 0:
                lw_sigma = max(2.0, float(light_wrap_radius) * scale * 0.55)
                bg_bright = np.maximum(0.0, bg_lit - 0.14) * (1.0 - a3)
                bg_wrap = _gauss_blur_np(bg_bright, lw_sigma)
                inner_a = _gauss_blur_np(alpha, max(2.0, float(light_wrap_radius) * scale * 0.70))
                rim_mask = np.clip(alpha * (1.0 - inner_a) * 2.2, 0.0, 1.0)
                wrap_add = bg_wrap * rim_mask[:, :, None] * float(light_wrap_strength)
                # Screen 式柔和叠加，不炸高光
                comp_lin = comp_lin + wrap_add * (1.0 - np.clip(comp_lin, 0.0, 1.0) * 0.65)
                lw_vis = np.clip(bg_wrap.max(axis=2) * rim_mask * 2.5, 0.0, 1.0)

            comp_srgb = np.power(np.clip(comp_lin, 0.0, 1.0), 1.0 / 2.2)
            em_srgb = np.power(np.clip(emissive_lin, 0.0, 1.0), 1.0 / 2.2)

            # 调试图：R=发光与溢色染色, G=LightWrap与ViTMatte半透明发丝边缘, B=接触阴影
            dbg = np.zeros((h, w, 3), dtype=np.float32)
            dbg[:, :, 0] = np.clip(em_srgb.max(axis=2) + spill_vis * 0.65, 0.0, 1.0)
            dbg[:, :, 1] = np.clip(edge_vis * 0.8 + lw_vis * 0.9, 0.0, 1.0)
            dbg[:, :, 2] = np.clip(ao_vis * 1.3, 0.0, 1.0)
            dbg = np.clip(dbg + bg_srgb * 0.12, 0.0, 1.0)

            out_comp.append(torch.from_numpy(comp_srgb))
            out_emissive.append(torch.from_numpy(em_srgb))
            out_debug.append(torch.from_numpy(dbg))

        return (
            torch.stack(out_comp, dim=0),
            torch.stack(out_emissive, dim=0),
            torch.stack(out_debug, dim=0),
        )
