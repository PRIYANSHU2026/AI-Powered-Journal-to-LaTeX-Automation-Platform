"""Shared visual design system, drawing primitives, and GIF export utilities
for AutoLaTeX's documentation animations.

Uses the dark-slate + JNCASR blue palette from frontend/src/index.css and
renders at 2x supersampling before Lanczos downscaling for crisp text and edges.
"""

from __future__ import annotations

import math
import os
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# Color Palette (aligned with frontend/src/index.css dark theme)
# ---------------------------------------------------------------------------

BG = (15, 23, 42)            # #0f172a slate-900
BG_DEEP = (10, 16, 30)       # deeper corner shadow
DOT_COLOR = (30, 41, 59)     # #1e293b subtle grid dots

CARD = (26, 36, 56)          # slightly lifted #1e293b tint
CARD_DARK = (19, 27, 44)     # inner panel surface
CARD_ACTIVE = (30, 46, 74)   # subtly illuminated card
BORDER = (51, 65, 85)        # #334155
BORDER_SOFT = (40, 52, 72)

PRIMARY = (13, 94, 168)      # #0D5EA8 JNCASR Royal Blue
BLUE = (47, 128, 195)        # #2F80C3 Secondary Blue
ACCENT = (95, 165, 221)      # #5FA5DD Accent Blue
CYAN = (56, 189, 248)        # #38bdf8 highlight packet

SUCCESS = (16, 185, 129)     # #10b981 Emerald
SUCCESS_BG = (16, 54, 46)
WARNING = (245, 158, 11)     # #f59e0b Amber
WARNING_BG = (58, 42, 19)
PURPLE = (139, 92, 246)      # #8b5cf6 Template/AST accent
PURPLE_BG = (42, 30, 70)
ROSE = (244, 63, 94)         # #f43f5e figure/error badge
BLUE_BG = (20, 47, 79)

TEXT = (241, 245, 249)       # #f1f5f9
TEXT_SEC = (148, 163, 184)   # #94a3b8
TEXT_MUTED = (100, 116, 139) # #64748b

# Paper colors (used for mock source & compiled PDF previews)
PAPER_BG = (250, 251, 253)
PAPER_BORDER = (203, 213, 225)
PAPER_INK = (30, 41, 59)
PAPER_MUTED = (100, 116, 139)
PAPER_LINE = (203, 213, 225)

# Syntax highlight colors for LaTeX code panel
SYN_CMD = (95, 165, 221)     # \documentclass, \begin
SYN_KEY = (196, 181, 253)    # options / env names
SYN_STR = (110, 231, 183)    # title/content highlights
SYN_CMT = (100, 116, 139)    # % comments
SYN_SYM = (252, 211, 77)     # braces / math $
SYN_TXT = (226, 232, 240)    # normal text

SCALE = 2  # 2x supersampling factor


# ---------------------------------------------------------------------------
# Easing & math helpers
# ---------------------------------------------------------------------------

def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def ease_out_cubic(t: float) -> float:
    t = clamp(t)
    return 1.0 - (1.0 - t) ** 3


def ease_in_out(t: float) -> float:
    t = clamp(t)
    return 3 * t * t - 2 * t * t * t


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_color(
    c1: tuple[int, int, int],
    c2: tuple[int, int, int],
    t: float,
) -> tuple[int, int, int]:
    t = clamp(t)
    return (
        int(round(lerp(c1[0], c2[0], t))),
        int(round(lerp(c1[1], c2[1], t))),
        int(round(lerp(c1[2], c2[2], t))),
    )


def window_progress(t: float, start: float, end: float) -> float:
    if end <= start:
        return 1.0 if t >= start else 0.0
    return clamp((t - start) / (end - start))


def pulse(t: float, start: float, end: float, fade: float = 0.25) -> float:
    """Smooth 0 -> 1 -> 0 envelope active on [start, end]."""
    if t < start or t > end:
        return 0.0
    if end - start <= 2 * fade:
        return math.sin(math.pi * (t - start) / max(1e-6, end - start))
    if t < start + fade:
        return ease_in_out((t - start) / fade)
    if t > end - fade:
        return ease_in_out((end - t) / fade)
    return 1.0


def S(val: float) -> int:
    """Scale logical coordinate to supersampled pixel coordinate."""
    return int(round(val * SCALE))


def S_box(box: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    return (S(box[0]), S(box[1]), S(box[2]), S(box[3]))


# ---------------------------------------------------------------------------
# Font discovery (macOS primary + Linux fallbacks)
# ---------------------------------------------------------------------------

_SANS_CANDIDATES = {
    "regular": [
        ("/System/Library/Fonts/Avenir Next.ttc", 7),
        ("/System/Library/Fonts/HelveticaNeue.ttc", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
    ],
    "medium": [
        ("/System/Library/Fonts/Avenir Next.ttc", 5),
        ("/System/Library/Fonts/HelveticaNeue.ttc", 10),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
    ],
    "semibold": [
        ("/System/Library/Fonts/Avenir Next.ttc", 2),
        ("/System/Library/Fonts/HelveticaNeue.ttc", 1),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
    ],
    "bold": [
        ("/System/Library/Fonts/Avenir Next.ttc", 0),
        ("/System/Library/Fonts/HelveticaNeue.ttc", 1),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
    ],
}

_MONO_CANDIDATES = {
    "regular": [
        ("/System/Library/Fonts/Menlo.ttc", 0),
        ("/System/Library/Fonts/Courier.ttc", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 0),
    ],
    "bold": [
        ("/System/Library/Fonts/Menlo.ttc", 1),
        ("/System/Library/Fonts/Courier.ttc", 1),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 0),
    ],
}


@lru_cache(maxsize=128)
def font(size: float, weight: str = "regular", mono: bool = False) -> ImageFont.FreeTypeFont:
    table = _MONO_CANDIDATES if mono else _SANS_CANDIDATES
    candidates = table.get(weight, table["regular"])
    px = max(8, int(round(size * SCALE)))
    for path, index in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, px, index=index)
            except Exception:
                continue
    return ImageFont.load_default()


def text_size(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=fnt)
    return bbox[2] - bbox[0], bbox[3] - bbox[1]


# ---------------------------------------------------------------------------
# Background & compositing
# ---------------------------------------------------------------------------

def make_background(width: int, height: int) -> Image.Image:
    """Pre-render crisp dark-slate canvas with subtle dot grid & ambient glows.

    Uses gentle stepped/quantization-friendly glows so GIF palette compression
    stays compact and free of banding/speckling.
    """
    sw, sh = S(width), S(height)
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)

    base = np.zeros((sh, sw, 3), dtype=np.float32)
    base[..., 0] = BG[0]
    base[..., 1] = BG[1]
    base[..., 2] = BG[2]

    # Soft radial royal-blue ambient glow top-left
    d1 = np.sqrt(((xx - sw * 0.14) / (sw * 0.50)) ** 2 + ((yy - sh * 0.08) / (sh * 0.60)) ** 2)
    g1 = np.clip(1.0 - d1, 0.0, 1.0) ** 2.0
    # Soft cyan/teal glow bottom-right
    d2 = np.sqrt(((xx - sw * 0.88) / (sw * 0.50)) ** 2 + ((yy - sh * 0.92) / (sh * 0.60)) ** 2)
    g2 = np.clip(1.0 - d2, 0.0, 1.0) ** 2.2

    base[..., 0] += g1 * 11 + g2 * 5
    base[..., 1] += g1 * 28 + g2 * 24
    base[..., 2] += g1 * 56 + g2 * 46

    img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")

    # Subtle dot grid
    overlay = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    step = S(28)
    r = max(1, S(1.0))
    for y in range(step // 2, sh, step):
        for x in range(step // 2, sw, step):
            od.ellipse((x - r, y - r, x + r, y + r), fill=(148, 163, 184, 22))
    img = Image.alpha_composite(img, overlay)
    return img


def add_glow_rect(
    canvas: Image.Image,
    box: tuple[float, float, float, float],
    color: tuple[int, int, int],
    radius: float = 12,
    strength: float = 0.45,
    expand: float = 10,
    blur: float = 14,
) -> None:
    """Alpha-composite a soft colored halo behind an active card."""
    if strength <= 0.01:
        return
    pad = S(expand + blur * 2)
    bx0, by0, bx1, by1 = S_box(box)
    ox0 = max(0, bx0 - pad)
    oy0 = max(0, by0 - pad)
    ox1 = min(canvas.width, bx1 + pad)
    oy1 = min(canvas.height, by1 + pad)
    gw, gh = ox1 - ox0, oy1 - oy0
    if gw <= 0 or gh <= 0:
        return
    layer = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    alpha = int(round(255 * clamp(strength)))
    ld.rounded_rectangle(
        (bx0 - ox0 - S(expand * 0.35), by0 - oy0 - S(expand * 0.35),
         bx1 - ox0 + S(expand * 0.35), by1 - oy0 + S(expand * 0.35)),
        radius=S(radius + 3),
        fill=(color[0], color[1], color[2], alpha),
    )
    layer = layer.filter(ImageFilter.GaussianBlur(radius=S(blur)))
    canvas.alpha_composite(layer, (ox0, oy0))


def rounded_card(
    draw: ImageDraw.ImageDraw,
    box: tuple[float, float, float, float],
    radius: float = 10,
    fill: tuple = CARD,
    outline: tuple | None = BORDER,
    width: float = 1.5,
) -> None:
    draw.rounded_rectangle(
        S_box(box),
        radius=S(radius),
        fill=fill,
        outline=outline,
        width=max(1, S(width)) if outline else 0,
    )


def pill(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    label: str,
    fnt: ImageFont.FreeTypeFont,
    bg: tuple,
    fg: tuple,
    border: tuple | None = None,
    pad_x: float = 8,
    pad_y: float = 3.5,
    center_x: bool = False,
    center_y: bool = False,
) -> tuple[float, float, float, float]:
    """Draw a rounded pill badge; returns logical bounding box."""
    tw, th = text_size(draw, label, fnt)
    lw = tw / SCALE + pad_x * 2
    lh = th / SCALE + pad_y * 2
    x0 = x - lw / 2 if center_x else x
    y0 = y - lh / 2 if center_y else y
    x1, y1 = x0 + lw, y0 + lh
    draw.rounded_rectangle(
        S_box((x0, y0, x1, y1)),
        radius=S(lh / 2),
        fill=bg,
        outline=border,
        width=max(1, S(1)) if border else 0,
    )
    # Center text accurately using textbbox top offset
    bbox = draw.textbbox((0, 0), label, font=fnt)
    tx = S(x0 + lw / 2) - (bbox[2] + bbox[0]) / 2
    ty = S(y0 + lh / 2) - (bbox[3] + bbox[1]) / 2
    draw.text((tx, ty), label, font=fnt, fill=fg)
    return (x0, y0, x1, y1)


def draw_text_centered(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    text: str,
    fnt: ImageFont.FreeTypeFont,
    fill: tuple,
) -> None:
    bbox = draw.textbbox((0, 0), text, font=fnt)
    tx = S(cx) - (bbox[2] + bbox[0]) / 2
    ty = S(cy) - (bbox[3] + bbox[1]) / 2
    draw.text((tx, ty), text, font=fnt, fill=fill)


# ---------------------------------------------------------------------------
# Vector icons (drawn cleanly so no missing emoji glyphs occur)
# ---------------------------------------------------------------------------

def draw_check_circle(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r: float,
    bg: tuple = SUCCESS,
    fg: tuple = (255, 255, 255),
) -> None:
    draw.ellipse(S_box((cx - r, cy - r, cx + r, cy + r)), fill=bg)
    p1 = (S(cx - r * 0.42), S(cy + r * 0.02))
    p2 = (S(cx - r * 0.12), S(cy + r * 0.34))
    p3 = (S(cx + r * 0.45), S(cy - r * 0.30))
    draw.line([p1, p2, p3], fill=fg, width=max(2, S(r * 0.24)), joint="curve")


def draw_lock_icon(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    size: float,
    color: tuple = PURPLE,
) -> None:
    bw, bh = size * 0.78, size * 0.56
    bx0, by0 = cx - bw / 2, cy - bh * 0.25
    bx1, by1 = cx + bw / 2, by0 + bh
    # Shackle
    sr = size * 0.24
    draw.arc(
        S_box((cx - sr, by0 - sr * 1.45, cx + sr, by0 + sr * 0.55)),
        start=180,
        end=360,
        fill=color,
        width=max(2, S(size * 0.13)),
    )
    draw.rounded_rectangle(S_box((bx0, by0, bx1, by1)), radius=S(size * 0.1), fill=color)
    kr = size * 0.08
    draw.ellipse(S_box((cx - kr, by0 + bh * 0.34 - kr, cx + kr, by0 + bh * 0.34 + kr)), fill=BG)


def draw_shield_icon(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    size: float,
    color: tuple = SUCCESS,
) -> None:
    h = size * 0.52
    w = size * 0.44
    pts = [
        (S(cx), S(cy - h)),
        (S(cx + w), S(cy - h * 0.62)),
        (S(cx + w * 0.88), S(cy + h * 0.18)),
        (S(cx), S(cy + h)),
        (S(cx - w * 0.88), S(cy + h * 0.18)),
        (S(cx - w), S(cy - h * 0.62)),
    ]
    draw.polygon(pts, fill=color)
    p1 = (S(cx - w * 0.38), S(cy + h * 0.02))
    p2 = (S(cx - w * 0.08), S(cy + h * 0.30))
    p3 = (S(cx + w * 0.42), S(cy - h * 0.25))
    draw.line([p1, p2, p3], fill=BG, width=max(2, S(size * 0.12)), joint="curve")


# ---------------------------------------------------------------------------
# Curved connectors & animated data packets
# ---------------------------------------------------------------------------

def bezier_points(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    steps: int = 40,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def sample_polyline(pts: Sequence[tuple[float, float]], u: float) -> tuple[float, float]:
    """Return interpolated point at normalized arc-length u in [0, 1]."""
    u = clamp(u)
    if len(pts) == 1:
        return pts[0]
    segs = [math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1)]
    total = sum(segs) or 1.0
    target = u * total
    acc = 0.0
    for i, slen in enumerate(segs):
        if acc + slen >= target or i == len(segs) - 1:
            local = (target - acc) / (slen or 1.0)
            return (lerp(pts[i][0], pts[i + 1][0], local), lerp(pts[i][1], pts[i + 1][1], local))
        acc += slen
    return pts[-1]


def draw_connector(
    draw: ImageDraw.ImageDraw,
    pts: Sequence[tuple[float, float]],
    color: tuple = BORDER,
    width: float = 2.2,
    dashed: bool = False,
    arrow: bool = True,
    arrow_size: float = 7.5,
) -> None:
    spts = [(S(x), S(y)) for x, y in pts]
    w = max(1, S(width))
    if not dashed:
        draw.line(spts, fill=color, width=w, joint="curve")
    else:
        dash_len = S(6)
        gap_len = S(5)
        dist = 0.0
        on = True
        for i in range(len(spts) - 1):
            x0, y0 = spts[i]
            x1, y1 = spts[i + 1]
            seg = math.hypot(x1 - x0, y1 - y0)
            if seg < 0.5:
                continue
            pos = 0.0
            while pos < seg:
                step = (dash_len if on else gap_len) - dist
                nxt = min(seg, pos + step)
                if on:
                    a = (x0 + (x1 - x0) * (pos / seg), y0 + (y1 - y0) * (pos / seg))
                    b = (x0 + (x1 - x0) * (nxt / seg), y0 + (y1 - y0) * (nxt / seg))
                    draw.line([a, b], fill=color, width=w)
                dist += nxt - pos
                pos = nxt
                if dist >= (dash_len if on else gap_len) - 1e-3:
                    dist = 0.0
                    on = not on

    if arrow and len(pts) >= 2:
        p_end = pts[-1]
        p_prev = pts[-2]
        ang = math.atan2(p_end[1] - p_prev[1], p_end[0] - p_prev[0])
        a1 = (
            p_end[0] - arrow_size * math.cos(ang - 0.50),
            p_end[1] - arrow_size * math.sin(ang - 0.50),
        )
        a2 = (
            p_end[0] - arrow_size * math.cos(ang + 0.50),
            p_end[1] - arrow_size * math.sin(ang + 0.50),
        )
        draw.polygon([(S(p_end[0]), S(p_end[1])), (S(a1[0]), S(a1[1])), (S(a2[0]), S(a2[1]))], fill=color)


def draw_packet(
    canvas: Image.Image,
    pts: Sequence[tuple[float, float]],
    u: float,
    color: tuple = CYAN,
    radius: float = 4.6,
) -> None:
    """Draw a glowing moving dot with subtle trailing dots along a connector."""
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for k, alpha, scale in [(2, 55, 0.55), (1, 115, 0.78), (0, 255, 1.0)]:
        uk = u - k * 0.055
        if uk < 0.0 or uk > 1.0:
            continue
        x, y = sample_polyline(pts, uk)
        r = radius * scale
        if k == 0:
            gr = r * 2.2
            od.ellipse(S_box((x - gr, y - gr, x + gr, y + gr)), fill=(color[0], color[1], color[2], 70))
            od.ellipse(S_box((x - r, y - r, x + r, y + r)), fill=(255, 255, 255, 245))
            od.ellipse(S_box((x - r * 0.85, y - r * 0.85, x + r * 0.85, y + r * 0.85)), fill=(color[0], color[1], color[2], 255))
        else:
            od.ellipse(S_box((x - r, y - r, x + r, y + r)), fill=(color[0], color[1], color[2], alpha))
    canvas.alpha_composite(overlay)


# ---------------------------------------------------------------------------
# GIF export & palette optimization
# ---------------------------------------------------------------------------

def downsample(img: Image.Image, out_w: int, out_h: int) -> Image.Image:
    return img.convert("RGB").resize((out_w, out_h), Image.Resampling.LANCZOS)


def save_optimized_gif(
    frames: Iterable[Image.Image],
    output_path: str | Path,
    durations_ms: list[int] | int,
    max_colors: int = 96,
) -> dict:
    """Quantize all RGB frames against a shared adaptive palette and use
    disposal=1 (keep-previous) so GIF LZW stores only changed pixels, giving
    sharp flat UI animation at a fraction of the file size."""
    frame_list = [f.convert("RGB") for f in frames]
    if not frame_list:
        raise ValueError("No frames provided to save_optimized_gif")

    # Build representative contact strip from ~12 evenly spaced frames
    sample_count = min(12, len(frame_list))
    idxs = sorted({int(round(i * (len(frame_list) - 1) / max(1, sample_count - 1))) for i in range(sample_count)})
    w, h = frame_list[0].size
    strip_h = h // 2
    strip_w = w // 2
    strip = Image.new("RGB", (strip_w, strip_h * len(idxs)))
    for row, idx in enumerate(idxs):
        strip.paste(frame_list[idx].resize((strip_w, strip_h), Image.Resampling.BILINEAR), (0, row * strip_h))

    palette_img = strip.quantize(colors=max_colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    quantized = [f.quantize(palette=palette_img, dither=Image.Dither.NONE) for f in frame_list]

    # Merge identical consecutive frames by accumulating durations
    dedup_frames: list[Image.Image] = []
    dedup_durations: list[int] = []
    dur_list = [durations_ms] * len(quantized) if isinstance(durations_ms, int) else list(durations_ms)
    prev_bytes = None
    for qf, dur in zip(quantized, dur_list):
        cur_bytes = qf.tobytes()
        if prev_bytes is not None and cur_bytes == prev_bytes:
            dedup_durations[-1] += dur
        else:
            dedup_frames.append(qf)
            dedup_durations.append(dur)
            prev_bytes = cur_bytes

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    dedup_frames[0].save(
        out,
        save_all=True,
        append_images=dedup_frames[1:],
        duration=dedup_durations,
        loop=0,
        optimize=True,
        disposal=1,
    )
    size_bytes = out.stat().st_size
    total_ms = sum(dedup_durations)
    return {
        "path": str(out),
        "frames": len(dedup_frames),
        "size_mb": round(size_bytes / (1024 * 1024), 2),
        "duration_s": round(total_ms / 1000.0, 2),
        "dimensions": f"{w}x{h}",
    }

