"""Renders docs/assets/conversion-demo.gif.

Animated 3-column workbench showing a realistic manuscript transforming
step-by-step:
  Left:   Source 1-column PDF/DOCX with scanline & DocumentIR bounding boxes
  Center: IR elements -> Template AST lock -> Multi-agent + CrossRef/CSL -> Fidelity Gate -> Compile
  Right:  Syntax-highlighted LaTeX code wiping cleanly into a 2-column IEEE PDF preview
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

from theme import (
    ACCENT,
    BG,
    BLUE,
    BLUE_BG,
    BORDER,
    BORDER_SOFT,
    CARD,
    CARD_ACTIVE,
    CARD_DARK,
    CYAN,
    PAPER_BG,
    PAPER_BORDER,
    PAPER_INK,
    PAPER_LINE,
    PAPER_MUTED,
    PRIMARY,
    PURPLE,
    PURPLE_BG,
    ROSE,
    SUCCESS,
    SUCCESS_BG,
    SYN_CMD,
    SYN_CMT,
    SYN_KEY,
    SYN_STR,
    SYN_SYM,
    SYN_TXT,
    TEXT,
    TEXT_MUTED,
    TEXT_SEC,
    WARNING,
    WARNING_BG,
    SCALE,
    S,
    S_box,
    add_glow_rect,
    clamp,
    downsample,
    draw_check_circle,
    draw_lock_icon,
    draw_shield_icon,
    draw_text_centered,
    ease_in_out,
    ease_out_cubic,
    font,
    lerp,
    lerp_color,
    make_background,
    pill,
    pulse,
    rounded_card,
    save_optimized_gif,
)

WIDTH = 1200
HEIGHT = 660
FPS = 10
TOTAL_DURATION = 14.0

# 3-column panel coordinates
LEFT_PANEL = (28, 92, 366, 578)
MID_PANEL = (388, 92, 712, 578)
RIGHT_PANEL = (734, 92, 1172, 578)

# Mock source paper sheet inside LEFT_PANEL
SRC_PAPER = (46, 138, 348, 558)

# Right editor / PDF viewport inside RIGHT_PANEL
VIEW_BOX = (750, 140, 1156, 558)

STEP_LABELS = [
    ("1", "Upload", 0.0, 2.0),
    ("2", "IR Extract", 2.0, 4.5),
    ("3", "AST Lock", 4.5, 6.7),
    ("4", "LaTeX Gen", 6.7, 9.6),
    ("5", "PDF Verify", 9.6, 14.0),
]

# Pre-tokenized LaTeX lines: list of list of (text, color)
LATEX_LINES: list[tuple[bool, list[tuple[str, tuple]]]] = [
    (True, [("% LOCKED: Template AST Skeleton", SYN_CMT)]),
    (True, [("\\documentclass", SYN_CMD), ("[conference]", SYN_KEY), ("{IEEEtran}", SYN_SYM)]),
    (True, [("\\usepackage", SYN_CMD), ("{amsmath,graphicx,booktabs}", SYN_KEY)]),
    (True, [("\\begin", SYN_CMD), ("{document}", SYN_KEY)]),
    (False, []),
    (False, [("\\title", SYN_CMD), ("{Neural Spike Decoding via", SYN_STR)]),
    (False, [("  Sparse Attention}", SYN_STR)]),
    (False, [("\\author", SYN_CMD), ("{\\IEEEauthorblockN{", SYN_KEY), ("A. Verma", SYN_TXT), ("}", SYN_KEY)]),
    (False, [("  \\and \\IEEEauthorblockN{", SYN_KEY), ("R. Chen", SYN_TXT), ("}}", SYN_KEY)]),
    (False, [("\\maketitle", SYN_CMD)]),
    (False, []),
    (False, [("\\begin", SYN_CMD), ("{abstract}", SYN_KEY), (" We introduce...", SYN_TXT)]),
    (False, [("\\section", SYN_CMD), ("{Introduction}", SYN_STR)]),
    (False, [("Sparse attention reduces latency...", SYN_TXT)]),
    (False, [("\\begin", SYN_CMD), ("{equation}", SYN_KEY)]),
    (False, [("  y = \\mathrm{softmax}(QK^\\top/\\sqrt{d})\\,V", SYN_SYM)]),
    (False, [("\\end", SYN_CMD), ("{equation}", SYN_KEY)]),
    (False, [("\\begin", SYN_CMD), ("{figure}", SYN_KEY), ("[htbp] \\centering", SYN_TXT)]),
    (False, [("  \\includegraphics", SYN_CMD), ("{fig1_curve.png}", SYN_STR)]),
    (False, [("\\end", SYN_CMD), ("{figure}", SYN_KEY)]),
    (False, [("\\begin", SYN_CMD), ("{table}", SYN_KEY), ("[htbp] \\toprule", SYN_TXT)]),
    (False, [("  Ours & ", SYN_TXT), ("94.8\\%", SYN_STR), (" & 0.94 \\\\ \\bottomrule", SYN_TXT)]),
    (False, [("\\end", SYN_CMD), ("{table}", SYN_KEY)]),
    (False, [("\\bibitem", SYN_CMD), ("{ref1}", SYN_KEY), (" J. Smith, ", SYN_TXT), ("Nat. Neurosci.", SYN_STR)]),
    (True, [("\\end", SYN_CMD), ("{document}", SYN_KEY)]),
]


def _active_step(t: float) -> int:
    for i, (_, _, s, e) in enumerate(STEP_LABELS):
        if s <= t < e:
            return i
    return len(STEP_LABELS) - 1


def _draw_header(draw: ImageDraw.ImageDraw, t: float) -> None:
    draw.text((S(28), S(20)), "AutoLaTeX", font=font(23, "bold"), fill=TEXT)
    draw.text((S(160), S(24)), "—  Manuscript-to-LaTeX Conversion", font=font(17.5, "medium"), fill=ACCENT)
    draw.text(
        (S(28), S(52)),
        "Live Transformation Walkthrough:  Raw .docx / .pdf  ›  DocumentIR  ›  TemplateAST  ›  Compiled IEEE PDF",
        font=font(11.3, "regular"),
        fill=TEXT_SEC,
    )

    # Top-right 5-step progress stepper
    idx = _active_step(t)
    sx = 708
    for i, (num, label, *_) in enumerate(STEP_LABELS):
        done = i < idx
        curr = i == idx
        bg = SUCCESS_BG if done else (BLUE_BG if curr else CARD_DARK)
        border = SUCCESS if done else (CYAN if curr else BORDER)
        fg = (110, 231, 183) if done else (TEXT if curr else TEXT_MUTED)
        if i > 0:
            line_col = SUCCESS if done else (ACCENT if curr else BORDER)
            draw.line([(S(sx - 12), S(38)), (S(sx), S(38))], fill=line_col, width=S(2))
        b = pill(draw, sx, 25, f"{num} {label}", font(9.7, "semibold"), bg=bg, fg=fg, border=border, pad_x=8, pad_y=4)
        sx = b[2] + 12

    draw.line([(S(28), S(80)), (S(1172), S(80))], fill=BORDER, width=S(1.4))
    prog = clamp(t / TOTAL_DURATION)
    draw.line([(S(28), S(80)), (S(28 + 1144 * prog), S(80))], fill=ACCENT, width=S(2.2))


def _draw_mini_curve(
    draw: ImageDraw.ImageDraw,
    box: tuple[float, float, float, float],
    dark: bool = False,
) -> None:
    x0, y0, x1, y1 = box
    bg = (241, 245, 249) if not dark else CARD_DARK
    axis = (100, 116, 139)
    draw.rounded_rectangle(S_box(box), radius=S(3), fill=bg, outline=PAPER_BORDER, width=S(1))
    # Axes
    px0, py0, px1, py1 = x0 + 12, y0 + 8, x1 - 8, y1 - 10
    draw.line([(S(px0), S(py0)), (S(px0), S(py1)), (S(px1), S(py1))], fill=axis, width=S(1.1))
    # Two clean curves (baseline vs proposed)
    pts_a, pts_b = [], []
    for k in range(22):
        u = k / 21
        x = lerp(px0 + 2, px1 - 2, u)
        ya = lerp(py1 - 4, py0 + 18, 1 - math.exp(-3.0 * u))
        yb = lerp(py1 - 3, py0 + 5, 1 - math.exp(-4.2 * u))
        pts_a.append((S(x), S(ya)))
        pts_b.append((S(x), S(yb)))
    draw.line(pts_a, fill=(148, 163, 184), width=max(1, S(1.4)))
    draw.line(pts_b, fill=PRIMARY, width=max(2, S(2.0)))


def _draw_source_panel(canvas: Image.Image, draw: ImageDraw.ImageDraw, t: float) -> None:
    rounded_card(draw, LEFT_PANEL, radius=11, fill=CARD, outline=BORDER, width=1.4)
    draw.text((S(46), S(105)), "SOURCE MANUSCRIPT", font=font(10.5, "bold"), fill=TEXT_SEC)
    pill(draw, 250, 102, "paper.docx", font(9.2, "semibold", mono=True), bg=BLUE_BG, fg=ACCENT, border=BLUE, pad_x=7, pad_y=2)

    # White paper background
    rounded_card(draw, SRC_PAPER, radius=5, fill=PAPER_BG, outline=PAPER_BORDER, width=1.2)
    px0, py0, px1, py1 = SRC_PAPER

    # Title block
    b_title = (px0 + 14, py0 + 14, px1 - 14, py0 + 52)
    draw.text((S(b_title[0] + 4), S(b_title[1] + 2)), "Neural Spike Decoding via", font=font(12.8, "bold"), fill=PAPER_INK)
    draw.text((S(b_title[0] + 4), S(b_title[1] + 18)), "Sparse Attention Networks", font=font(12.8, "bold"), fill=PAPER_INK)

    # Authors block
    b_auth = (px0 + 14, py0 + 58, px1 - 14, py0 + 82)
    draw.text((S(b_auth[0] + 4), S(b_auth[1] + 4)), "A. Verma¹, R. Chen², M. Silva¹  ·  MIT / INCF Lab", font=font(8.8, "medium"), fill=PAPER_MUTED)

    # Section 1 + mock lines
    b_sec = (px0 + 14, py0 + 90, px1 - 14, py0 + 150)
    draw.text((S(b_sec[0] + 4), S(b_sec[1] + 2)), "1. Introduction", font=font(10.2, "bold"), fill=PAPER_INK)
    for i, w in enumerate([0.92, 0.88, 0.94, 0.62]):
        ly = b_sec[1] + 20 + i * 9.5
        draw.rounded_rectangle(
            S_box((b_sec[0] + 4, ly, b_sec[0] + 4 + (b_sec[2] - b_sec[0] - 12) * w, ly + 4.2)),
            radius=S(2), fill=PAPER_LINE,
        )

    # Equation block
    b_eq = (px0 + 14, py0 + 160, px1 - 14, py0 + 196)
    draw.rounded_rectangle(S_box(b_eq), radius=S(3), fill=(241, 245, 249), outline=(226, 232, 240), width=S(1))
    draw_text_centered(draw, (b_eq[0] + b_eq[2]) / 2 - 12, (b_eq[1] + b_eq[3]) / 2, "y = softmax(QKᵀ / √d) · V", font(10.2, "medium", mono=True), PAPER_INK)
    draw.text((S(b_eq[2] - 24), S(b_eq[1] + 11)), "(1)", font=font(8.8, "regular"), fill=PAPER_MUTED)

    # Figure block
    b_fig = (px0 + 14, py0 + 206, px1 - 14, py0 + 286)
    _draw_mini_curve(draw, (b_fig[0] + 6, b_fig[1] + 4, b_fig[2] - 6, b_fig[3] - 18))
    draw.text((S(b_fig[0] + 8), S(b_fig[3] - 14)), "Fig. 1. Decoding accuracy across training epochs.", font=font(7.8, "regular"), fill=PAPER_MUTED)

    # Table block
    b_tab = (px0 + 14, py0 + 296, px1 - 14, py0 + 356)
    draw.text((S(b_tab[0] + 4), S(b_tab[1] + 2)), "Table 1. Benchmark Comparison", font=font(8.2, "bold"), fill=PAPER_INK)
    rows = [("Model", "Acc", "F1"), ("Baseline", "89.2%", "0.88"), ("Ours", "94.8%", "0.94")]
    for r_idx, row in enumerate(rows):
        ry = b_tab[1] + 16 + r_idx * 13
        draw.line([(S(b_tab[0] + 4), S(ry)), (S(b_tab[2] - 4), S(ry))], fill=(148, 163, 184) if r_idx in (0, 1) else (226, 232, 240), width=S(1))
        col = PAPER_INK if r_idx in (0, 2) else PAPER_MUTED
        fnt_r = font(7.9, "bold" if r_idx == 0 else "regular")
        draw.text((S(b_tab[0] + 10), S(ry + 2)), row[0], font=fnt_r, fill=col)
        draw.text((S(b_tab[0] + 135), S(ry + 2)), row[1], font=fnt_r, fill=col)
        draw.text((S(b_tab[0] + 215), S(ry + 2)), row[2], font=fnt_r, fill=col)
    draw.line([(S(b_tab[0] + 4), S(b_tab[1] + 55)), (S(b_tab[2] - 4), S(b_tab[1] + 55))], fill=(148, 163, 184), width=S(1))

    # References block
    b_ref = (px0 + 14, py0 + 366, px1 - 14, py0 + 408)
    draw.text((S(b_ref[0] + 4), S(b_ref[1] + 2)), "References", font=font(9.2, "bold"), fill=PAPER_INK)
    draw.text((S(b_ref[0] + 4), S(b_ref[1] + 16)), "[1] Smith, J. et al. (2024) doi:10.1038/s41593...", font=font(7.6, "regular"), fill=PAPER_MUTED)
    draw.text((S(b_ref[0] + 4), S(b_ref[1] + 28)), "[2] Patel, K. (2023) Neural Comput. 35(4)", font=font(7.6, "regular"), fill=PAPER_MUTED)

    # Step 1: Animated scanline sweep
    if 0.2 <= t <= 2.1:
        u = clamp((t - 0.2) / 1.8)
        sy = lerp(py0 + 6, py1 - 6, ease_in_out(u))
        scan = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(scan)
        sd.rectangle(S_box((px0 + 2, max(py0, sy - 22), px1 - 2, sy)), fill=(47, 128, 195, 42))
        sd.line([(S(px0), S(sy)), (S(px1), S(sy))], fill=(56, 189, 248, 235), width=S(2.5))
        canvas.alpha_composite(scan)

    # Step 2+: DocumentIR bounding boxes snap in around each extracted element
    if t >= 2.0:
        overlays = [
            (b_title, "TITLE", ACCENT, 2.00),
            (b_auth, "AUTHORS", BLUE, 2.22),
            (b_sec, "SEC", PURPLE, 2.44),
            (b_eq, "EQ", WARNING, 2.66),
            (b_fig, "FIG", ROSE, 2.88),
            (b_tab, "TAB", SUCCESS, 3.10),
            (b_ref, "REF", CYAN, 3.32),
        ]
        dim = 0.45 if t >= 6.8 else 0.92
        ov = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        for box, tag, col, start in overlays:
            a = clamp((t - start) / 0.22) * dim
            if a <= 0.02:
                continue
            od.rounded_rectangle(
                S_box(box), radius=S(3),
                fill=(col[0], col[1], col[2], int(26 * a)),
                outline=(col[0], col[1], col[2], int(235 * a)),
                width=max(1, S(1.6)),
            )
            tag_fnt = font(7.2, "bold")
            tbb = od.textbbox((0, 0), tag, font=tag_fnt)
            tw_log = (tbb[2] - tbb[0]) / SCALE + 10
            pill(
                od, box[2] - tw_log - 4, box[1] + 2, tag, tag_fnt,
                bg=(col[0], col[1], col[2], int(235 * a)),
                fg=(255, 255, 255, int(255 * a)),
                pad_x=5, pad_y=1.2,
            )
        canvas.alpha_composite(ov)


def _draw_center_panel(canvas: Image.Image, draw: ImageDraw.ImageDraw, t: float) -> None:
    rounded_card(draw, MID_PANEL, radius=11, fill=CARD, outline=BORDER, width=1.4)
    draw.text((S(404), S(105)), "PIPELINE STAGES", font=font(10.5, "bold"), fill=TEXT_SEC)

    def subcard(box, title, active, accent):
        if active > 0.05:
            add_glow_rect(canvas, box, accent, radius=8, strength=0.22 * active, expand=4, blur=8)
        rounded_card(
            draw, box, radius=8,
            fill=lerp_color(CARD_DARK, CARD_ACTIVE, 0.55 * active),
            outline=lerp_color(BORDER, accent, active),
            width=1.3 + 0.7 * active,
        )
        draw.text((S(box[0] + 12), S(box[1] + 8)), title, font=font(10.0, "bold"), fill=lerp_color(TEXT_MUTED, TEXT, 0.4 + 0.6 * active))

    # 1. IR Extraction Card
    a1 = max(0.25 if t > 2.0 else 0.0, pulse(t, 2.0, 4.6, fade=0.25))
    c1 = (402, 134, 698, 206)
    subcard(c1, "1. Canonical DocumentIR", a1, ACCENT)
    ir_items = [("Title 1", ACCENT), ("Auth 3", BLUE), ("Sec 4", PURPLE), ("Eq 1", WARNING), ("Fig 1", ROSE), ("Tab 1", SUCCESS), ("Ref 3", CYAN)]
    ix, iy = c1[0] + 12, c1[1] + 30
    for i, (lbl, col) in enumerate(ir_items):
        lit = clamp((t - 2.1 - i * 0.18) / 0.22)
        if ix + 62 > c1[2] - 8:
            ix = c1[0] + 12
            iy += 20
        b = pill(
            draw, ix, iy, lbl, font(8.0, "semibold"),
            bg=lerp_color(CARD, BLUE_BG, lit),
            fg=lerp_color(TEXT_MUTED, TEXT, lit),
            border=lerp_color(BORDER, col, 0.25 + 0.75 * lit),
            pad_x=6, pad_y=1.8,
        )
        ix = b[2] + 5

    # 2. Template Selector + AST Lock
    a2 = max(0.25 if t > 4.5 else 0.0, pulse(t, 4.4, 6.9, fade=0.25))
    c2 = (402, 218, 698, 326)
    subcard(c2, "2. Template Selection & AST Lock", a2, PURPLE)
    tx = c2[0] + 12
    for i, name in enumerate(["IEEE", "Springer", "ACM", "Elsevier"]):
        selected = (i == 0 and t >= 4.2)
        b = pill(
            draw, tx, c2[1] + 30, name, font(8.4, "bold" if selected else "medium"),
            bg=PRIMARY if selected else CARD,
            fg=TEXT if selected else TEXT_SEC,
            border=CYAN if selected else BORDER,
            pad_x=8, pad_y=2.8,
        )
        tx = b[2] + 6
    # Locked vs Fillable preview rows
    slots = [
        ("LOCKED", "\\documentclass · preamble", PURPLE, 4.7),
        ("FILL", "{{TITLE}} · {{AUTHORS}}", WARNING, 5.0),
        ("FILL", "{{BODY}} · {{EQUATIONS}}", WARNING, 5.25),
        ("FILL", "{{REFERENCES}}", WARNING, 5.5),
    ]
    for i, (tag, txt, col, st) in enumerate(slots):
        lit = clamp((t - st) / 0.25)
        ry = c2[1] + 58 + i * 11.8
        draw.text((S(c2[0] + 14), S(ry)), tag, font=font(7.6, "bold"), fill=lerp_color(TEXT_MUTED, col, lit))
        draw.text((S(c2[0] + 60), S(ry)), txt, font=font(7.8, "regular", mono=True), fill=lerp_color(TEXT_MUTED, TEXT_SEC, lit))

    # 3. Formatting Agents + CrossRef
    a3 = max(0.25 if t > 6.7 else 0.0, pulse(t, 6.6, 9.7, fade=0.25))
    c3 = (402, 338, 698, 424)
    subcard(c3, "3. Hybrid Agents + CrossRef / CSL", a3, CYAN)
    agent_rows = [
        ("AuthorAgent", "IEEE blocks", 6.85),
        ("EquationAgent", "LaTeX math", 7.30),
        ("TableAgent", "booktabs rows", 7.75),
        ("CrossRef + CSL", "DOI verified", 8.20),
    ]
    for i, (ag, desc, st) in enumerate(agent_rows):
        lit = clamp((t - st) / 0.25)
        col_i = i % 2
        row_i = i // 2
        ax = c3[0] + 12 + col_i * 142
        ay = c3[1] + 31 + row_i * 26
        rounded_card(draw, (ax, ay, ax + 134, ay + 21), radius=5, fill=CARD, outline=lerp_color(BORDER, SUCCESS, lit), width=1.1)
        if lit > 0.6:
            draw_check_circle(draw, ax + 11, ay + 10.5, 5.5, bg=SUCCESS, fg=BG)
        draw.text((S(ax + 21), S(ay + 4)), ag, font=font(8.0, "semibold"), fill=lerp_color(TEXT_MUTED, TEXT, lit))

    # 4. Content-Fidelity Gate
    a4 = max(0.25 if t > 9.5 else 0.0, pulse(t, 9.3, 12.2, fade=0.25))
    c4 = (402, 436, 698, 506)
    subcard(c4, "4. Content-Fidelity Gate", a4, SUCCESS)
    fp = clamp((t - 9.3) / 1.0)
    draw_shield_icon(draw, c4[2] - 22, c4[1] + 18, 17, color=lerp_color(BORDER, SUCCESS, fp))
    draw.text((S(c4[0] + 12), S(c4[1] + 29)), f"Matched: {int(round(fp * 100))}%", font=font(9.2, "bold"), fill=lerp_color(TEXT_SEC, (110, 231, 183), fp))
    pb = (c4[0] + 98, c4[1] + 33, c4[2] - 12, c4[1] + 40)
    draw.rounded_rectangle(S_box(pb), radius=S(3.5), fill=CARD)
    if fp > 0.02:
        draw.rounded_rectangle(S_box((pb[0], pb[1], pb[0] + (pb[2] - pb[0]) * fp, pb[3])), radius=S(3.5), fill=SUCCESS)
    for i, lbl in enumerate(["Sec 4/4", "Fig 1/1", "Tab 1/1", "Eq 1/1", "Ref 3/3"]):
        lit = clamp((t - 9.45 - i * 0.14) / 0.2)
        pill(
            draw, c4[0] + 12 + i * 56, c4[1] + 47, lbl, font(7.3, "bold"),
            bg=lerp_color(CARD, SUCCESS_BG, lit),
            fg=lerp_color(TEXT_MUTED, (110, 231, 183), lit),
            border=lerp_color(BORDER, SUCCESS, lit * 0.8),
            pad_x=5, pad_y=1.8,
        )

    # 5. Compiler Status
    a5 = max(0.3 if t > 11.4 else 0.0, pulse(t, 10.4, 14.0, fade=0.25))
    c5 = (402, 518, 698, 566)
    subcard(c5, "5. Compile: tectonic / latexmk", a5, ACCENT if t < 11.4 else SUCCESS)
    cp = clamp((t - 10.2) / 1.15)
    cpb = (c5[0] + 12, c5[1] + 30, c5[2] - 88, c5[1] + 38)
    draw.rounded_rectangle(S_box(cpb), radius=S(4), fill=CARD)
    if cp > 0.02:
        draw.rounded_rectangle(S_box((cpb[0], cpb[1], cpb[0] + (cpb[2] - cpb[0]) * cp, cpb[3])), radius=S(4), fill=SUCCESS if cp >= 0.99 else CYAN)
    status_txt = "PDF ready" if cp >= 0.99 else (f"{int(cp * 100)}%" if cp > 0 else "waiting")
    draw.text((S(c5[2] - 78), S(c5[1] + 27)), status_txt, font=font(8.8, "bold"), fill=(110, 231, 183) if cp >= 0.99 else TEXT_MUTED)


def _render_latex_view(draw: ImageDraw.ImageDraw, t: float) -> None:
    vx0, vy0, vx1, vy1 = VIEW_BOX
    rounded_card(draw, VIEW_BOX, radius=6, fill=(13, 19, 33), outline=BORDER_SOFT, width=1.1)

    # Line gutter
    draw.rectangle(S_box((vx0 + 2, vy0 + 2, vx0 + 34, vy1 - 2)), fill=(17, 25, 42))

    # Determine how many lines are visible
    if t < 4.5:
        # Ghost waiting skeleton
        draw.text((S(vx0 + 48), S(vy0 + 18)), "% Waiting for DocumentIR & template lock...", font=font(10.0, "regular", mono=True), fill=TEXT_MUTED)
        draw.text((S(vx0 + 48), S(vy0 + 42)), "\\documentclass[conference]{IEEEtran}", font=font(10.0, "regular", mono=True), fill=(55, 72, 98))
        return

    # Lines 0..3 (locked preamble) appear in Step 3
    if t < 6.7:
        visible_lines = 4
        show_slots = True
    else:
        prog = ease_out_cubic(clamp((t - 6.7) / 2.6))
        visible_lines = max(4, int(round(4 + prog * (len(LATEX_LINES) - 4))))
        show_slots = False

    # Soft purple tint behind locked preamble lines
    if visible_lines >= 4:
        draw.rounded_rectangle(
            S_box((vx0 + 36, vy0 + 10, vx1 - 8, vy0 + 74)),
            radius=S(4), fill=(36, 26, 62),
        )
        pill(draw, vx1 - 68, vy0 + 16, "LOCKED", font(7.2, "bold"), bg=PURPLE_BG, fg=(216, 180, 254), border=PURPLE, pad_x=5, pad_y=1.5)

    line_h = 15.2
    for i in range(min(visible_lines, len(LATEX_LINES))):
        ly = vy0 + 14 + i * line_h
        if ly + line_h > vy1 - 10:
            break
        draw.text((S(vx0 + 10), S(ly)), f"{i + 1:2d}", font=font(8.8, "regular", mono=True), fill=TEXT_MUTED)
        is_locked, tokens = LATEX_LINES[i]
        cx = vx0 + 42
        for txt, col in tokens:
            draw.text((S(cx), S(ly)), txt, font=font(9.2, "regular", mono=True), fill=col)
            bb = draw.textbbox((0, 0), txt, font=font(9.2, "regular", mono=True))
            cx += (bb[2] - bb[0]) / SCALE

    if show_slots:
        sy = vy0 + 92
        for tag in ["{{TITLE}}", "{{AUTHORS}}", "{{ABSTRACT}}", "{{BODY}}", "{{REFERENCES}}"]:
            pill(draw, vx0 + 46, sy, f"FILLABLE SLOT  ·  {tag}", font(8.8, "semibold", mono=True), bg=WARNING_BG, fg=(253, 224, 71), border=WARNING, pad_x=10, pad_y=5)
            sy += 34


def _render_pdf_view(draw: ImageDraw.ImageDraw) -> None:
    vx0, vy0, vx1, vy1 = VIEW_BOX
    rounded_card(draw, VIEW_BOX, radius=6, fill=PAPER_BG, outline=PAPER_BORDER, width=1.2)

    # Top IEEE-style centered title & author block
    draw_text_centered(draw, (vx0 + vx1) / 2, vy0 + 24, "Neural Spike Decoding via Sparse", font(13.2, "bold"), PAPER_INK)
    draw_text_centered(draw, (vx0 + vx1) / 2, vy0 + 40, "Attention Networks", font(13.2, "bold"), PAPER_INK)
    draw.line([(S(vx0 + 36), S(vy0 + 52)), (S(vx1 - 36), S(vy0 + 52))], fill=(226, 232, 240), width=S(1))

    # 3 compact IEEE author columns
    for i, (nm, org) in enumerate([("A. Verma", "INCF Lab"), ("R. Chen", "Brain Tech"), ("M. Silva", "INCF Lab")]):
        ax = vx0 + 76 + i * 126
        draw_text_centered(draw, ax, vy0 + 64, nm, font(8.5, "bold"), PAPER_INK)
        draw_text_centered(draw, ax, vy0 + 75, org, font(7.2, "regular"), PAPER_MUTED)

    # Column divider hint (two-column IEEE layout)
    mid_x = (vx0 + vx1) / 2
    col1_x0, col1_x1 = vx0 + 16, mid_x - 9
    col2_x0, col2_x1 = mid_x + 9, vx1 - 16

    # ---- Left Column ----
    draw.text((S(col1_x0), S(vy0 + 94)), "Abstract—We introduce a sparse", font=font(7.4, "bold"), fill=PAPER_INK)
    for i, w in enumerate([0.96, 0.92, 0.78]):
        ly = vy0 + 107 + i * 8.2
        draw.rounded_rectangle(S_box((col1_x0, ly, col1_x0 + (col1_x1 - col1_x0) * w, ly + 3.4)), radius=S(1.5), fill=PAPER_LINE)

    draw.text((S(col1_x0 + 28), S(vy0 + 140)), "I. INTRODUCTION", font=font(8.2, "bold"), fill=PAPER_INK)
    for i, w in enumerate([0.97, 0.93, 0.96, 0.88, 0.95, 0.65]):
        ly = vy0 + 154 + i * 8.2
        draw.rounded_rectangle(S_box((col1_x0, ly, col1_x0 + (col1_x1 - col1_x0) * w, ly + 3.4)), radius=S(1.5), fill=PAPER_LINE)

    # Equation (1)
    eq_b = (col1_x0, vy0 + 210, col1_x1, vy0 + 244)
    draw.rounded_rectangle(S_box(eq_b), radius=S(2), fill=(244, 247, 251))
    draw_text_centered(draw, (eq_b[0] + eq_b[2]) / 2 - 8, (eq_b[1] + eq_b[3]) / 2, "y = softmax(QKᵀ/√d)V", font(8.1, "medium", mono=True), PAPER_INK)
    draw.text((S(col1_x1 - 18), S(vy0 + 221)), "(1)", font=font(7.6, "regular"), fill=PAPER_MUTED)

    draw.text((S(col1_x0 + 36), S(vy0 + 256)), "II. METHOD", font=font(8.2, "bold"), fill=PAPER_INK)
    for i, w in enumerate([0.95, 0.91, 0.96, 0.84, 0.92, 0.72, 0.94, 0.88, 0.62]):
        ly = vy0 + 270 + i * 8.2
        draw.rounded_rectangle(S_box((col1_x0, ly, col1_x0 + (col1_x1 - col1_x0) * w, ly + 3.4)), radius=S(1.5), fill=PAPER_LINE)

    # ---- Right Column ----
    # Mini Figure 1
    _draw_mini_curve(draw, (col2_x0, vy0 + 96, col2_x1, vy0 + 168))
    draw.text((S(col2_x0 + 2), S(vy0 + 172)), "Fig. 1. Accuracy across epochs (IEEE layout).", font=font(6.8, "regular"), fill=PAPER_MUTED)

    # Booktabs TABLE I
    draw_text_centered(draw, (col2_x0 + col2_x1) / 2, vy0 + 196, "TABLE I", font(7.8, "bold"), PAPER_INK)
    draw_text_centered(draw, (col2_x0 + col2_x1) / 2, vy0 + 206, "BENCHMARK RESULTS", font(6.8, "regular"), PAPER_MUTED)
    t_rows = [("Model", "Acc", "F1"), ("Baseline", "89.2%", "0.88"), ("Ours", "94.8%", "0.94")]
    for ri, row in enumerate(t_rows):
        ry = vy0 + 216 + ri * 14
        if ri in (0, 1):
            draw.line([(S(col2_x0), S(ry)), (S(col2_x1), S(ry))], fill=PAPER_INK, width=S(1.2 if ri == 0 else 0.8))
        fnt_r = font(7.3, "bold" if ri in (0, 2) else "regular")
        col = PRIMARY if ri == 2 else PAPER_INK
        draw.text((S(col2_x0 + 4), S(ry + 3)), row[0], font=fnt_r, fill=col)
        draw.text((S(col2_x0 + 84), S(ry + 3)), row[1], font=fnt_r, fill=col)
        draw.text((S(col2_x0 + 138), S(ry + 3)), row[2], font=fnt_r, fill=col)
    draw.line([(S(col2_x0), S(vy0 + 258)), (S(col2_x1), S(vy0 + 258))], fill=PAPER_INK, width=S(1.2))

    # More body lines + references
    draw.text((S(col2_x0 + 24), S(vy0 + 272)), "III. DISCUSSION", font=font(8.2, "bold"), fill=PAPER_INK)
    for i, w in enumerate([0.96, 0.90, 0.84, 0.72]):
        ly = vy0 + 286 + i * 8.2
        draw.rounded_rectangle(S_box((col2_x0, ly, col2_x0 + (col2_x1 - col2_x0) * w, ly + 3.4)), radius=S(1.5), fill=PAPER_LINE)

    draw.text((S(col2_x0 + 28), S(vy0 + 328)), "REFERENCES", font=font(7.8, "bold"), fill=PAPER_INK)
    draw.text((S(col2_x0), S(vy0 + 342)), "[1] J. Smith et al., \"Sparse decoding,\"", font=font(6.6, "regular"), fill=PAPER_MUTED)
    draw.text((S(col2_x0 + 10), S(vy0 + 351)), "Nat. Neurosci., 2024. doi:10.1038/...", font=font(6.6, "regular"), fill=PAPER_MUTED)
    draw.text((S(col2_x0), S(vy0 + 363)), "[2] K. Patel, Neural Comput., 35(4), 2023.", font=font(6.6, "regular"), fill=PAPER_MUTED)

    # Bottom page footer
    draw_text_centered(draw, (vx0 + vx1) / 2, vy1 - 12, "—  Compiled with AutoLaTeX  ·  IEEEtran  —", font(7.0, "medium"), PAPER_MUTED)


def _draw_right_panel(canvas: Image.Image, draw: ImageDraw.ImageDraw, t: float) -> None:
    pdf_mode = t >= 10.75
    if pdf_mode:
        add_glow_rect(canvas, RIGHT_PANEL, SUCCESS, radius=11, strength=0.22 * clamp((t - 10.75) / 0.5), expand=6, blur=10)
    rounded_card(
        draw, RIGHT_PANEL, radius=11, fill=CARD,
        outline=lerp_color(BORDER, SUCCESS, clamp((t - 11.2) / 0.45)),
        width=1.4 + 0.8 * clamp((t - 11.2) / 0.45),
    )

    # Top tabs: main.tex | preview.pdf
    tex_active = not pdf_mode
    pill(
        draw, 750, 102, "main.tex", font(9.4, "semibold", mono=True),
        bg=BLUE_BG if tex_active else CARD_DARK,
        fg=ACCENT if tex_active else TEXT_MUTED,
        border=BLUE if tex_active else BORDER,
        pad_x=10, pad_y=3,
    )
    pill(
        draw, 840, 102, "preview.pdf", font(9.4, "semibold", mono=True),
        bg=SUCCESS_BG if pdf_mode else CARD_DARK,
        fg=(110, 231, 183) if pdf_mode else TEXT_MUTED,
        border=SUCCESS if pdf_mode else BORDER,
        pad_x=10, pad_y=3,
    )
    if t >= 11.3:
        pill(
            draw, 1054, 102, "Verified 100%", font(9.0, "bold"),
            bg=SUCCESS_BG, fg=(110, 231, 183), border=SUCCESS, pad_x=9, pad_y=3,
        )

    # Transition wipe from LaTeX -> compiled PDF on [10.6, 11.35]
    if t < 10.6:
        _render_latex_view(draw, t)
    elif t >= 11.35:
        _render_pdf_view(draw)
    else:
        wipe = ease_in_out((t - 10.6) / 0.75)
        tex_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        _render_latex_view(ImageDraw.Draw(tex_layer), t)
        pdf_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        _render_pdf_view(ImageDraw.Draw(pdf_layer))

        split_x = S(lerp(VIEW_BOX[0], VIEW_BOX[2], wipe))
        canvas.alpha_composite(tex_layer)
        crop = pdf_layer.crop((S(VIEW_BOX[0]), S(VIEW_BOX[1]), max(S(VIEW_BOX[0]) + 1, split_x), S(VIEW_BOX[3])))
        canvas.alpha_composite(crop, (S(VIEW_BOX[0]), S(VIEW_BOX[1])))
        draw.line([(split_x, S(VIEW_BOX[1])), (split_x, S(VIEW_BOX[3]))], fill=SUCCESS, width=S(2.5))


def _draw_footer(draw: ImageDraw.ImageDraw, t: float) -> None:
    rounded_card(draw, (28, 594, 1172, 642), radius=10, fill=CARD_DARK, outline=BORDER, width=1.2)
    idx = _active_step(t)
    msgs = [
        ("Uploading", "Parsing .docx/.pdf structure, embedded figures, tables, equations, and references..."),
        ("DocumentIR", "Detecting layout bounding boxes and preserving source heading hierarchy..."),
        ("Template AST", "Locking IEEEtran class & preamble; exposing safe fillable content slots..."),
        ("Assembling", "Multi-agent formatting + CrossRef DOI lookup + CSL bibliography styling..."),
        ("Complete", "Content-fidelity verified (100%) — compiled cleanly with tectonic / latexmk."),
    ]
    tag, msg = msgs[idx]
    pill(
        draw, 92, 618, tag, font(10.0, "bold"),
        bg=SUCCESS_BG if idx == 4 and t >= 11.3 else BLUE_BG,
        fg=(110, 231, 183) if idx == 4 and t >= 11.3 else CYAN,
        border=SUCCESS if idx == 4 and t >= 11.3 else BLUE,
        pad_x=10, pad_y=3.5, center_x=True, center_y=True,
    )
    draw.text((S(156), S(610)), msg, font=font(11.4, "medium"), fill=TEXT)

    # Export badges light up in final hold
    ex_x = 918
    for i, (fmt, col) in enumerate([("PDF", ROSE), ("TEX", ACCENT), ("ZIP", PURPLE), ("BIB", WARNING)]):
        lit = clamp((t - 11.45 - i * 0.14) / 0.25)
        b = pill(
            draw, ex_x, 618, fmt, font(9.8, "bold"),
            bg=lerp_color(CARD, col, 0.24 * lit),
            fg=lerp_color(TEXT_MUTED, TEXT, lit),
            border=lerp_color(BORDER, col, 0.3 + 0.7 * lit),
            pad_x=11, pad_y=4.5, center_y=True,
        )
        ex_x = b[2] + 8


def render_frame(bg: Image.Image, t: float) -> Image.Image:
    canvas = bg.copy()
    draw = ImageDraw.Draw(canvas)

    _draw_header(draw, t)
    _draw_source_panel(canvas, draw, t)
    _draw_center_panel(canvas, draw, t)
    _draw_right_panel(canvas, draw, t)
    _draw_footer(draw, t)

    # Small directional chevrons between panels
    for x in (377, 723):
        c = lerp_color(BORDER, CYAN, pulse(t, 2.0, 11.4, fade=0.3))
        draw.line([(S(x - 4), S(325)), (S(x + 4), S(335)), (S(x - 4), S(345))], fill=c, width=S(2.2), joint="curve")

    return downsample(canvas, WIDTH, HEIGHT)


def build_conversion_gif(out_dir: str | Path = "docs/assets") -> dict:
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    bg = make_background(WIDTH, HEIGHT)

    total_frames = int(round(TOTAL_DURATION * FPS))
    frames: list[Image.Image] = []
    durations: list[int] = []
    base_ms = int(round(1000 / FPS))

    for i in range(total_frames):
        t = i / FPS
        frames.append(render_frame(bg, t))
        durations.append(base_ms + (380 if i == total_frames - 1 else 0))

    gif_path = out_path / "conversion-demo.gif"
    return save_optimized_gif(frames, gif_path, durations_ms=durations, max_colors=128)


if __name__ == "__main__":
    result = build_conversion_gif()
    print("Conversion GIF built:", result)

