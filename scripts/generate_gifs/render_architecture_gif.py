"""Renders docs/assets/architecture.gif and docs/assets/architecture-preview.png.

Showcases AutoLaTeX's end-to-end local-first architecture:
Input & Parsing -> Canonical DocumentIR -> Hierarchy & Review
  + Template AST & CrossRef/CSL
-> Hybrid Formatting Agents + LLM -> Content-Fidelity Gate -> Interactive Editor/ReAct
-> LaTeX Compiler (tectonic / latexmk) -> Export (PDF / TEX / ZIP / BIB)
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
    PRIMARY,
    PURPLE,
    PURPLE_BG,
    ROSE,
    SUCCESS,
    SUCCESS_BG,
    TEXT,
    TEXT_MUTED,
    TEXT_SEC,
    WARNING,
    WARNING_BG,
    S,
    S_box,
    add_glow_rect,
    bezier_points,
    clamp,
    downsample,
    draw_check_circle,
    draw_connector,
    draw_lock_icon,
    draw_packet,
    draw_shield_icon,
    draw_text_centered,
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
TOTAL_DURATION = 12.0  # seconds

# Card boxes in logical coordinates (1200x660)
B_PARSE = (36, 114, 286, 246)
B_IR = (332, 114, 582, 246)
B_REVIEW = (628, 114, 878, 246)
B_AST = (924, 114, 1164, 173)
B_CSL = (924, 187, 1164, 246)

B_GEN = (36, 308, 386, 442)
B_FID = (432, 308, 782, 442)
B_EDIT = (828, 308, 1164, 442)

B_COMP = (116, 496, 622, 582)
B_EXP = (676, 496, 1084, 582)

# Connector paths
C_1_2 = [(286, 180), (332, 180)]
C_2_3 = [(582, 180), (628, 180)]
C_3_4 = bezier_points((753, 246), (753, 276), (211, 260), (211, 308), steps=48)
# Supporting inputs feed cleanly along the corridor at y=271 into Hybrid Generation
C_AST_4 = bezier_points((924, 144), (894, 144), (904, 271), (360, 271), steps=36)[:-1] + bezier_points(
    (360, 271), (288, 271), (288, 286), (288, 308), steps=14
)
C_CSL_4 = bezier_points((924, 217), (900, 217), (900, 271), (360, 271), steps=28)[:-1] + bezier_points(
    (360, 271), (288, 271), (288, 286), (288, 308), steps=14
)
C_4_5 = [(386, 375), (432, 375)]
C_5_6 = [(782, 375), (828, 375)]
C_6_7 = bezier_points((996, 442), (996, 476), (369, 464), (369, 496), steps=48)
C_7_8 = [(622, 539), (676, 539)]
# Fallback dashed line under card 4 -> 5
C_FALLBACK = bezier_points((211, 442), (211, 466), (607, 466), (607, 442), steps=36)

STAGES = [
    (0.0, 1.9, "Stage 1/6", "Ingest PDF, DOCX, or scanned pages via structural parsers + OCR", "document_parser.py · docx_parser.py · ocr/"),
    (1.9, 3.6, "Stage 2/6", "Build canonical DocumentIR preserving reading order & bounding boxes", "document_ir.py · heading_hierarchy.py"),
    (3.6, 5.4, "Stage 3/6", "Lock publisher macros in TemplateAST & enrich DOIs with CrossRef + CSL", "template_ast.py · crossref_lookup.py · csl_formatter.py"),
    (5.4, 7.3, "Stage 4/6", "Route local Ollama (or OpenAI/Gemini) + 6 specialized formatting agents", "agents/ · model_router.py · template_filler.py"),
    (7.3, 9.2, "Stage 5/6", "Verify content fidelity & compile-check ReAct AI edits before diffing", "content_fidelity.py · agent_loop.py · verify.py"),
    (9.2, 11.2, "Stage 6/6", "Compile via tectonic / latexmk and export PDF, TEX, ZIP, or BIB", "compiler.py · export_service.py"),
]


def _stage_index(t: float) -> int:
    for i, (s, e, *_) in enumerate(STAGES):
        if s <= t < e:
            return i
    return len(STAGES) - 1


def _card_activity(t: float, ranges: list[tuple[float, float]]) -> float:
    return max((pulse(t, s, e, fade=0.28) for s, e in ranges), default=0.0)


def _draw_node(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    box: tuple[float, float, float, float],
    active: float,
    accent: tuple[int, int, int],
    step_tag: str,
    title: str,
    subtitle: str,
    footer: str,
    badge_right: str | None = None,
    badge_color: tuple[int, int, int] | None = None,
) -> None:
    if active > 0.02:
        add_glow_rect(canvas, box, accent, radius=12, strength=0.38 * active, expand=8, blur=12)
    fill = lerp_color(CARD, CARD_ACTIVE, active * 0.85)
    outline = lerp_color(BORDER, accent, active)
    rounded_card(draw, box, radius=11, fill=fill, outline=outline, width=1.6 + 1.0 * active)

    x0, y0, x1, y1 = box
    # Top accent bar inside card
    bar_w = (x1 - x0 - 24) * (0.28 + 0.72 * active)
    draw.rounded_rectangle(
        S_box((x0 + 12, y0 + 10, x0 + 12 + bar_w, y0 + 13.5)),
        radius=S(2),
        fill=lerp_color(BORDER, accent, 0.45 + 0.55 * active),
    )

    # Step tag & optional right badge
    tag_col = lerp_color(TEXT_MUTED, accent, 0.4 + 0.6 * active)
    draw.text((S(x0 + 14), S(y0 + 21)), step_tag, font=font(10.5, "semibold"), fill=tag_col)
    if badge_right:
        bc = badge_color or accent
        pill(
            draw,
            x1 - 12 - 36,
            y0 + 27,
            badge_right,
            font(9.5, "bold"),
            bg=lerp_color(CARD_DARK, bc, 0.25),
            fg=lerp_color(TEXT_SEC, (255, 255, 255), 0.7 + 0.3 * active),
            border=lerp_color(BORDER, bc, 0.55),
            pad_x=7,
            pad_y=2.5,
            center_x=True,
            center_y=True,
        )

    draw.text((S(x0 + 14), S(y0 + 40)), title, font=font(15.5, "bold"), fill=TEXT)
    draw.text((S(x0 + 14), S(y0 + 64)), subtitle, font=font(11.3, "regular"), fill=TEXT_SEC)
    if footer:
        draw.text((S(x0 + 14), S(y1 - 24)), footer, font=font(9.8, "regular", mono=True), fill=TEXT_MUTED)


def _draw_mini_card(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    box: tuple[float, float, float, float],
    active: float,
    accent: tuple[int, int, int],
    title: str,
    subtitle: str,
    icon: str,
) -> None:
    if active > 0.02:
        add_glow_rect(canvas, box, accent, radius=10, strength=0.35 * active, expand=6, blur=10)
    fill = lerp_color(CARD, CARD_ACTIVE, active * 0.85)
    outline = lerp_color(BORDER, accent, active)
    rounded_card(draw, box, radius=10, fill=fill, outline=outline, width=1.4 + 0.9 * active)
    x0, y0, x1, y1 = box
    cy = (y0 + y1) / 2
    if icon == "lock":
        draw_lock_icon(draw, x0 + 24, cy, 18, color=lerp_color(TEXT_MUTED, accent, 0.45 + 0.55 * active))
    else:
        draw_check_circle(draw, x0 + 24, cy, 9.5, bg=lerp_color(BORDER, accent, 0.5 + 0.5 * active), fg=BG)
    draw.text((S(x0 + 44), S(y0 + 11)), title, font=font(13.5, "bold"), fill=TEXT)
    draw.text((S(x0 + 44), S(y0 + 32)), subtitle, font=font(10.5, "regular"), fill=TEXT_SEC)


def _draw_header(draw: ImageDraw.ImageDraw, t: float) -> None:
    # Subtle top bar divider
    draw.text((S(36), S(20)), "AutoLaTeX", font=font(24, "bold"), fill=TEXT)
    draw.text((S(178), S(25)), "—  Local-First Working Architecture", font=font(18, "medium"), fill=ACCENT)
    draw.text(
        (S(36), S(54)),
        "Structure-First  ·  Content-Fidelity Checked  ·  Privacy-Preserving Manuscript-to-LaTeX Pipeline",
        font=font(11.8, "regular"),
        fill=TEXT_SEC,
    )
    # Right status pills
    pill(
        draw,
        1030,
        38,
        "Ollama Local Default",
        font(10.5, "semibold"),
        bg=SUCCESS_BG,
        fg=(110, 231, 183),
        border=(20, 120, 88),
        pad_x=10,
        pad_y=4.5,
        center_x=True,
        center_y=True,
    )
    pill(
        draw,
        1136,
        38,
        "MIT",
        font(10.5, "bold"),
        bg=BLUE_BG,
        fg=ACCENT,
        border=BLUE,
        pad_x=10,
        pad_y=4.5,
        center_x=True,
        center_y=True,
    )
    # Subtle animated progress line below header
    draw.line([(S(36), S(86)), (S(1164), S(86))], fill=BORDER, width=S(1.5))
    prog = clamp(t / TOTAL_DURATION)
    draw.line([(S(36), S(86)), (S(36 + 1128 * prog), S(86))], fill=ACCENT, width=S(2.2))


def _draw_footer(draw: ImageDraw.ImageDraw, t: float) -> None:
    rounded_card(draw, (36, 598, 1164, 644), radius=10, fill=CARD_DARK, outline=BORDER, width=1.2)
    idx = _stage_index(t)
    _, _, label, desc, modules = STAGES[idx]
    pill(
        draw,
        92,
        621,
        label,
        font(10.5, "bold"),
        bg=BLUE_BG if idx < 5 else SUCCESS_BG,
        fg=CYAN if idx < 5 else (110, 231, 183),
        border=BLUE if idx < 5 else SUCCESS,
        pad_x=10,
        pad_y=4,
        center_x=True,
        center_y=True,
    )
    draw.text((S(148), S(612)), desc, font=font(12.2, "medium"), fill=TEXT)
    mf = font(10.0, "regular", mono=True)
    mbb = draw.textbbox((0, 0), modules, font=mf)
    mw = (mbb[2] - mbb[0]) / 2.0
    draw.text((S(1148 - mw), S(614)), modules, font=mf, fill=TEXT_MUTED)


def render_frame(bg: Image.Image, t: float, all_lit: bool = False) -> Image.Image:
    canvas = bg.copy()
    draw = ImageDraw.Draw(canvas)

    # Ambient end-of-loop hold keeps everything gently lit
    hold = pulse(t, 10.9, 12.0, fade=0.35) if not all_lit else 1.0
    ambient = 0.35 * hold

    a_parse = max(ambient, _card_activity(t, [(0.0, 2.1)]))
    a_ir = max(ambient, _card_activity(t, [(1.6, 3.8)]))
    a_rev = max(ambient, _card_activity(t, [(2.8, 4.7)]))
    a_ast = max(ambient, _card_activity(t, [(3.5, 5.7)]))
    a_csl = max(ambient, _card_activity(t, [(3.9, 5.9)]))
    a_gen = max(ambient, _card_activity(t, [(5.1, 7.6)]))
    a_fid = max(ambient, _card_activity(t, [(7.0, 9.2)]))
    a_edit = max(ambient, _card_activity(t, [(7.6, 9.6)]))
    a_comp = max(ambient, _card_activity(t, [(9.0, 11.2)]))
    a_exp = max(ambient, _card_activity(t, [(10.0, 12.0)]))

    _draw_header(draw, t if not all_lit else 11.4)

    # Draw connectors behind cards
    def conn_color(a: float, active_col: tuple = ACCENT) -> tuple:
        return lerp_color(BORDER, active_col, clamp(a * 1.15))

    draw_connector(draw, C_1_2, color=conn_color(max(a_parse, a_ir)))
    draw_connector(draw, C_2_3, color=conn_color(max(a_ir, a_rev)))
    draw_connector(draw, C_3_4, color=conn_color(max(a_rev, a_gen)))
    draw_connector(draw, C_AST_4, color=conn_color(max(a_ast, a_gen), PURPLE), width=1.9)
    draw_connector(draw, C_CSL_4, color=conn_color(max(a_csl, a_gen), WARNING), width=1.9)
    draw_connector(draw, C_4_5, color=conn_color(max(a_gen, a_fid), CYAN))
    draw_connector(draw, C_5_6, color=conn_color(max(a_fid, a_edit), SUCCESS))
    draw_connector(draw, C_6_7, color=conn_color(max(a_edit, a_comp), ACCENT))
    draw_connector(draw, C_7_8, color=conn_color(max(a_comp, a_exp), SUCCESS))

    # Deterministic fallback arc
    fb_a = _card_activity(t, [(7.2, 8.8)])
    draw_connector(draw, C_FALLBACK, color=lerp_color((55, 65, 81), WARNING, fb_a), width=1.6, dashed=True)
    pill(
        draw,
        409,
        460,
        "deterministic fallback on mismatch",
        font(8.8, "medium"),
        bg=lerp_color(BG, WARNING_BG, fb_a),
        fg=lerp_color(TEXT_MUTED, (253, 224, 71), fb_a),
        border=lerp_color(BORDER_SOFT, WARNING, fb_a * 0.8),
        pad_x=7,
        pad_y=2,
        center_x=True,
        center_y=True,
    )

    # ---- Lane labels (subtle, clear of connectors) ----
    draw.text((S(38), S(95)), "LANE 1  ·  EXTRACTION & STRUCTURING", font=font(9.2, "bold"), fill=TEXT_MUTED)
    draw.text((S(926), S(95)), "TEMPLATES & METADATA", font=font(9.2, "bold"), fill=TEXT_MUTED)
    draw.text((S(38), S(290)), "LANE 2  ·  GENERATION, VERIFICATION & EDITING", font=font(9.2, "bold"), fill=TEXT_MUTED)
    draw.text((S(118), S(479)), "LANE 3  ·  COMPILATION & DELIVERABLES", font=font(9.2, "bold"), fill=TEXT_MUTED)

    # ---- Lane 1 Cards ----
    _draw_node(
        canvas, draw, B_PARSE, a_parse, CYAN,
        "STEP 1", "Input & Parsing", "PDF · DOCX · Scanned pages",
        "PyMuPDF · python-docx · OCR",
        badge_right="OCR", badge_color=BLUE,
    )
    # Mini file chips inside Parse card
    for i, (lbl, col) in enumerate([("PDF", ROSE), ("DOCX", BLUE), ("IMG", WARNING)]):
        pill(
            draw, B_PARSE[0] + 14 + i * 50, B_PARSE[1] + 87, lbl, font(8.8, "bold"),
            bg=CARD_DARK, fg=lerp_color(TEXT_SEC, col, 0.75 + 0.25 * a_parse),
            border=lerp_color(BORDER, col, 0.45 + 0.5 * a_parse), pad_x=7, pad_y=2.2,
        )

    _draw_node(
        canvas, draw, B_IR, a_ir, ACCENT,
        "STEP 2", "Canonical DocumentIR", "Reading order + bounding boxes",
        "document_ir.py · hierarchy",
    )
    for i, lbl in enumerate(["Sec", "Fig", "Tab", "Eq", "Ref"]):
        lit = clamp((t - 1.75 - i * 0.14) / 0.25) if not all_lit else 1.0
        if t > 5.0 and not all_lit:
            lit = 0.65
        pill(
            draw, B_IR[0] + 14 + i * 44, B_IR[1] + 87, lbl, font(8.8, "semibold"),
            bg=lerp_color(CARD_DARK, BLUE_BG, lit),
            fg=lerp_color(TEXT_MUTED, TEXT, lit),
            border=lerp_color(BORDER, ACCENT, lit * 0.8),
            pad_x=6.5, pad_y=2.2,
        )

    _draw_node(
        canvas, draw, B_REVIEW, a_rev, ACCENT,
        "STEP 3", "Classify & Review", "Source numbering preserved",
        "ReviewClassification UI",
        badge_right="HITL", badge_color=SUCCESS,
    )
    pill(
        draw, B_REVIEW[0] + 14, B_REVIEW[1] + 87, "Rule + AI tags", font(8.8, "semibold"),
        bg=CARD_DARK, fg=TEXT_SEC, border=BORDER, pad_x=7, pad_y=2.2,
    )
    pill(
        draw, B_REVIEW[0] + 106, B_REVIEW[1] + 87, "User Editable", font(8.8, "semibold"),
        bg=lerp_color(CARD_DARK, SUCCESS_BG, 0.4 + 0.6 * a_rev),
        fg=(110, 231, 183), border=lerp_color(BORDER, SUCCESS, 0.45 + 0.5 * a_rev),
        pad_x=7, pad_y=2.2,
    )

    _draw_mini_card(canvas, draw, B_AST, a_ast, PURPLE, "Template AST", "Locked .cls / preamble · 11+ templates", "lock")
    _draw_mini_card(canvas, draw, B_CSL, a_csl, WARNING, "CrossRef + CSL", "DOI lookup · 12 citeproc-py styles", "check")

    # ---- Lane 2 Cards ----
    _draw_node(
        canvas, draw, B_GEN, a_gen, CYAN,
        "STEP 4", "Hybrid Formatting Engine", "Ollama (local)  ·  OpenAI  ·  Gemini",
        "model_router.py · template_filler.py",
    )
    agents = ["Author", "Figure", "Table", "Eq", "Ref", "Algo"]
    ax = B_GEN[0] + 14
    for i, ag in enumerate(agents):
        lit = pulse(t, 5.3 + i * 0.22, 7.6, fade=0.2) if not all_lit else 0.9
        box_p = pill(
            draw, ax, B_GEN[1] + 88, ag, font(8.9, "semibold"),
            bg=lerp_color(CARD_DARK, BLUE_BG, lit),
            fg=lerp_color(TEXT_SEC, (224, 242, 254), lit),
            border=lerp_color(BORDER, CYAN, lit),
            pad_x=7.2, pad_y=2.5,
        )
        ax = box_p[2] + 6

    _draw_node(
        canvas, draw, B_FID, a_fid, SUCCESS,
        "STEP 5", "Content-Fidelity Gate", "Verifies no section, fig, table, or ref lost",
        "content_fidelity.py · reasoning_verifier",
    )
    draw_shield_icon(draw, B_FID[2] - 28, B_FID[1] + 34, 26, color=lerp_color(BORDER, SUCCESS, 0.55 + 0.45 * a_fid))
    for i, lbl in enumerate(["Sec", "Fig", "Tab", "Eq", "Ref"]):
        lit = clamp((t - 7.15 - i * 0.16) / 0.2) if not all_lit else 1.0
        if t < 7.0 and not all_lit:
            lit = 0.2
        px = B_FID[0] + 14 + i * 64
        py = B_FID[1] + 87
        rounded_card(
            draw, (px, py, px + 56, py + 20), radius=10,
            fill=lerp_color(CARD_DARK, SUCCESS_BG, lit),
            outline=lerp_color(BORDER, SUCCESS, lit * 0.85),
            width=1.0,
        )
        draw_check_circle(draw, px + 11, py + 10, 5.2, bg=lerp_color(BORDER, SUCCESS, lit), fg=BG)
        draw.text((S(px + 20), S(py + 4)), lbl, font=font(8.8, "semibold"), fill=lerp_color(TEXT_MUTED, (110, 231, 183), lit))

    _draw_node(
        canvas, draw, B_EDIT, a_edit, ACCENT,
        "STEP 6", "Editor + ReAct AI Loop", "Monaco LaTeX · TipTap Visual · KaTeX",
        "agent_loop.py · latex/verify.py",
    )
    pill(
        draw, B_EDIT[0] + 14, B_EDIT[1] + 88, "Anchored Diffs", font(8.8, "semibold"),
        bg=CARD_DARK, fg=TEXT_SEC, border=BORDER, pad_x=7, pad_y=2.5,
    )
    pill(
        draw, B_EDIT[0] + 114, B_EDIT[1] + 88, "Compile-Checked", font(8.8, "semibold"),
        bg=lerp_color(CARD_DARK, BLUE_BG, 0.35 + 0.65 * a_edit),
        fg=ACCENT, border=lerp_color(BORDER, ACCENT, 0.4 + 0.6 * a_edit), pad_x=7, pad_y=2.5,
    )

    # ---- Lane 3 Cards ----
    if a_comp > 0.02:
        add_glow_rect(canvas, B_COMP, ACCENT, radius=11, strength=0.35 * a_comp, expand=7, blur=11)
    rounded_card(
        draw, B_COMP, radius=11,
        fill=lerp_color(CARD, CARD_ACTIVE, a_comp * 0.8),
        outline=lerp_color(BORDER, ACCENT, a_comp), width=1.6 + 0.9 * a_comp,
    )
    draw.text((S(B_COMP[0] + 18), S(B_COMP[1] + 14)), "STEP 7  ·  LaTeX Compilation Engine", font=font(11.5, "bold"), fill=ACCENT)
    draw.text((S(B_COMP[0] + 18), S(B_COMP[1] + 35)), "tectonic (on-demand)   |   TeX Live (latexmk · xelatex · pdflatex)", font=font(11.5, "medium"), fill=TEXT)
    # Compile progress bar
    cp = clamp((t - 9.0) / 1.45) if not all_lit else 1.0
    pb = (B_COMP[0] + 18, B_COMP[1] + 62, B_COMP[2] - 18, B_COMP[1] + 71)
    draw.rounded_rectangle(S_box(pb), radius=S(4), fill=CARD_DARK)
    if cp > 0.02:
        fill_col = SUCCESS if cp >= 0.98 else CYAN
        draw.rounded_rectangle(
            S_box((pb[0], pb[1], pb[0] + (pb[2] - pb[0]) * cp, pb[3])),
            radius=S(4), fill=fill_col,
        )

    if a_exp > 0.02:
        add_glow_rect(canvas, B_EXP, SUCCESS, radius=11, strength=0.35 * a_exp, expand=7, blur=11)
    rounded_card(
        draw, B_EXP, radius=11,
        fill=lerp_color(CARD, CARD_ACTIVE, a_exp * 0.8),
        outline=lerp_color(BORDER, SUCCESS, a_exp), width=1.6 + 0.9 * a_exp,
    )
    draw.text((S(B_EXP[0] + 18), S(B_EXP[1] + 14)), "STEP 8  ·  Preview & Export Bundles", font=font(11.5, "bold"), fill=(110, 231, 183))
    ex_x = B_EXP[0] + 20
    for i, (fmt, col) in enumerate([("PDF", ROSE), ("TEX", ACCENT), ("ZIP", PURPLE), ("BIB", WARNING)]):
        lit = clamp((t - 10.0 - i * 0.16) / 0.25) if not all_lit else 1.0
        if t < 9.9 and not all_lit:
            lit = 0.25
        rounded_card(
            draw, (ex_x, B_EXP[1] + 40, ex_x + 76, B_EXP[1] + 74), radius=7,
            fill=lerp_color(CARD_DARK, col, 0.22 * lit),
            outline=lerp_color(BORDER, col, 0.3 + 0.7 * lit), width=1.4,
        )
        draw_text_centered(draw, ex_x + 38, B_EXP[1] + 57, fmt, font(12, "bold"), lerp_color(TEXT_MUTED, TEXT, lit))
        ex_x += 88

    # ---- Moving glowing data packets ----
    if not all_lit:
        def send_packet(pts, start, dur, color=CYAN):
            if start <= t <= start + dur:
                draw_packet(canvas, pts, (t - start) / dur, color=color)

        send_packet(C_1_2, 1.35, 0.75, CYAN)
        send_packet(C_2_3, 2.75, 0.75, ACCENT)
        send_packet(C_3_4, 4.10, 1.25, ACCENT)
        send_packet(C_AST_4, 4.25, 1.25, PURPLE)
        send_packet(C_CSL_4, 4.55, 1.25, WARNING)
        send_packet(C_4_5, 6.65, 0.75, CYAN)
        send_packet(C_5_6, 7.80, 0.75, SUCCESS)
        send_packet(C_6_7, 8.45, 1.15, ACCENT)
        send_packet(C_7_8, 9.95, 0.75, SUCCESS)

    # Re-render footer on top
    _draw_footer(draw, t if not all_lit else 11.1)

    return downsample(canvas, WIDTH, HEIGHT)


def build_architecture_assets(out_dir: str | Path = "docs/assets") -> dict:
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
        # Hold slightly longer on the very last frame for smooth reading
        durations.append(base_ms + (280 if i == total_frames - 1 else 0))

    gif_path = out_path / "architecture.gif"
    info = save_optimized_gif(frames, gif_path, durations_ms=durations, max_colors=128)

    # Save crisp static poster PNG with all stages illuminated
    preview = render_frame(bg, 11.2, all_lit=True)
    preview_path = out_path / "architecture-preview.png"
    preview.save(preview_path, optimize=True)
    info["preview_path"] = str(preview_path)
    return info


if __name__ == "__main__":
    result = build_architecture_assets()
    print("Architecture GIF built:", result)
