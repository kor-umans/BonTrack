"""
PDF export for BonTrack receipts — per-category tables + receipt photo appendix.
Requires: fpdf2>=2.7.9
"""
import io
import os
from collections import defaultdict
from datetime import datetime
from typing import List

try:
    from fpdf import FPDF
    _FPDF_OK = True
except ImportError:
    _FPDF_OK = False

try:
    from PIL import Image as _PilImage
    _PIL_OK = True
except ImportError:
    _PIL_OK = False

from services.export import deduct_info, category_label, aftrekbaar_amount, CATEGORY_ORDER
from services.file_utils import safe_image_path

# ── Colours (RGB) ──────────────────────────────────────────────────────────
_NAVY    = (30,  58,  95)
_BLUE    = (59, 130, 246)
_WHITE   = (255, 255, 255)
_LIGHT   = (241, 245, 249)
_SLATE   = (100, 116, 139)
_EMERALD = (16,  185, 129)
_RED     = (239,  68,  68)
_DARK    = (30,   41,  59)


def _eur(amount: float) -> str:
    """Format as Belgian currency: EUR 1.234,56"""
    s = f'{abs(amount):,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')
    return f"{'- ' if amount < 0 else ''}EUR {s}"


# ── PDF class ──────────────────────────────────────────────────────────────

class _PDF(FPDF):
    def header(self):
        self.set_fill_color(*_NAVY)
        self.rect(0, 0, 210, 13, 'F')
        self.set_font('Helvetica', 'B', 10)
        self.set_text_color(*_WHITE)
        self.set_xy(10, 2.5)
        self.cell(0, 8, 'BonTrack  |  Bonnetjes Rapport', align='L')
        self.set_xy(10, 2.5)
        self.cell(0, 8, f'Pagina {self.page_no()}', align='R')
        self.ln(15)

    def footer(self):
        self.set_y(-10)
        self.set_font('Helvetica', 'I', 7)
        self.set_text_color(*_SLATE)
        self.cell(0, 5,
                  f'Gegenereerd op {datetime.now().strftime("%d-%m-%Y %H:%M")}',
                  align='C')


# ── Cover block ────────────────────────────────────────────────────────────

def _cover(pdf: _PDF, receipts: list, period: str):
    pdf.set_font('Helvetica', 'B', 20)
    pdf.set_text_color(*_NAVY)
    pdf.cell(0, 12, 'Bonnetjes Rapport', ln=True, align='C')

    pdf.set_font('Helvetica', '', 11)
    pdf.set_text_color(*_SLATE)
    pdf.cell(0, 7, period, ln=True, align='C')
    pdf.ln(6)

    # Summary box
    total = sum(float(r.get('amount') or 0) for r in receipts)
    aft   = sum(aftrekbaar_amount(float(r.get('amount') or 0),
                                  r.get('category') or 'overig') for r in receipts)
    btw   = sum(float(r.get('amount') or 0) for r in receipts
                if deduct_info(r.get('category') or 'overig')['btw'])

    bx, by, bw, bh = 15, pdf.get_y(), 180, 32
    pdf.set_fill_color(*_LIGHT)
    pdf.set_draw_color(*_NAVY)
    pdf.rect(bx, by, bw, bh, 'FD')

    pdf.set_xy(bx + 5, by + 5)
    pdf.set_font('Helvetica', 'B', 10)
    pdf.set_text_color(*_NAVY)
    pdf.cell(52, 7, f'Bonnetjes: {len(receipts)}')
    pdf.cell(62, 7, f'Totaalbedrag: {_eur(total)}')
    pdf.cell(62, 7, f'Aftrekbaar: {_eur(aft)}', ln=True)

    pdf.set_xy(bx + 5, by + 20)
    pdf.set_font('Helvetica', 'I', 9)
    pdf.set_text_color(*_SLATE)
    pdf.cell(0, 6, f'BTW recupereerbaar subtotaal: {_eur(btw)}')

    pdf.ln(bh + 2)


# ── Category table ─────────────────────────────────────────────────────────

_COL_W = [26, 62, 28, 30, 20]   # Datum | Leverancier | Bedrag | Aftrekbaar | BTW
_COL_H = ['Datum', 'Leverancier', 'Bedrag', 'Aftrekbaar', 'BTW recup.']


def _cat_table(pdf: _PDF, cat: str, receipts: list):
    info  = deduct_info(cat)
    label = category_label(cat)

    # Guard — need at least 45mm for even a tiny table
    if pdf.get_y() > pdf.h - pdf.b_margin - 45:
        pdf.add_page()

    # Category header bar
    pdf.set_fill_color(*_NAVY)
    pdf.set_text_color(*_WHITE)
    pdf.set_font('Helvetica', 'B', 11)
    btw_tag = '  |  BTW recupereerbaar' if info['btw'] else ''
    pdf.cell(0, 9,
             f'  {label}  —  {info["pct"]}% aftrekbaar{btw_tag}',
             ln=True, fill=True)
    pdf.ln(1)

    # Column headers
    pdf.set_fill_color(*_LIGHT)
    pdf.set_draw_color(*_SLATE)
    pdf.set_text_color(*_DARK)
    pdf.set_font('Helvetica', 'B', 8)
    for w, h in zip(_COL_W, _COL_H):
        pdf.cell(w, 6, h, border=1, fill=True, align='C')
    pdf.ln()

    # Data rows
    pdf.set_font('Helvetica', '', 8)
    cat_total = cat_aft = 0.0

    for i, r in enumerate(receipts):
        # Auto page break check (row height = 6mm)
        if pdf.get_y() + 6 > pdf.h - pdf.b_margin - 12:
            pdf.add_page()
            # Re-draw column headers on new page
            pdf.set_fill_color(*_LIGHT)
            pdf.set_font('Helvetica', 'B', 8)
            for w, h in zip(_COL_W, _COL_H):
                pdf.cell(w, 6, h, border=1, fill=True, align='C')
            pdf.ln()
            pdf.set_font('Helvetica', '', 8)

        amount  = float(r.get('amount') or 0)
        aft_amt = aftrekbaar_amount(amount, cat)
        cat_total += amount
        cat_aft   += aft_amt

        fill = i % 2 == 0
        pdf.set_fill_color(*_LIGHT)
        pdf.set_text_color(*_DARK)

        row_vals = [
            (r.get('date') or '')[:10],
            (r.get('supplier') or 'Onbekend')[:30],
            _eur(amount),
            _eur(aft_amt),
            'Ja' if info['btw'] else 'Nee',
        ]
        for w, val in zip(_COL_W, row_vals):
            pdf.cell(w, 6, val, border=1, fill=fill,
                     align='C' if val in ('Ja', 'Nee') else 'L')
        pdf.ln()

    # Subtotal row
    pdf.set_fill_color(*_NAVY)
    pdf.set_text_color(*_WHITE)
    pdf.set_font('Helvetica', 'B', 8)
    pdf.cell(_COL_W[0] + _COL_W[1], 6, 'Subtotaal', border=1, fill=True, align='R')
    pdf.cell(_COL_W[2], 6, _eur(cat_total), border=1, fill=True, align='C')
    pdf.cell(_COL_W[3], 6, _eur(cat_aft),   border=1, fill=True, align='C')
    pdf.cell(_COL_W[4], 6, '',               border=1, fill=True)
    pdf.ln(10)


# ── Photo appendix ─────────────────────────────────────────────────────────

def _photos(pdf: _PDF, receipts: list, upload_folder: str):
    with_photos = [
        r for r in receipts
        if safe_image_path(r.get('image_path'), upload_folder) is not None
    ]
    if not with_photos or not _PIL_OK:
        return

    pdf.add_page()
    pdf.set_font('Helvetica', 'B', 13)
    pdf.set_text_color(*_NAVY)
    pdf.cell(0, 9, 'Bijlage: Bonnetje Fotos', ln=True)
    pdf.set_draw_color(*_NAVY)
    pdf.line(pdf.l_margin, pdf.get_y(), 210 - pdf.r_margin, pdf.get_y())
    pdf.ln(4)

    COLS  = 3
    GAP   = 4      # mm between images
    IMG_W = (190 - GAP * (COLS - 1)) / COLS   # ≈ 60.7 mm
    IMG_H = 72     # mm (fixed height, portrait receipt)
    CAP_H = 5      # mm for caption text
    ROW_H = IMG_H + CAP_H + GAP

    col_idx   = 0
    row_top_y = pdf.get_y()

    for r in with_photos:
        img_path = safe_image_path(r['image_path'], upload_folder)
        x = pdf.l_margin + col_idx * (IMG_W + GAP)
        y = row_top_y

        # Page overflow check at row start
        if col_idx == 0 and y + ROW_H > pdf.h - pdf.b_margin - 10:
            pdf.add_page()
            row_top_y = pdf.get_y()
            y = row_top_y

        # Draw image or placeholder
        try:
            img = _PilImage.open(img_path)
            buf = io.BytesIO()
            img.thumbnail((360, 430), _PilImage.LANCZOS)
            rgb = img.convert('RGB')
            rgb.save(buf, format='JPEG', quality=72)
            buf.seek(0)
            pdf.image(buf, x=x, y=y, w=IMG_W, h=IMG_H)
        except Exception:
            pdf.set_fill_color(200, 200, 210)
            pdf.rect(x, y, IMG_W, IMG_H, 'F')
            pdf.set_xy(x, y + IMG_H / 2 - 3)
            pdf.set_font('Helvetica', 'I', 8)
            pdf.set_text_color(*_SLATE)
            pdf.cell(IMG_W, 6, 'Afbeelding niet beschikbaar', align='C')

        # Caption
        caption = f"{(r.get('date') or '')[:10]}  {(r.get('supplier') or '')[:22]}"
        pdf.set_xy(x, y + IMG_H + 1)
        pdf.set_font('Helvetica', '', 7)
        pdf.set_text_color(*_SLATE)
        pdf.cell(IMG_W, CAP_H - 1, caption, align='C')

        col_idx += 1
        if col_idx >= COLS:
            col_idx   = 0
            row_top_y += ROW_H


# ── Public API ─────────────────────────────────────────────────────────────

def receipts_to_pdf(receipts: List[dict], upload_folder: str,
                    period: str = '') -> bytes:
    if not _FPDF_OK:
        raise ImportError('fpdf2 is not installed. Run: pip install fpdf2')

    if not period and receipts:
        dates = sorted(r['date'] for r in receipts if r.get('date'))
        if dates:
            period = (f'{dates[0][:7]} t/m {dates[-1][:7]}'
                      if dates[0][:7] != dates[-1][:7]
                      else dates[0][:7])
    period = period or 'Alle bonnetjes'

    pdf = _PDF(orientation='P', unit='mm', format='A4')
    pdf.set_doc_option('core_fonts_encoding', 'windows-1252')
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    _cover(pdf, receipts, period)

    by_cat: dict = defaultdict(list)
    for r in receipts:
        by_cat[r.get('category') or 'overig'].append(r)

    extra = [c for c in by_cat if c not in CATEGORY_ORDER]
    for cat in CATEGORY_ORDER + extra:
        rs = by_cat.get(cat)
        if rs:
            _cat_table(pdf, cat, rs)

    _photos(pdf, receipts, upload_folder)

    return bytes(pdf.output())
