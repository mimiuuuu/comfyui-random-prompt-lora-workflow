# -*- coding: utf-8 -*-
"""AnimaOpticalLens: GPU 物理级连续可变半径镜头光学与焦平面景深节点（V2 连续散景版）。

核心升级（彻底消除离散 7 层断层与碎块误判）：
1. 引导滤波（Guided Filter）去噪 + 鲁棒 3D 透视平面 IRLS 拟合：把单目深度修成干净、连续、无孔洞的**完整条状焦平面**。
2. 脸部锚定自动对焦 + 角色内部微景深压缩（char_depth_scale）：眼神/五官 100% 锐利，远侧发丝/尾巴/近膝盖自然微虚化去立牌感。
3. C¹ 软膝盖连续弥散圆（CoC）+ 逐像素连续可变半径 Vogel-Disk Gather/Scatter 散景（带黄金角交错梯度旋转去采样点）：
   - 全分辨率 16-tap 微过渡通道（0.0px → 3.0px 丝滑如水墨晕开）；
   - 半分辨率 64-tap 背景 Gather（严格剔除近景/角色防光晕溢色）+ HDR 发光圆斑与边缘猫眼；
   - 半分辨率 64-tap 前景 Scatter-as-Gather（近景物体自然半透明融化压边）。
4. 暖色 Halation、边缘加权色散、自然暗角、电影影调、全画面统一细微颗粒。
5. 等高线焦平面预览（1px / 4px / 8px 清晰等高线，一眼验真条状焦平面与平滑过渡）。
"""
import math
import cv2
import numpy as np
import torch
import torch.nn.functional as F


def _make_gaussian_kernel_fft(h, w, sigma, device):
    """生成居中对齐的归一化高斯核 rfft2（用于 Halation 与柔和光晕）。"""
    if sigma < 0.4:
        return None
    half = min(int(math.ceil(sigma * 3.0)), min(h, w) // 2 - 1)
    if half < 1:
        return None
    ksize = half * 2 + 1
    ys = torch.arange(-half, half + 1, device=device, dtype=torch.float32)
    xs = torch.arange(-half, half + 1, device=device, dtype=torch.float32)
    yy, xx = torch.meshgrid(ys, xs, indexing="ij")
    k = torch.exp(-(xx * xx + yy * yy) / (2.0 * sigma * sigma))
    k = k / k.sum().clamp_min(1e-8)

    padded = torch.zeros((h, w), device=device, dtype=torch.float32)
    padded[:ksize, :ksize] = k
    padded = torch.roll(padded, shifts=(-half, -half), dims=(0, 1))
    return torch.fft.rfft2(padded)


def _fft_convolve_batch(tensor_chw, kfft):
    if kfft is None:
        return tensor_chw
    _, h, w = tensor_chw.shape
    f = torch.fft.rfft2(tensor_chw)
    return torch.fft.irfft2(f * kfft.unsqueeze(0), s=(h, w))


def _guided_filter_gray(guide, src, radius, eps):
    """快速单通道引导滤波（cv2.boxFilter，2K 下 <10ms）。"""
    r = max(2, int(radius))
    k = (r * 2 + 1, r * 2 + 1)
    mean_I = cv2.boxFilter(guide, cv2.CV_32F, k, borderType=cv2.BORDER_REFLECT_101)
    mean_p = cv2.boxFilter(src, cv2.CV_32F, k, borderType=cv2.BORDER_REFLECT_101)
    corr_I = cv2.boxFilter(guide * guide, cv2.CV_32F, k, borderType=cv2.BORDER_REFLECT_101)
    corr_Ip = cv2.boxFilter(guide * src, cv2.CV_32F, k, borderType=cv2.BORDER_REFLECT_101)
    var_I = np.maximum(corr_I - mean_I * mean_I, 0.0)
    cov_Ip = corr_Ip - mean_I * mean_p
    a = cov_Ip / (var_I + float(eps))
    b = mean_p - a * mean_I
    mean_a = cv2.boxFilter(a, cv2.CV_32F, k, borderType=cv2.BORDER_REFLECT_101)
    mean_b = cv2.boxFilter(b, cv2.CV_32F, k, borderType=cv2.BORDER_REFLECT_101)
    return np.clip(mean_a * guide + mean_b, 0.0, 1.0)


def _fit_perspective_plane_irls(depth, bg_mask, iters=4):
    """Huber IRLS 鲁棒拟合背景 3D 透视深度平面 d(x,y) = a*x + b*y + c。"""
    h, w = depth.shape
    sh, sw = max(32, h // 8), max(32, w // 8)
    ds = cv2.resize(depth, (sw, sh), interpolation=cv2.INTER_AREA)
    ms = cv2.resize(bg_mask.astype(np.float32), (sw, sh), interpolation=cv2.INTER_AREA) > 0.7

    yy, xx = np.meshgrid(
        np.linspace(-1.0, 1.0, sh, dtype=np.float32),
        np.linspace(-1.0, 1.0, sw, dtype=np.float32),
        indexing="ij",
    )
    if int(ms.sum()) < 40:
        return depth.copy()

    xs = xx[ms].astype(np.float64)
    ys = yy[ms].astype(np.float64)
    zs = ds[ms].astype(np.float64)
    A = np.stack([xs, ys, np.ones_like(xs)], axis=1)
    wts = np.ones_like(zs)
    beta = np.array([0.0, 0.0, float(np.median(zs))], dtype=np.float64)
    delta = 0.09

    for _ in range(iters):
        swts = np.sqrt(wts)
        Aw = A * swts[:, None]
        zw = zs * swts
        try:
            beta, _, _, _ = np.linalg.lstsq(Aw, zw, rcond=None)
        except Exception:
            break
        res = np.abs(A @ beta - zs)
        wts = np.where(res <= delta, 1.0, delta / np.maximum(res, 1e-6))

    # 全分辨率生成平滑透视基准平面
    yy_f, xx_f = np.meshgrid(
        np.linspace(-1.0, 1.0, h, dtype=np.float32),
        np.linspace(-1.0, 1.0, w, dtype=np.float32),
        indexing="ij",
    )
    plane = beta[0] * xx_f + beta[1] * yy_f + beta[2]
    return np.clip(plane.astype(np.float32), 0.0, 1.0)


def _vogel_disk(n_taps, device):
    """生成 n_taps 个黄金角 Vogel 盘归一化偏移 (dx, dy) 与半径 r。"""
    golden = 2.399963229728653
    idx = torch.arange(n_taps, device=device, dtype=torch.float32)
    r = torch.sqrt((idx + 0.5) / float(n_taps))
    theta = idx * golden
    dx = r * torch.cos(theta)
    dy = r * torch.sin(theta)
    return dx, dy, r


def _interleaved_gradient_noise(h, w, device):
    """无规则低频结块的交错梯度噪声角度 [0, 2*pi)，消除散景圆点采样伪影。"""
    ys = torch.arange(h, device=device, dtype=torch.float32).unsqueeze(1)
    xs = torch.arange(w, device=device, dtype=torch.float32).unsqueeze(0)
    ign = torch.frac(52.9829189 * torch.frac(0.06711056 * xs + 0.00583715 * ys))
    return ign * (2.0 * math.pi)


def _apply_radial_ca(img_chw, strength, coc_hw):
    if strength <= 1e-4:
        return img_chw
    _, h, w = img_chw.shape
    device = img_chw.device
    ys = torch.linspace(-1.0, 1.0, h, device=device, dtype=torch.float32)
    xs = torch.linspace(-1.0, 1.0, w, device=device, dtype=torch.float32)
    yy, xx = torch.meshgrid(ys, xs, indexing="ij")
    r2 = ((xx * xx + yy * yy) / 2.0).clamp(0.0, 1.0)
    weight = r2 * (0.25 + 0.75 * coc_hw)

    max_shift_x = (strength * 2.5) * 2.0 / max(w, 1)
    max_shift_y = (strength * 2.5) * 2.0 / max(h, 1)
    grid_r = torch.stack([xx - xx * max_shift_x * weight * 2.5, yy - yy * max_shift_y * weight * 2.5], dim=-1).unsqueeze(0)
    grid_b = torch.stack([xx + xx * max_shift_x * weight * 2.5, yy + yy * max_shift_y * weight * 2.5], dim=-1).unsqueeze(0)

    r_ch = F.grid_sample(img_chw[0:1].unsqueeze(0), grid_r, mode="bilinear", padding_mode="border", align_corners=True)[0, 0]
    b_ch = F.grid_sample(img_chw[2:3].unsqueeze(0), grid_b, mode="bilinear", padding_mode="border", align_corners=True)[0, 0]
    return torch.stack([r_ch, img_chw[1], b_ch], dim=0)


def _smoothstep_t(edge0, edge1, x):
    if isinstance(edge0, torch.Tensor) or isinstance(edge1, torch.Tensor):
        denom = (edge1 - edge0).clamp_min(1e-6)
    else:
        denom = max(float(edge1 - edge0), 1e-6)
    t = ((x - edge0) / denom).clamp(0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _smoothstep_np(edge0, edge1, x):
    t = np.clip((x - edge0) / max(float(edge1 - edge0), 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _vogel_gather_bg(lin_rgb, w_hdr, coc_px, eff_depth, n_taps, chunk, cateye_w=None, reject_closer=True):
    """逐像素连续可变半径 Vogel-Disk 背景 Gather 散景（带交错梯度旋转与近景遮挡剔除）。"""
    device = lin_rgb.device
    _, h, w = lin_rgb.shape
    if float(coc_px.max().item()) < 0.15:
        return lin_rgb

    dx_all, dy_all, _ = _vogel_disk(n_taps, device)
    angle = _interleaved_gradient_noise(h, w, device)
    cos_a = torch.cos(angle)
    sin_a = torch.sin(angle)

    # 归一化像素坐标基准
    ys = torch.arange(h, device=device, dtype=torch.float32)
    xs = torch.arange(w, device=device, dtype=torch.float32)
    yy, xx = torch.meshgrid(ys, xs, indexing="ij")
    inv_w = 2.0 / max(w - 1, 1)
    inv_h = 2.0 / max(h - 1, 1)

    # 边缘轻微猫眼感（切向微微压扁）
    ce_scale_x = (1.0 - 0.28 * cateye_w) if cateye_w is not None else 1.0
    ce_scale_y = (1.0 + 0.08 * cateye_w) if cateye_w is not None else 1.0

    # 打包 (5, H, W): [r*hdr, g*hdr, b*hdr, coc, depth]
    src_pack = torch.cat([lin_rgb, coc_px.unsqueeze(0), eff_depth.unsqueeze(0), w_hdr.unsqueeze(0)], dim=0).unsqueeze(0)
    # src_pack: (1, 6, H, W)

    acc_rgb = torch.zeros((3, h, w), device=device, dtype=torch.float32)
    acc_w = torch.zeros((1, h, w), device=device, dtype=torch.float32)

    r_center = coc_px  # (H, W)
    d_center = eff_depth

    for start in range(0, n_taps, chunk):
        end = min(start + chunk, n_taps)
        for k in range(start, end):
            ox = (dx_all[k] * cos_a - dy_all[k] * sin_a) * ce_scale_x
            oy = (dx_all[k] * sin_a + dy_all[k] * cos_a) * ce_scale_y
            sx = (xx + ox * r_center) * inv_w - 1.0
            sy = (yy + oy * r_center) * inv_h - 1.0
            grid = torch.stack([sx, sy], dim=-1).unsqueeze(0)
            samp = F.grid_sample(src_pack, grid, mode="bilinear", padding_mode="border", align_corners=True)[0]
            s_rgb = samp[:3]
            s_coc = samp[3]
            s_dep = samp[4]
            s_hdr = samp[5]

            if reject_closer:
                # 严禁更近/更锐利的角色像素晕进背景散景！
                closer = (s_dep > d_center + 0.015).to(torch.float32)
                coc_ratio = (s_coc / r_center.clamp_min(0.5)).clamp(0.0, 1.0)
                w_occ = (1.0 - closer) + closer * coc_ratio * coc_ratio
                # 即使同深度，若采样点自身明显更清晰也适度降权防渗色
                w_sharp = torch.where(s_coc < r_center * 0.55, (s_coc / r_center.clamp_min(0.5)).clamp(0.0, 1.0), torch.ones_like(s_coc))
                wt = s_hdr * w_occ * w_sharp
            else:
                wt = s_hdr

            acc_rgb += s_rgb * wt.unsqueeze(0)
            acc_w += wt.unsqueeze(0)

    # 无有效采样时安全回退原像素
    valid = (acc_w > 1e-4).to(torch.float32)
    out = (acc_rgb / acc_w.clamp_min(1e-4)) * valid + lin_rgb * (1.0 - valid)
    return out.clamp(0.0, 4.0)


def _vogel_scatter_as_gather_fg(lin_rgb, w_hdr, coc_fg_px, n_taps, chunk):
    """逐像素连续可变半径前景 Scatter-as-Gather 散景（近景物体自然半透明融化压边）。"""
    device = lin_rgb.device
    _, h, w = lin_rgb.shape
    max_r = float(coc_fg_px.max().item())
    if max_r < 0.35:
        return None, None

    # 可分离 1D max_pool 快速算出每个像素可能被前景散景覆盖的最大半径
    kr = max(1, int(math.ceil(max_r)))
    ksize = min(kr * 2 + 1, 61)
    pad = ksize // 2
    r_in = coc_fg_px.unsqueeze(0).unsqueeze(0)
    r_max = F.max_pool2d(r_in, kernel_size=(1, ksize), stride=1, padding=(0, pad))
    r_max = F.max_pool2d(r_max, kernel_size=(ksize, 1), stride=1, padding=(pad, 0))[0, 0]

    # 没有前景能触及的区域直接跳过
    active = r_max > 0.25
    if not bool(active.any()):
        return None, None

    dx_all, dy_all, rad_all = _vogel_disk(n_taps, device)
    angle = _interleaved_gradient_noise(h, w, device)
    cos_a = torch.cos(angle)
    sin_a = torch.sin(angle)

    ys = torch.arange(h, device=device, dtype=torch.float32)
    xs = torch.arange(w, device=device, dtype=torch.float32)
    yy, xx = torch.meshgrid(ys, xs, indexing="ij")
    inv_w = 2.0 / max(w - 1, 1)
    inv_h = 2.0 / max(h - 1, 1)

    src_pack = torch.cat([lin_rgb, coc_fg_px.unsqueeze(0), w_hdr.unsqueeze(0)], dim=0).unsqueeze(0)

    acc_rgb = torch.zeros((3, h, w), device=device, dtype=torch.float32)
    acc_w = torch.zeros((1, h, w), device=device, dtype=torch.float32)
    acc_cov = torch.zeros((1, h, w), device=device, dtype=torch.float32)

    for start in range(0, n_taps, chunk):
        end = min(start + chunk, n_taps)
        for k in range(start, end):
            ox = dx_all[k] * cos_a - dy_all[k] * sin_a
            oy = dx_all[k] * sin_a + dy_all[k] * cos_a
            dist_q = rad_all[k] * r_max
            sx = (xx + ox * r_max) * inv_w - 1.0
            sy = (yy + oy * r_max) * inv_h - 1.0
            grid = torch.stack([sx, sy], dim=-1).unsqueeze(0)
            samp = F.grid_sample(src_pack, grid, mode="bilinear", padding_mode="border", align_corners=True)[0]
            s_rgb = samp[:3]
            s_fg_coc = samp[3]
            s_hdr = samp[4]

            # 物理散景盘覆盖判断：采样点 q 必须足够近且其自身前景弥散圆能盖到当前像素 p！
            cover = _smoothstep_t(dist_q - 1.0, dist_q + 1.0, s_fg_coc) * (s_fg_coc > 0.25).to(torch.float32)
            wt = cover * s_hdr
            acc_rgb += s_rgb * wt.unsqueeze(0)
            acc_w += wt.unsqueeze(0)
            acc_cov += cover.unsqueeze(0)

    fg_alpha = (acc_cov[0] / float(n_taps) * 1.65).clamp(0.0, 1.0)
    fg_rgb = acc_rgb / acc_w.clamp_min(1e-4)
    return fg_rgb.clamp(0.0, 4.0), fg_alpha


class AnimaOpticalLens:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": ("IMAGE",),
                "depth_map": ("IMAGE",),
                "focus_depth": ("FLOAT", {"default": -1.0, "min": -1.0, "max": 1.0, "step": 0.01}),
                "dof_width": ("FLOAT", {"default": 0.10, "min": 0.0, "max": 0.50, "step": 0.01}),
                "bg_blur_radius": ("FLOAT", {"default": 8.5, "min": 0.0, "max": 36.0, "step": 0.5}),
                "fg_blur_radius": ("FLOAT", {"default": 13.5, "min": 0.0, "max": 44.0, "step": 0.5}),
                "bokeh_highlight_boost": ("FLOAT", {"default": 0.50, "min": 0.0, "max": 2.0, "step": 0.05}),
                "halation_strength": ("FLOAT", {"default": 0.22, "min": 0.0, "max": 1.0, "step": 0.02}),
                "chromatic_aberration": ("FLOAT", {"default": 0.35, "min": 0.0, "max": 2.0, "step": 0.05}),
                "vignette_strength": ("FLOAT", {"default": 0.16, "min": 0.0, "max": 0.80, "step": 0.02}),
                "film_grain": ("FLOAT", {"default": 0.020, "min": 0.0, "max": 0.12, "step": 0.002}),
                "cinema_filter": ("FLOAT", {"default": 0.22, "min": 0.0, "max": 1.0, "step": 0.02}),
                "seed": ("INT", {"default": 42, "min": 0, "max": 0xFFFFFFFF}),
            },
            "optional": {
                "focus_mask": ("MASK",),
                "depth_smoothness": ("FLOAT", {"default": 0.60, "min": 0.0, "max": 1.0, "step": 0.05}),
                "plane_regularize": ("FLOAT", {"default": 0.40, "min": 0.0, "max": 0.85, "step": 0.05}),
                "char_depth_scale": ("FLOAT", {"default": 0.30, "min": 0.0, "max": 1.0, "step": 0.05}),
                "transition_softness": ("FLOAT", {"default": 1.25, "min": 0.5, "max": 2.5, "step": 0.05}),
            },
        }

    RETURN_TYPES = ("IMAGE", "IMAGE")
    RETURN_NAMES = ("image", "focus_plane_preview")
    FUNCTION = "apply"
    CATEGORY = "anima"

    @torch.no_grad()
    def apply(
        self,
        image,
        depth_map,
        focus_depth=-1.0,
        dof_width=0.10,
        bg_blur_radius=8.5,
        fg_blur_radius=13.5,
        bokeh_highlight_boost=0.50,
        halation_strength=0.22,
        chromatic_aberration=0.35,
        vignette_strength=0.16,
        film_grain=0.020,
        cinema_filter=0.22,
        seed=42,
        focus_mask=None,
        depth_smoothness=0.60,
        plane_regularize=0.40,
        char_depth_scale=0.30,
        transition_softness=1.25,
    ):
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        b, h, w, _ = image.shape
        scale = max(h, w) / 2048.0
        out_imgs = []
        out_previews = []

        ys = torch.linspace(-1.0, 1.0, h, device=device, dtype=torch.float32)
        xs = torch.linspace(-1.0, 1.0, w, device=device, dtype=torch.float32)
        yy, xx = torch.meshgrid(ys, xs, indexing="ij")
        r2_norm = ((xx * xx + yy * yy) / 2.0).clamp(0.0, 1.0)
        cateye_w_full = torch.clamp((r2_norm - 0.18) / 0.82, 0.0, 1.0).pow(1.4)

        hh, hw = max(16, h // 2), max(16, w // 2)
        cateye_w_half = F.interpolate(cateye_w_full.unsqueeze(0).unsqueeze(0), size=(hh, hw), mode="bilinear", align_corners=False)[0, 0]

        for i in range(b):
            img_np = np.clip(image[i].detach().cpu().numpy().astype(np.float32), 0.0, 1.0)
            lum_np = 0.299 * img_np[:, :, 0] + 0.587 * img_np[:, :, 1] + 0.114 * img_np[:, :, 2]

            d_raw_np = depth_map[min(i, depth_map.shape[0] - 1)].detach().cpu().numpy().astype(np.float32)
            if d_raw_np.ndim == 3 and d_raw_np.shape[2] >= 3:
                d_gray = 0.299 * d_raw_np[:, :, 0] + 0.587 * d_raw_np[:, :, 1] + 0.114 * d_raw_np[:, :, 2]
            else:
                d_gray = d_raw_np[..., 0] if d_raw_np.ndim == 3 else d_raw_np
            if d_gray.shape != (h, w):
                d_gray = cv2.resize(d_gray, (w, h), interpolation=cv2.INTER_LINEAR)

            # 1) 稳健分位归一化 [0, 1]
            d_lo, d_hi = np.quantile(d_gray[::4, ::4], [0.005, 0.995])
            depth_np = np.clip((d_gray - d_lo) / max(float(d_hi - d_lo), 1e-5), 0.0, 1.0)

            # 人物遮罩
            fmask_np = None
            if focus_mask is not None:
                m_raw = focus_mask[min(i, focus_mask.shape[0] - 1)].detach().cpu().numpy().astype(np.float32)
                if m_raw.shape != (h, w):
                    m_raw = cv2.resize(m_raw, (w, h), interpolation=cv2.INTER_LINEAR)
                fmask_np = np.clip(m_raw, 0.0, 1.0)

            # 2) Guided Filter 深度边缘清理 + 背景轻平滑（消除每把椅子上的深度碎坑）
            ds = float(depth_smoothness)
            if ds > 1e-3:
                gf_r = max(4, int(round(24.0 * scale)))
                gf_eps = 0.012 + 0.03 * ds
                d_gf = _guided_filter_gray(lum_np, depth_np, gf_r, gf_eps)
                depth_np = depth_np * (1.0 - ds * 0.85) + d_gf * (ds * 0.85)

                bg_sig = max(1.0, 6.0 * ds * scale)
                bg_k = min(int(math.ceil(bg_sig * 3.0)) * 2 + 1, 61)
                d_sm = cv2.GaussianBlur(depth_np, (bg_k, bg_k), sigmaX=bg_sig, sigmaY=bg_sig, borderType=cv2.BORDER_REFLECT_101)
                bg_gate = (1.0 - fmask_np) if fmask_np is not None else 1.0
                depth_np = depth_np * (1.0 - 0.55 * ds * bg_gate) + d_sm * (0.55 * ds * bg_gate)

            # 3) 鲁棒 3D 透视平面拟合（修补单目深度波动，让焦平面呈完整连续条状！）
            pr = float(plane_regularize)
            if pr > 1e-3:
                bg_for_fit = (fmask_np < 0.2) if fmask_np is not None else np.ones((h, w), dtype=bool)
                plane_hat = _fit_perspective_plane_irls(depth_np, bg_for_fit, iters=4)
                # 保留显著比拟合平面更近的真实前景物体，确保前景虚化不被压平！
                fg_occ_gate = _smoothstep_np(0.10, 0.22, depth_np - plane_hat)
                w_plane = pr * (1.0 - fg_occ_gate)
                if fmask_np is not None:
                    w_plane = w_plane * (1.0 - _smoothstep_np(0.15, 0.60, fmask_np))
                depth_np = depth_np * (1.0 - w_plane) + plane_hat * w_plane

            # 4) 脸部锚定自动对焦（取人物遮罩上 42% 区域的深度中位数，锁定五官而非膝盖/尾巴）
            if focus_depth >= 0.0:
                d_focus = float(focus_depth)
            elif fmask_np is not None and int((fmask_np > 0.5).sum()) > 100:
                ys_m = np.where(fmask_np > 0.5)[0]
                y_top, y_bot = int(ys_m.min()), int(ys_m.max())
                y_cut = y_top + max(16, int((y_bot - y_top) * 0.42))
                upper_vals = depth_np[y_top:y_cut, :][fmask_np[y_top:y_cut, :] > 0.5]
                if upper_vals.size > 40:
                    d_focus = float(np.median(upper_vals[::max(1, upper_vals.size // 16384)]))
                else:
                    all_vals = depth_np[fmask_np > 0.5]
                    d_focus = float(np.median(all_vals[::max(1, all_vals.size // 16384)]))
            else:
                cy1, cy2 = int(h * 0.35), int(h * 0.65)
                cx1, cx2 = int(w * 0.35), int(w * 0.65)
                d_focus = float(np.median(depth_np[cy1:cy2, cx1:cx2]))

            # 5) 角色内部自然微景深压缩（去纸片立牌感，同时保持五官/眼神/星光锐利）
            eff_depth_np = depth_np.copy()
            if fmask_np is not None:
                cds = float(char_depth_scale)
                # 只压缩未被极近前景遮挡的角色本体
                not_occluded_fg = (depth_np < d_focus + max(dof_width, 0.05) * 2.4).astype(np.float32)
                w_char = _smoothstep_np(0.25, 0.70, fmask_np) * not_occluded_fg
                compressed = np.clip(d_focus + cds * (depth_np - d_focus), 0.0, 1.0)
                eff_depth_np = eff_depth_np * (1.0 - w_char) + compressed * w_char

                # 手部极亮星光核心轻度锚定焦平面（防止魔法射线在近焦平面边变糊）
                hot_near = (lum_np > 0.90) & (img_np.max(axis=2) > 0.96)
                if hot_near.any():
                    k_dil = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(round(120 * scale)) | 1, int(round(120 * scale)) | 1))
                    near_p = cv2.dilate((fmask_np > 0.45).astype(np.uint8), k_dil) > 0
                    glow_anchor = cv2.GaussianBlur((hot_near & near_p).astype(np.float32), (15, 15), 4.0)
                    glow_anchor = np.clip(glow_anchor * 1.4, 0.0, 1.0)
                    eff_depth_np = eff_depth_np * (1.0 - glow_anchor) + d_focus * glow_anchor

            # 送入 GPU 做连续 C¹ 弥散圆与物理散景卷积
            eff_depth = torch.from_numpy(eff_depth_np).to(device=device, dtype=torch.float32)
            img_srgb = torch.from_numpy(img_np).to(device=device, dtype=torch.float32).permute(2, 0, 1)

            s = eff_depth - d_focus  # <0 远景(背景), >0 近景(前景)
            max_bg = max(d_focus, 0.08)
            max_fg = max(1.0 - d_focus, 0.08)
            ts = max(float(transition_softness), 0.5)
            knee = max(0.030, float(dof_width) * 0.55 * ts)

            # C¹ 软膝盖（0 斜率起步，丝滑无折角！）
            def soft_coc_px(dist, max_dist, max_rad):
                if max_rad <= 0.05:
                    return torch.zeros_like(dist)
                raw = F.softplus((dist - float(dof_width)) / knee) * knee
                base0 = F.softplus(torch.tensor(-float(dof_width) / knee, device=device, dtype=torch.float32)) * knee
                excess = (raw - base0).clamp_min(0.0)
                norm = (excess / max(max_dist * 0.80, 0.06)).clamp(0.0, 1.0)
                return norm.pow(1.0 / ts) * float(max_rad)

            coc_bg = soft_coc_px(-s, max_bg, bg_blur_radius)
            coc_fg = soft_coc_px(s, max_fg, fg_blur_radius)
            # 焦平面内微小残差 <0.35px 归零，保证五官/眼睛像素级锐利
            coc_bg = coc_bg * _smoothstep_t(0.15, 0.55, coc_bg)
            coc_fg = coc_fg * _smoothstep_t(0.15, 0.55, coc_fg)
            coc_abs = torch.maximum(coc_bg, coc_fg)
            coc_norm = (coc_abs / max(float(bg_blur_radius), float(fg_blur_radius), 1.0)).clamp(0.0, 1.0)

            # 连续焦平面可视化预览（绿=锐利条带，蓝=背景衰减，橙红=前景虚化，白线=1px/4px/8px等高线）
            lum_t = (0.299 * img_srgb[0] + 0.587 * img_srgb[1] + 0.114 * img_srgb[2]).clamp(0.0, 1.0)
            in_focus_v = (1.0 - _smoothstep_t(0.4, 2.2, coc_abs))
            bg_v = (coc_bg / max(float(bg_blur_radius), 1.0)).clamp(0.0, 1.0)
            fg_v = (coc_fg / max(float(fg_blur_radius), 1.0)).clamp(0.0, 1.0)

            tr = 0.12 * in_focus_v + 0.10 * bg_v + 1.00 * fg_v
            tg = 0.90 * in_focus_v + 0.45 * bg_v + 0.42 * fg_v
            tb = 0.30 * in_focus_v + 1.00 * bg_v + 0.08 * fg_v
            tint = torch.stack([tr, tg, tb], dim=0).clamp(0.0, 1.0)

            # 清晰等高线（1px, 4px, 8px）直观检验条带完整性与过渡宽窄
            contour = (
                torch.exp(-((coc_abs - 1.0) / 0.18).pow(2))
                + torch.exp(-((coc_abs - 4.0) / 0.25).pow(2))
                + torch.exp(-((coc_abs - 8.0) / 0.30).pow(2))
            ).clamp(0.0, 1.0)
            prev_chw = (lum_t.unsqueeze(0) * 0.50 + tint * 0.50).clamp(0.0, 1.0)
            prev_chw = (prev_chw * (1.0 - 0.65 * contour.unsqueeze(0)) + 0.98 * (0.65 * contour.unsqueeze(0))).clamp(0.0, 1.0)
            out_previews.append(prev_chw.permute(1, 2, 0).cpu())

            # 转线性光空间 + HDR 散景高光加权
            lin = img_srgb.pow(2.2)
            lum_lin = (0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]).clamp(0.0, 1.0)
            w_hdr = 1.0 + float(bokeh_highlight_boost) * lum_lin.pow(2.5) * 3.5

            # Pass A: 全分辨率 16-tap 连续微过渡 Gather（0..3.0px 如水墨晕开）
            coc_micro = coc_bg.clamp(0.0, 3.0)
            bg_micro = _vogel_gather_bg(lin, w_hdr, coc_micro, eff_depth, n_taps=16, chunk=4, cateye_w=None, reject_closer=True)

            # Pass B: 半分辨率 64-tap 连续背景散景 Gather（无断层、高光圆斑、边缘猫眼）
            lin_h = F.interpolate(lin.unsqueeze(0), size=(hh, hw), mode="area")[0]
            hdr_h = F.interpolate(w_hdr.unsqueeze(0).unsqueeze(0), size=(hh, hw), mode="area")[0, 0]
            coc_bg_h = F.interpolate((coc_bg * 0.5).unsqueeze(0).unsqueeze(0), size=(hh, hw), mode="bilinear", align_corners=False)[0, 0]
            coc_fg_h = F.interpolate((coc_fg * 0.5).unsqueeze(0).unsqueeze(0), size=(hh, hw), mode="bilinear", align_corners=False)[0, 0]
            dep_h = F.interpolate(eff_depth.unsqueeze(0).unsqueeze(0), size=(hh, hw), mode="bilinear", align_corners=False)[0, 0]

            bg_far_h = _vogel_gather_bg(lin_h, hdr_h, coc_bg_h, dep_h, n_taps=64, chunk=8, cateye_w=cateye_w_half, reject_closer=True)
            bg_far = F.interpolate(bg_far_h.unsqueeze(0), size=(h, w), mode="bilinear", align_corners=False)[0]

            # 在 1.4px ~ 3.4px 之间丝滑过渡合并 Pass A 与 Pass B
            mix_far = _smoothstep_t(1.4, 3.4, coc_bg)
            mix_sharp = _smoothstep_t(0.08, 0.85, coc_bg)
            comp = lin * (1.0 - mix_sharp.unsqueeze(0)) + bg_micro * mix_sharp.unsqueeze(0)
            comp = comp * (1.0 - mix_far.unsqueeze(0)) + bg_far * mix_far.unsqueeze(0)

            # Pass C: 半分辨率 64-tap 前景 Scatter-as-Gather 散景（自然压边）
            fg_rgb_h, fg_a_h = _vogel_scatter_as_gather_fg(lin_h, hdr_h, coc_fg_h, n_taps=64, chunk=8)
            if fg_rgb_h is not None:
                fg_rgb = F.interpolate(fg_rgb_h.unsqueeze(0), size=(h, w), mode="bilinear", align_corners=False)[0]
                fg_alpha = F.interpolate(fg_a_h.unsqueeze(0).unsqueeze(0), size=(h, w), mode="bilinear", align_corners=False)[0, 0]
                # 平滑衔接前景起糊阈值
                fg_alpha = fg_alpha * _smoothstep_t(0.15, 0.90, coc_fg + fg_alpha * 1.2)
                comp = comp * (1.0 - fg_alpha.unsqueeze(0)) + fg_rgb * fg_alpha.unsqueeze(0)

            # Pass D: 暖色光学 Halation 呼吸晕染
            if halation_strength > 1e-4:
                pad_px = min(48, min(h, w) // 8)
                ph, pw = h + pad_px * 2, w + pad_px * 2
                excess = F.relu(comp - 0.68)
                k_wide = _make_gaussian_kernel_fft(ph, pw, sigma=18.0, device=device)
                k_tight = _make_gaussian_kernel_fft(ph, pw, sigma=6.0, device=device)
                ex_p = F.pad(excess.unsqueeze(0), (pad_px, pad_px, pad_px, pad_px), mode="reflect")[0]
                halo_w = _fft_convolve_batch(ex_p, k_wide)[:, pad_px:pad_px + h, pad_px:pad_px + w]
                halo_t = _fft_convolve_batch(ex_p, k_tight)[:, pad_px:pad_px + h, pad_px:pad_px + w]
                warm_tint = torch.tensor([1.0, 0.58, 0.34], device=device, dtype=torch.float32).view(3, 1, 1)
                comp = comp + (halo_w * warm_tint * 0.55 + halo_t * 0.45) * float(halation_strength)

            out_srgb = comp.clamp(0.0, 1.0).pow(1.0 / 2.2)

            # 边缘加权径向色散
            out_srgb = _apply_radial_ca(out_srgb, float(chromatic_aberration), coc_norm)

            # 克制的电影滤镜影调
            if cinema_filter > 1e-4:
                cf = float(cinema_filter)
                lifted = 0.025 * cf + out_srgb * (1.0 - 0.045 * cf)
                scurve = lifted - 0.04 * cf * torch.sin(lifted * math.pi * 2.0) * 0.35
                lum_c = (0.299 * scurve[0] + 0.587 * scurve[1] + 0.114 * scurve[2]).unsqueeze(0)
                sh_w = (1.0 - lum_c).pow(1.8)
                hi_w = lum_c.pow(1.8)
                cool_vec = torch.tensor([-0.025, 0.004, 0.032], device=device).view(3, 1, 1)
                warm_vec = torch.tensor([0.030, 0.012, -0.022], device=device).view(3, 1, 1)
                graded = scurve + (cool_vec * sh_w + warm_vec * hi_w) * cf
                graded = graded * (1.0 - 0.06 * cf) + lum_c * (0.06 * cf)
                out_srgb = graded.clamp(0.0, 1.0)

            # 自然暗角
            if vignette_strength > 1e-4:
                vig = 1.0 - float(vignette_strength) * (0.35 * r2_norm + 0.65 * r2_norm.pow(2))
                out_srgb = out_srgb * vig.unsqueeze(0)

            # 全画面统一细微颗粒（焦内与焦外质感一致）
            if film_grain > 1e-4:
                gen = torch.Generator(device=device)
                gen.manual_seed(int(seed) + i * 9973)
                g_luma = torch.randn((1, h, w), generator=gen, device=device, dtype=torch.float32)
                g_chroma = torch.randn((3, h, w), generator=gen, device=device, dtype=torch.float32)
                grain = g_luma * 0.82 + g_chroma * 0.18
                lum_g = (0.299 * out_srgb[0] + 0.587 * out_srgb[1] + 0.114 * out_srgb[2]).unsqueeze(0)
                g_mask = 0.65 + 0.55 * (1.0 - (lum_g - 0.35).abs() * 1.4).clamp(0.0, 1.0)
                out_srgb = (out_srgb + grain * float(film_grain) * g_mask).clamp(0.0, 1.0)

            out_imgs.append(out_srgb.permute(1, 2, 0).cpu())

        return (torch.stack(out_imgs, dim=0), torch.stack(out_previews, dim=0))


class AnimaSmartSubjectMask:
    """智能主体与发光物保护遮罩：在 SAM3 person 遮罩基础上，自动救回人物手部/周边
    紧连的发光魔法、星光射线与小火花，并利用局部对比度 + 深度门控杜绝误抓远处窗户/大色块。
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": ("IMAGE",),
                "person_mask": ("MASK",),
                "glow_protect": ("BOOLEAN", {"default": True}),
                "glow_radius": ("INT", {"default": 220, "min": 0, "max": 600, "step": 10}),
                "glow_lum_threshold": ("FLOAT", {"default": 0.80, "min": 0.40, "max": 0.98, "step": 0.02}),
                "glow_contrast_threshold": ("FLOAT", {"default": 0.16, "min": 0.02, "max": 0.50, "step": 0.01}),
                "depth_floor": ("FLOAT", {"default": 0.15, "min": 0.0, "max": 0.80, "step": 0.01}),
                "grow_glow": ("INT", {"default": 6, "min": 0, "max": 40, "step": 1}),
                "feather": ("INT", {"default": 8, "min": 0, "max": 40, "step": 1}),
            },
            "optional": {
                "depth_map": ("IMAGE",),
                "extra_mask": ("MASK",),
            },
        }

    RETURN_TYPES = ("MASK", "MASK", "IMAGE")
    RETURN_NAMES = ("smart_subject_mask", "glow_only_mask", "preview")
    FUNCTION = "run"
    CATEGORY = "anima"

    def run(
        self,
        image,
        person_mask,
        glow_protect=True,
        glow_radius=220,
        glow_lum_threshold=0.80,
        glow_contrast_threshold=0.16,
        depth_floor=0.15,
        grow_glow=6,
        feather=8,
        depth_map=None,
        extra_mask=None,
    ):
        b, h, w, _ = image.shape
        scale = max(h, w) / 2048.0
        scaled_radius = max(1, int(round(glow_radius * scale)))
        touch_px = max(4, int(round(18 * scale)))
        close_px = max(3, int(round(5 * scale)))
        if close_px % 2 == 0:
            close_px += 1
        spark_radius = max(10, int(round(140 * scale)))
        spark_max_area = max(50, int(round(2500 * scale * scale)))
        grow_px = max(0, int(round(grow_glow * scale)))
        feather_px = max(0, int(round(feather * scale)))

        out_smart = []
        out_glow = []
        out_prev = []

        for i in range(b):
            img_np = np.clip(image[i].detach().cpu().numpy().astype(np.float32), 0.0, 1.0)
            pm_raw = person_mask[min(i, person_mask.shape[0] - 1)].detach().cpu().numpy().astype(np.float32)
            if pm_raw.shape != (h, w):
                pm_raw = cv2.resize(pm_raw, (w, h), interpolation=cv2.INTER_LINEAR)
            pm = np.clip(pm_raw, 0.0, 1.0)

            rescued = np.zeros((h, w), dtype=np.float32)

            if glow_protect or extra_mask is not None:
                p_bin = (pm > 0.35).astype(np.uint8)
                dist_from_person = cv2.distanceTransform(1 - p_bin, cv2.DIST_L2, 5)
                near_gate = dist_from_person <= float(scaled_radius)

                if glow_protect and glow_radius > 0:
                    max_rgb = img_np.max(axis=2)
                    lum = 0.299 * img_np[:, :, 0] + 0.587 * img_np[:, :, 1] + 0.114 * img_np[:, :, 2]

                    sw, sh = max(16, w // 4), max(16, h // 4)
                    small_max = cv2.resize(max_rgb, (sw, sh), interpolation=cv2.INTER_AREA)
                    k_bg = max(9, int(round(95 * scale / 4.0)))
                    if k_bg % 2 == 0:
                        k_bg += 1
                    local_bg_small = cv2.GaussianBlur(small_max, (k_bg, k_bg), 0)
                    local_bg = cv2.resize(local_bg_small, (w, h), interpolation=cv2.INTER_LINEAR)

                    bright_core = (lum > 0.88) & (max_rgb > 0.94)
                    glow_ray = (max_rgb > float(glow_lum_threshold)) & (
                        (max_rgb - local_bg) > float(glow_contrast_threshold)
                    )
                    cand = (bright_core | glow_ray) & near_gate

                    if depth_map is not None and depth_floor > 0.0:
                        d_raw = depth_map[min(i, depth_map.shape[0] - 1)].detach().cpu().numpy().astype(np.float32)
                        if d_raw.ndim == 3 and d_raw.shape[2] >= 3:
                            d_gray = 0.299 * d_raw[:, :, 0] + 0.587 * d_raw[:, :, 1] + 0.114 * d_raw[:, :, 2]
                        else:
                            d_gray = d_raw[..., 0] if d_raw.ndim == 3 else d_raw
                        if d_gray.shape != (h, w):
                            d_gray = cv2.resize(d_gray, (w, h), interpolation=cv2.INTER_LINEAR)
                        d_lo, d_hi = np.quantile(d_gray[::4, ::4], [0.005, 0.995])
                        d_norm = np.clip((d_gray - d_lo) / max(float(d_hi - d_lo), 1e-5), 0.0, 1.0)
                        cand = cand & (d_norm >= float(depth_floor))

                    cand_u8 = cand.astype(np.uint8)
                    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (close_px, close_px))
                    cand_closed = cv2.morphologyEx(cand_u8, cv2.MORPH_CLOSE, k_close)

                    k_touch = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (touch_px * 2 + 1, touch_px * 2 + 1))
                    touch_seed = cv2.dilate(p_bin, k_touch) > 0

                    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(cand_closed, connectivity=8)
                    core_mask = np.zeros((h, w), dtype=np.uint8)
                    touching_ids = set(np.unique(labels[touch_seed]))
                    touching_ids.discard(0)
                    min_core_px = max(12, int(round(40 * scale * scale)))
                    true_bright = (lum > 0.89) & (max_rgb > 0.96)
                    for lid in touching_ids:
                        comp = (labels == lid)
                        if int(true_bright[comp].sum()) >= min_core_px:
                            core_mask[comp] = 1

                    keep_mask = core_mask.copy()
                    if core_mask.any():
                        dist_from_core = cv2.distanceTransform(1 - core_mask, cv2.DIST_L2, 5)
                        for lid in range(1, num_labels):
                            if lid in touching_ids and keep_mask[labels == lid].any():
                                continue
                            area = int(stats[lid, cv2.CC_STAT_AREA])
                            if area <= 0 or area >= spark_max_area:
                                continue
                            comp = (labels == lid)
                            if float(dist_from_core[comp].min()) > float(spark_radius):
                                continue
                            if float(max_rgb[comp].max()) > 0.90 and float((max_rgb - local_bg)[comp].max()) > 0.20:
                                keep_mask[comp] = 1

                    if grow_px > 0 and keep_mask.any():
                        k_grow = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (grow_px * 2 + 1, grow_px * 2 + 1))
                        keep_mask = cv2.dilate(keep_mask, k_grow)
                    rescued = np.maximum(rescued, keep_mask.astype(np.float32))

                if extra_mask is not None:
                    em_raw = extra_mask[min(i, extra_mask.shape[0] - 1)].detach().cpu().numpy().astype(np.float32)
                    if em_raw.shape != (h, w):
                        em_raw = cv2.resize(em_raw, (w, h), interpolation=cv2.INTER_LINEAR)
                    em = np.clip(em_raw, 0.0, 1.0) * near_gate.astype(np.float32)
                    rescued = np.maximum(rescued, em)

                if feather_px > 0 and rescued.max() > 0.0:
                    fk = feather_px * 2 + 1
                    rescued = cv2.GaussianBlur(rescued, (fk, fk), max(1.0, feather_px * 0.55))
                    rescued = np.clip(rescued, 0.0, 1.0)

            glow_only = np.clip(rescued * (1.0 - pm), 0.0, 1.0)
            smart = np.clip(np.maximum(pm, rescued), 0.0, 1.0)

            prev = img_np * 0.48
            prev[:, :, 1] = np.clip(prev[:, :, 1] + pm * 0.55, 0.0, 1.0)
            prev[:, :, 0] = np.clip(prev[:, :, 0] + glow_only * 0.95, 0.0, 1.0)
            prev[:, :, 2] = np.clip(prev[:, :, 2] + glow_only * 0.65, 0.0, 1.0)
            prev[:, :, 1] = np.clip(prev[:, :, 1] + glow_only * 0.30, 0.0, 1.0)

            out_smart.append(torch.from_numpy(smart))
            out_glow.append(torch.from_numpy(glow_only))
            out_prev.append(torch.from_numpy(prev))

        return (
            torch.stack(out_smart, dim=0),
            torch.stack(out_glow, dim=0),
            torch.stack(out_prev, dim=0),
        )
