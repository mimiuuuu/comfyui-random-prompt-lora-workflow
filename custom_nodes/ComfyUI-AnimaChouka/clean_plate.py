# -*- coding: utf-8 -*-
"""clean_plate.py: 防渗色干净底板（Clean Plate）与深度连通域手持物自动保护节点。

解决「一体出图 + 扣人物补细节」路线中的两大顽疾：
1. 背景重绘边界渗色与幽灵毛边：
   在送入 Z-Image-Turbo 材质化之前，将角色轮廓外扩 outer_bleed_px 像素并平滑填抹为背景过渡色，
   让扩散模型完全看不到发丝、猫耳与棕色线稿，彻底根除头顶白雾重影与发色渗边。
2. SAM3("person") 漏抠手持道具（如黑色相机/书本/杯子）：
   基于 DepthAnythingV2 深度图在人物凹包口袋内检索与双手深度齐平/靠前、
   且相对外侧背景存在明显深度断崖的非贴边连通块，自动并入主体遮罩并在接缝处闭运算缝合。
"""
import cv2
import numpy as np
import torch


def _gauss_blur_np(arr, sigma):
    if sigma < 0.3:
        return arr
    k = int(np.ceil(sigma * 3.0)) * 2 + 1
    k = max(3, min(k, 255))
    return cv2.GaussianBlur(arr, (k, k), sigmaX=sigma, sigmaY=sigma, borderType=cv2.BORDER_REFLECT_101)


def _harmonic_pull_push_fill(img, hole_mask):
    """6 层 Pull-Push 金字塔 + 最粗层调和高斯扩散，彻底消除 Telea 的 Voronoi 中轴折痕。"""
    h, w, _ = img.shape
    valid0 = (hole_mask == 0).astype(np.float32)
    pyr = [(img * valid0[:, :, None], valid0)]

    # Pull：向下 1/2 降采样至最短边约 24~32px（最多 6 层）
    for _ in range(6):
        cur_p, cur_w = pyr[-1]
        ch, cw = cur_w.shape
        if min(ch, cw) <= 32:
            break
        nh, nw = max(8, ch // 2), max(8, cw // 2)
        next_p = cv2.resize(cur_p, (nw, nh), interpolation=cv2.INTER_AREA)
        next_w = cv2.resize(cur_w, (nw, nh), interpolation=cv2.INTER_AREA)
        pyr.append((next_p, next_w))

    # 最粗层归一化高斯扩散 8 轮，确保任意巨大人物空洞都平滑充满
    cp, cw_map = pyr[-1]
    c_img = cp / np.maximum(cw_map[:, :, None], 1e-4)
    c_w = cw_map.copy()
    for _ in range(8):
        num = _gauss_blur_np(c_img * c_w[:, :, None], 2.0)
        den = _gauss_blur_np(c_w, 2.0)
        upd = num / np.maximum(den[:, :, None], 1e-4)
        c_img = np.where((c_w > 0.5)[:, :, None], c_img, upd)
        c_w = np.maximum(c_w, np.clip(den * 1.25, 0.0, 1.0))

    # 若仍有个别极弱权重角落，用有效像素均值兜底
    if (c_w < 1e-3).any():
        fb = c_img[c_w >= 1e-3].mean(axis=0) if (c_w >= 1e-3).any() else np.array([0.5, 0.5, 0.5], dtype=np.float32)
        c_img = np.where((c_w < 1e-3)[:, :, None], fb[None, None, :], c_img)

    # Push：逐层双线性上采样，恢复原有效背景像素并在洞内做 2 轮温和调和平滑
    for lvl in range(len(pyr) - 2, -1, -1):
        lp, lw = pyr[lvl]
        lh, lw_sz = lw.shape
        up = cv2.resize(c_img, (lw_sz, lh), interpolation=cv2.INTER_LINEAR)
        valid_mask = lw > 0.02
        orig_lvl = np.where(valid_mask[:, :, None], lp / np.maximum(lw[:, :, None], 1e-4), up)
        c_img = orig_lvl
        hole_lvl = (~valid_mask)[:, :, None]
        for _ in range(2):
            sm = _gauss_blur_np(c_img, 1.8)
            c_img = np.where(hole_lvl, sm, orig_lvl)

    return np.clip(c_img.astype(np.float32), 0.0, 1.0)


class AnimaCleanPlatePrep:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": ("IMAGE",),
                "person_mask": ("MASK",),
                "outer_bleed_px": ("INT", {"default": 10, "min": 2, "max": 32, "step": 1}),
                "rescue_held_props": ("BOOLEAN", {"default": True}),
                "prop_min_area": ("INT", {"default": 4000, "min": 500, "max": 40000, "step": 500}),
                "prop_min_contact": ("FLOAT", {"default": 0.40, "min": 0.15, "max": 0.85, "step": 0.05}),
            },
            "optional": {
                "depth_map": ("IMAGE",),
                "extra_mask": ("MASK",),
            },
        }

    RETURN_TYPES = ("IMAGE", "MASK", "MASK", "IMAGE")
    RETURN_NAMES = ("clean_plate", "subject_mask", "rescued_prop_mask", "prep_debug")
    FUNCTION = "prepare"
    CATEGORY = "anima"

    def prepare(
        self,
        image,
        person_mask,
        outer_bleed_px=10,
        rescue_held_props=True,
        prop_min_area=4000,
        prop_min_contact=0.40,
        depth_map=None,
        extra_mask=None,
    ):
        b, h, w, _ = image.shape
        scale = max(h, w) / 2048.0

        out_plates = []
        out_subjects = []
        out_props = []
        out_debugs = []

        for i in range(b):
            img = np.clip(image[i].detach().cpu().numpy().astype(np.float32), 0.0, 1.0)
            pm_raw = person_mask[min(i, person_mask.shape[0] - 1)].detach().cpu().numpy().astype(np.float32)
            if pm_raw.shape != (h, w):
                pm_raw = cv2.resize(pm_raw, (w, h), interpolation=cv2.INTER_LINEAR)
            p_bin = (pm_raw > 0.5).astype(np.uint8)

            # 1) 合并 extra_mask（若有）
            if extra_mask is not None:
                em_raw = extra_mask[min(i, extra_mask.shape[0] - 1)].detach().cpu().numpy().astype(np.float32)
                if em_raw.shape != (h, w):
                    em_raw = cv2.resize(em_raw, (w, h), interpolation=cv2.INTER_LINEAR)
                p_bin = np.maximum(p_bin, (em_raw > 0.5).astype(np.uint8))

            # 2) 深度连通域手持物自动保护
            rescued = np.zeros((h, w), dtype=np.uint8)
            if rescue_held_props and depth_map is not None and p_bin.any():
                d_raw = depth_map[min(i, depth_map.shape[0] - 1)].detach().cpu().numpy().astype(np.float32)
                if d_raw.ndim == 3 and d_raw.shape[2] >= 3:
                    d_gray = 0.299 * d_raw[:, :, 0] + 0.587 * d_raw[:, :, 1] + 0.114 * d_raw[:, :, 2]
                else:
                    d_gray = d_raw[..., 0] if d_raw.ndim == 3 else d_raw
                if d_gray.shape != (h, w):
                    d_gray = cv2.resize(d_gray, (w, h), interpolation=cv2.INTER_LINEAR)
                d_lo, d_hi = np.quantile(d_gray[::4, ::4], [0.005, 0.995])
                dn = np.clip((d_gray - d_lo) / max(float(d_hi - d_lo), 1e-5), 0.0, 1.0)

                # 分支 A：全闭合内孔手持物救回（拓扑封闭在 person_mask 内部，如怀里的相机/手机/书本/水杯）
                inv_p = (1 - p_bin).astype(np.uint8)
                n_ih, l_ih, s_ih, _ = cv2.connectedComponentsWithStats(inv_p, connectivity=4)
                min_hole_px = max(400, int(round(800.0 * scale * scale)))
                k_hole_ring = np.ones((9, 9), dtype=np.uint8)
                for lid in range(1, n_ih):
                    area = int(s_ih[lid, cv2.CC_STAT_AREA])
                    if area < min_hole_px:
                        continue
                    x0 = int(s_ih[lid, cv2.CC_STAT_LEFT])
                    y0 = int(s_ih[lid, cv2.CC_STAT_TOP])
                    cw = int(s_ih[lid, cv2.CC_STAT_WIDTH])
                    ch = int(s_ih[lid, cv2.CC_STAT_HEIGHT])
                    if x0 <= 0 or y0 <= 0 or x0 + cw >= w or y0 + ch >= h:
                        continue
                    comp = (l_ih == lid)
                    comp_u8 = comp.astype(np.uint8)
                    ring = (cv2.dilate(comp_u8, k_hole_ring) > 0) & (p_bin > 0)
                    if not ring.any():
                        continue
                    d_ring = float(np.median(dn[ring]))
                    if float(np.median(dn[comp])) >= d_ring - 0.08:
                        rescued[comp] = 1

                # 分支 B：半伸出轮廓的手持物救回（原有凹包 + 宽外环深度断崖逻辑）
                r_close = max(16, int(round(180.0 * scale)))
                k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (r_close * 2 + 1, r_close * 2 + 1))
                p_closed = cv2.morphologyEx(p_bin, cv2.MORPH_CLOSE, k_close)
                pocket = (p_closed > 0) & (p_bin == 0)

                p_f = p_bin.astype(np.float32)
                sig = max(8.0, 45.0 * scale)
                num = _gauss_blur_np(dn * p_f, sig)
                den = _gauss_blur_np(p_f, sig)
                d_near_p = num / np.maximum(den, 1e-4)

                cand = (
                    pocket
                    & (den > 0.05)
                    & (dn >= d_near_p - 0.03)
                    & (dn <= d_near_p + 0.18)
                ).astype(np.uint8)

                if cand.any():
                    min_area_px = int(round(float(prop_min_area) * scale * scale))
                    k_ring = np.ones((7, 7), dtype=np.uint8)
                    r_wide = max(12, int(round(36.0 * scale)))
                    k_wide = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (r_wide * 2 + 1, r_wide * 2 + 1))
                    n_l, labels, stats, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
                    for lid in range(1, n_l):
                        area = int(stats[lid, cv2.CC_STAT_AREA])
                        if area < min_area_px:
                            continue
                        x0 = int(stats[lid, cv2.CC_STAT_LEFT])
                        y0 = int(stats[lid, cv2.CC_STAT_TOP])
                        cw = int(stats[lid, cv2.CC_STAT_WIDTH])
                        ch = int(stats[lid, cv2.CC_STAT_HEIGHT])
                        # 排除触及四边的家具/椅背/桌面
                        if x0 <= 2 or y0 <= 2 or x0 + cw >= w - 2 or y0 + ch >= h - 2:
                            continue

                        comp = (labels == lid)
                        comp_u8 = comp.astype(np.uint8)
                        dil_c = cv2.dilate(comp_u8, k_ring) - comp_u8
                        perim = max(int(dil_c.sum()), 1)
                        p_contact = float((dil_c & p_bin).sum()) / float(perim)
                        if p_contact < float(prop_min_contact):
                            continue

                        d_diff = float(np.median(dn[comp] - d_near_p[comp]))
                        if d_diff < 0.01:
                            continue

                        # 用宽外环绕过 DepthAnythingV2 紧贴发丝/衣袖的平滑过渡裙边
                        dil_w = cv2.dilate(comp_u8, k_wide) - comp_u8
                        outer_ring = (dil_w > 0) & (p_bin == 0)
                        if not outer_ring.any():
                            continue
                        d_cliff = float(np.median(dn[comp])) - float(np.median(dn[outer_ring]))
                        if d_cliff < 0.12:
                            continue

                        rescued[comp] = 1

                # 深度约束闭运算：补齐相机顶部五棱镜等 V 形缺口，绝不外溢到远处背景蓝天
                if rescued.any():
                    d_prop_floor = float(np.quantile(dn[rescued > 0], 0.10)) - 0.12
                    r_fill = max(12, int(round(38.0 * scale)))
                    k_fill = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (r_fill * 2 + 1, r_fill * 2 + 1))
                    rescued_closed = cv2.morphologyEx(rescued, cv2.MORPH_CLOSE, k_fill)
                    rescued = np.where((rescued_closed > 0) & (dn >= d_prop_floor) & (p_bin == 0), 1, rescued).astype(np.uint8)

            # 合并主体遮罩，并在人物与救回道具接缝处小核闭运算消除 1~2px 细缝
            subj = np.maximum(p_bin, rescued)
            if rescued.any():
                k_seam = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
                subj_closed = cv2.morphologyEx(subj, cv2.MORPH_CLOSE, k_seam)
                near_prop = cv2.dilate(rescued, np.ones((7, 7), dtype=np.uint8)) > 0
                subj = np.where(near_prop, subj_closed, subj).astype(np.uint8)

            # 3) 生成零折痕防渗色 Clean Plate（多尺度调和 Pull-Push 填充 + 高频微颗粒种子）
            bleed = max(2, int(round(float(outer_bleed_px) * scale)))
            k_bleed = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (bleed * 2 + 1, bleed * 2 + 1))
            hole_mask = cv2.dilate(subj, k_bleed)

            if hole_mask.any() and int((hole_mask > 0).sum()) < h * w:
                filled_full = _harmonic_pull_push_fill(img, hole_mask)

                # 在洞内注入与外围背景高频残差匹配的微颗粒种子，避免扩散注意力把整图材质带平
                ext_mask = hole_mask == 0
                if ext_mask.any():
                    hp = img - _gauss_blur_np(img, 3.0)
                    grain_std = float(np.clip(np.std(hp[ext_mask][::8]), 0.015, 0.038))
                else:
                    grain_std = 0.020
                rng = np.random.default_rng(42)
                grain = rng.standard_normal((h, w, 3), dtype=np.float32) * (grain_std * 0.9)
                filled_full = np.clip(filled_full + grain * (hole_mask > 0)[:, :, None], 0.0, 1.0)
            else:
                filled_full = img.copy()

            # 外部 100% 保持原像素，洞内完全替换抹除发丝/猫耳/线稿
            soft_w = np.clip(_gauss_blur_np(hole_mask.astype(np.float32), 1.5), 0.0, 1.0)
            clean_plate = np.clip(img * (1.0 - soft_w[:, :, None]) + filled_full * soft_w[:, :, None], 0.0, 1.0)

            # 4) 生成直观调试可视化图：绿=person，亮青黄=救回手持道具，红=outer_bleed 外扩环
            bleed_ring = (hole_mask > 0) & (subj == 0)
            dbg = img * 0.55
            p_m = (p_bin > 0)[:, :, None]
            r_m = (rescued > 0)[:, :, None]
            b_m = bleed_ring[:, :, None]
            dbg = np.where(p_m, dbg * 0.45 + np.array([0.10, 0.85, 0.30], dtype=np.float32) * 0.55, dbg)
            dbg = np.where(r_m, dbg * 0.25 + np.array([0.20, 0.98, 0.90], dtype=np.float32) * 0.75, dbg)
            dbg = np.where(b_m, dbg * 0.20 + np.array([1.00, 0.22, 0.18], dtype=np.float32) * 0.80, dbg)
            dbg = np.clip(dbg, 0.0, 1.0)

            out_plates.append(torch.from_numpy(clean_plate.astype(np.float32)))
            out_subjects.append(torch.from_numpy(subj.astype(np.float32)))
            out_props.append(torch.from_numpy(rescued.astype(np.float32)))
            out_debugs.append(torch.from_numpy(dbg.astype(np.float32)))

        return (
            torch.stack(out_plates, dim=0),
            torch.stack(out_subjects, dim=0),
            torch.stack(out_props, dim=0),
            torch.stack(out_debugs, dim=0),
        )
