"""
Excel export for BonTrack receipts.
Also exposes shared deductibility helpers used by pdf_export, csv_export, zip_export.
"""
import io
from collections import defaultdict
from typing import List

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


# ── Shared deductibility lookup ────────────────────────────────────────────

_DEDUCT = {
    'brandstof':        {'label': 'Brandstof',        'pct': 75,  'btw': False},
    'restaurant':       {'label': 'Restaurant',        'pct': 69,  'btw': False},
    'levensmiddelen':   {'label': 'Levensmiddelen',    'pct': 0,   'btw': False},
    'kantoormateriaal': {'label': 'Kantoormateriaal',  'pct': 100, 'btw': True},
    'bouw_materiaal':   {'label': 'Bouw/Materiaal',    'pct': 100, 'btw': True},
    'kleding':          {'label': 'Kleding',           'pct': 0,   'btw': False},
    'telecom':          {'label': 'Telecom',           'pct': 75,  'btw': True},
    'transport':        {'label': 'Transport',         'pct': 100, 'btw': True},
    'gezondheidszorg':  {'label': 'Gezondheidszorg',   'pct': 0,   'btw': False},
    'overig':           {'label': 'Overig',            'pct': 0,   'btw': False},
}

CATEGORY_ORDER = [
    'brandstof', 'restaurant', 'levensmiddelen', 'kantoormateriaal',
    'bouw_materiaal', 'kleding', 'telecom', 'transport', 'gezondheidszorg', 'overig',
]


def deduct_info(category: str) -> dict:
    return _DEDUCT.get(category or 'overig', _DEDUCT['overig'])


def category_label(category: str) -> str:
    return deduct_info(category)['label']


def aftrekbaar_amount(amount: float, category: str) -> float:
    return round(float(amount or 0) * deduct_info(category)['pct'] / 100, 2)


# ── Style constants ────────────────────────────────────────────────────────

_NAVY    = '1E3A5F'
_BLUE    = '3B82F6'
_WHITE   = 'FFFFFF'
_LIGHT   = 'F1F5F9'
_GREEN   = '10B981'
_RED     = 'EF4444'
_SLATE   = 'CBD5E1'

_HDR_FILL = PatternFill(start_color=_NAVY,  end_color=_NAVY,  fill_type='solid')
_TOT_FILL = PatternFill(start_color=_BLUE,  end_color=_BLUE,  fill_type='solid')
_ALT_FILL = PatternFill(start_color=_LIGHT, end_color=_LIGHT, fill_type='solid')
_HDR_FONT = Font(bold=True, color=_WHITE, size=10)
_TOT_FONT = Font(bold=True, color=_WHITE, size=10)
_THIN     = Side(style='thin', color=_SLATE)
_BORDER   = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _c(ws, row, col, value, *, font=None, fill=None, align='left', fmt=None, border=True):
    cell = ws.cell(row=row, column=col, value=value)
    cell.border = _BORDER if border else None
    cell.alignment = Alignment(horizontal=align, vertical='center')
    if font:
        cell.font = font
    if fill:
        cell.fill = fill
    if fmt:
        cell.number_format = fmt
    return cell


# ── Sheet 1: Full detail list ──────────────────────────────────────────────

_DETAIL_HDRS   = ['Datum', 'Leverancier', 'Categorie', 'Bedrag (€)',
                  'Aftrekbaar (€)', 'BTW recup.', 'Notitie']
_DETAIL_WIDTHS = [14, 30, 22, 14, 16, 12, 40]


def _fill_detail(ws, receipts: List[dict]):
    for col, (h, w) in enumerate(zip(_DETAIL_HDRS, _DETAIL_WIDTHS), start=1):
        _c(ws, 1, col, h, font=_HDR_FONT, fill=_HDR_FILL, align='center')
        ws.column_dimensions[get_column_letter(col)].width = w
    ws.row_dimensions[1].height = 22

    for i, r in enumerate(receipts, start=2):
        cat    = r.get('category') or 'overig'
        amount = float(r.get('amount') or 0)
        info   = deduct_info(cat)
        aft    = aftrekbaar_amount(amount, cat)
        fill   = _ALT_FILL if i % 2 == 0 else None

        vals = [r.get('date') or '', r.get('supplier') or '',
                category_label(cat), amount, aft,
                'Ja' if info['btw'] else 'Nee', r.get('note') or '']
        for col, v in enumerate(vals, start=1):
            _c(ws, i, col, v, fill=fill)

        ws.cell(row=i, column=4).number_format = '€#,##0.00'
        ws.cell(row=i, column=5).number_format = '€#,##0.00'
        ws.cell(row=i, column=6).font = Font(
            bold=True, size=10,
            color=_GREEN if info['btw'] else _RED,
        )

    if not receipts:
        return

    n = len(receipts)
    total_amt = sum(float(r.get('amount') or 0) for r in receipts)
    total_aft = sum(aftrekbaar_amount(float(r.get('amount') or 0), r.get('category') or 'overig')
                   for r in receipts)
    btw_sub   = sum(float(r.get('amount') or 0) for r in receipts
                    if deduct_info(r.get('category') or 'overig')['btw'])

    # Totals row
    tot = n + 3
    _c(ws, tot, 1, 'TOTAAL', font=_TOT_FONT, fill=_TOT_FILL, align='right')
    for col in range(2, 8):
        _c(ws, tot, col, '', font=_TOT_FONT, fill=_TOT_FILL)
    _c(ws, tot, 4, total_amt, font=_TOT_FONT, fill=_TOT_FILL, fmt='€#,##0.00')
    _c(ws, tot, 5, total_aft, font=_TOT_FONT, fill=_TOT_FILL, fmt='€#,##0.00')

    # BTW subtotaal row
    btw = n + 4
    _c(ws, btw, 1, 'BTW recupereerbaar subtotaal',
       font=Font(bold=True, size=10))
    _c(ws, btw, 4, btw_sub,
       font=Font(bold=True, color=_GREEN, size=10), fmt='€#,##0.00')

    ws.freeze_panes = 'A2'


# ── Sheet 2: Per-category summary ─────────────────────────────────────────

_SUM_HDRS   = ['Categorie', 'Aantal', 'Totaal bedrag (€)',
               'Aftrekbaar (€)', 'Aftrekbaar %', 'BTW recup.']
_SUM_WIDTHS = [22, 10, 20, 20, 14, 14]


def _fill_summary(ws, receipts: List[dict]):
    for col, (h, w) in enumerate(zip(_SUM_HDRS, _SUM_WIDTHS), start=1):
        _c(ws, 1, col, h, font=_HDR_FONT, fill=_HDR_FILL, align='center')
        ws.column_dimensions[get_column_letter(col)].width = w
    ws.row_dimensions[1].height = 22

    by_cat: dict = defaultdict(list)
    for r in receipts:
        by_cat[r.get('category') or 'overig'].append(r)

    row = 2
    g_total = g_aft = g_btw = 0.0
    seen = set()

    for cat in CATEGORY_ORDER + [c for c in by_cat if c not in CATEGORY_ORDER]:
        rs = by_cat.get(cat)
        if not rs or cat in seen:
            continue
        seen.add(cat)
        info  = deduct_info(cat)
        total = sum(float(r.get('amount') or 0) for r in rs)
        aft   = sum(aftrekbaar_amount(float(r.get('amount') or 0), cat) for r in rs)
        btw_t = total if info['btw'] else 0.0
        g_total += total; g_aft += aft; g_btw += btw_t

        fill = _ALT_FILL if row % 2 == 0 else None
        for col, v in enumerate([category_label(cat), len(rs), total, aft,
                                  f"{info['pct']}%", 'Ja' if info['btw'] else 'Nee'],
                                 start=1):
            _c(ws, row, col, v, fill=fill)
        ws.cell(row=row, column=3).number_format = '€#,##0.00'
        ws.cell(row=row, column=4).number_format = '€#,##0.00'
        ws.cell(row=row, column=6).font = Font(
            bold=True, size=10, color=_GREEN if info['btw'] else _RED)
        row += 1

    row += 1
    for col, v in enumerate(['TOTAAL', len(receipts), g_total, g_aft, '', ''], start=1):
        _c(ws, row, col, v, font=_TOT_FONT, fill=_TOT_FILL)
    ws.cell(row=row, column=3).number_format = '€#,##0.00'
    ws.cell(row=row, column=4).number_format = '€#,##0.00'
    row += 1
    _c(ws, row, 1, 'BTW recupereerbaar subtotaal', font=Font(bold=True, size=10))
    _c(ws, row, 3, g_btw,
       font=Font(bold=True, color=_GREEN, size=10), fmt='€#,##0.00')


# ── Public API ─────────────────────────────────────────────────────────────

def receipts_to_excel(receipts: List[dict]) -> bytes:
    wb  = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = 'Overzicht'
    _fill_detail(ws1, receipts)

    ws2 = wb.create_sheet('Samenvatting')
    _fill_summary(ws2, receipts)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
