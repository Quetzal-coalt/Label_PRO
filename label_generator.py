"""
Générateur d'étiquettes PDF — supporte les variables dynamiques du gabarit.
"""

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.lib import colors

# Variables globales modifiables par la page Gabarits
LABEL_WIDTH   = 200 * mm
LABEL_HEIGHT  = 300 * mm
FONT_TITLE    = 12
FONT_BODY     = 11
SHOW_ARROWS   = True
SHOW_FRAGILE  = True
MENTIONS      = ["FRAGILE", "NE PAS GERBER", "NE PAS COUCHER"]
FIELDS_ORDER  = ["Code", "N Lot", "Per", "Quantite", "N de Palette"]

MARGIN_LEFT   = 10 * mm
MARGIN_RIGHT  = 10 * mm
MARGIN_TOP    = 10 * mm


def generate_label_pdf(record, output_path: str) -> str:
    c = canvas.Canvas(output_path, pagesize=(LABEL_WIDTH, LABEL_HEIGHT))
    _draw_label(c, record, LABEL_WIDTH, LABEL_HEIGHT)
    c.save()
    return output_path


def generate_labels_pdf(records: list, output_path: str) -> str:
    c = canvas.Canvas(output_path, pagesize=(LABEL_WIDTH, LABEL_HEIGHT))
    for i, record in enumerate(records):
        _draw_label(c, record, LABEL_WIDTH, LABEL_HEIGHT)
        if i < len(records) - 1:
            c.showPage()
    c.save()
    return output_path


def _draw_label(c: canvas.Canvas, r, W: float, H: float):
    BLACK = colors.black
    top_y = H - MARGIN_TOP

    # ── Flèches HAUT ──────────────────────────────────────────────────────────
    if SHOW_ARROWS:
        c.setFont("Helvetica-Bold", 16)
        c.setFillColor(BLACK)
        c.drawString(MARGIN_LEFT, top_y - 14 * mm, "HAUT")
        _draw_arrows(c, MARGIN_LEFT + 4 * mm, top_y - 46 * mm)

    # ── Destinataire (centré) ──────────────────────────────────────────────────
    c.setFont("Helvetica-Bold", FONT_TITLE + 2)
    c.drawCentredString(W / 2, top_y - 14 * mm, r.name)

    c.setFont("Helvetica-Bold", FONT_BODY - 1)
    ay = top_y - 24 * mm
    c.drawCentredString(W / 2, ay, r.name1)
    ay -= 5 * mm
    c.drawCentredString(W / 2, ay, r.street)
    ay -= 5 * mm
    c.drawCentredString(W / 2, ay, f"{r.post_code} {r.city}")

    # ── Cadre principal ────────────────────────────────────────────────────────
    box_top    = H - 88 * mm
    box_bottom = H - 232 * mm
    bx, bw     = MARGIN_LEFT, W - MARGIN_LEFT - MARGIN_RIGHT

    c.setStrokeColor(BLACK)
    c.setLineWidth(1.5)
    c.rect(bx, box_bottom, bw, box_top - box_bottom)

    # Libellé produit
    c.setFont("Helvetica-Bold", FONT_TITLE)
    ly = box_top - 10 * mm
    c.drawCentredString(W / 2, ly, r.libelle)
    tw = c.stringWidth(r.libelle, "Helvetica-Bold", FONT_TITLE)
    c.setLineWidth(0.7)
    c.line(W/2 - tw/2, ly - 1*mm, W/2 + tw/2, ly - 1*mm)

    # N° de commande
    c.setFont("Helvetica-Bold", FONT_BODY)
    cy = ly - 12 * mm
    cmd = f"N de Commande :{r.num_cmd}"
    c.drawCentredString(W / 2, cy, cmd)
    tw2 = c.stringWidth(cmd, "Helvetica-Bold", FONT_BODY)
    c.line(W/2 - tw2/2, cy - 1*mm, W/2 + tw2/2, cy - 1*mm)

    # Champs dynamiques selon FIELDS_ORDER
    field_map = {
        "code":           ("Code",         r.code_article),
        "n lot":          ("N Lot",        r.num_lot),
        "per":            ("Per",          r.peremption),
        "quantite":       ("Quantite",     f"{r.quantite} {r.unit}"),
        "n de palette":   ("N de Palette", f"{r.num_palette}/ {r.nb_palette}"),
    }

    fy  = cy - 14 * mm
    fh  = 12 * mm
    fx  = bx + 5 * mm
    fw  = bw - 10 * mm

    c.setLineWidth(0.8)
    for field_key in FIELDS_ORDER:
        normalized = field_key.strip().lower()
        match = field_map.get(normalized)
        if not match:
            # Cherche un match partiel
            for k, v in field_map.items():
                if normalized in k or k in normalized:
                    match = v
                    break
        if not match:
            match = (field_key, "—")
        label, value = match
        c.rect(fx, fy - fh + 3*mm, fw, fh)
        c.setFont("Helvetica-Bold", FONT_BODY)
        c.drawString(fx + 3*mm, fy - 6*mm, f"{label} : {value}")
        fy -= fh + 2 * mm

    # ── Mentions basses ────────────────────────────────────────────────────────
    if SHOW_FRAGILE:
        my = box_bottom - 14 * mm
        c.setFont("Helvetica-Bold", FONT_TITLE + 1)
        for mention in MENTIONS:
            if mention.strip():
                c.drawCentredString(W / 2, my, mention.strip())
                mw = c.stringWidth(mention.strip(), "Helvetica-Bold", FONT_TITLE + 1)
                c.setLineWidth(0.7)
                c.line(W/2 - mw/2, my - 1*mm, W/2 + mw/2, my - 1*mm)
                my -= 12 * mm


def _draw_arrows(c: canvas.Canvas, x: float, y: float):
    c.setLineWidth(3)
    c.setFillColor(colors.black)
    c.setStrokeColor(colors.black)
    for offset in [0, 10 * mm]:
        ax = x + offset
        c.line(ax + 3*mm, y, ax + 3*mm, y + 20*mm)
        p = c.beginPath()
        p.moveTo(ax + 3*mm, y + 26*mm)
        p.lineTo(ax,        y + 18*mm)
        p.lineTo(ax + 6*mm, y + 18*mm)
        p.close()
        c.drawPath(p, fill=1, stroke=0)
    c.setLineWidth(2)
    c.line(x, y - 2*mm, x + 16*mm, y - 2*mm)
