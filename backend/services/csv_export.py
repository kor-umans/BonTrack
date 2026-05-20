"""
CSV export — semicolon-delimited, UTF-8 BOM, European number format.
Compatible with Exact Online, Yuki, and most Belgian accounting packages.
"""
import csv
import io
from typing import List

from services.export import deduct_info, category_label, aftrekbaar_amount


_HEADERS = [
    'Datum',              # DD-MM-YYYY
    'Leverancier',
    'Categorie',
    'Bedrag',             # decimal comma: 1234,56
    'Aftrekbaar_%',       # 0-100 (income tax deductibility)
    'Aftrekbaar_bedrag',
    'BTW_recupereerbaar', # Ja / Nee
    'Notitie',
    'BTW_nummer',
]


def _date_nl(iso: str) -> str:
    """YYYY-MM-DD → DD-MM-YYYY"""
    try:
        y, m, d = (iso or '')[:10].split('-')
        return f'{d}-{m}-{y}'
    except (ValueError, AttributeError):
        return iso or ''


def _amt(value: float) -> str:
    """1234.56 → '1234,56'"""
    return f'{float(value or 0):.2f}'.replace('.', ',')


def receipts_to_csv(receipts: List[dict]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=';', quotechar='"',
                        quoting=csv.QUOTE_ALL, lineterminator='\r\n')
    writer.writerow(_HEADERS)

    for r in receipts:
        cat    = r.get('category') or 'overig'
        amount = float(r.get('amount') or 0)
        info   = deduct_info(cat)
        aft    = aftrekbaar_amount(amount, cat)

        writer.writerow([
            _date_nl(r.get('date') or ''),
            r.get('supplier') or '',
            category_label(cat),
            _amt(amount),
            str(info['pct']),
            _amt(aft),
            'Ja' if info['btw'] else 'Nee',
            r.get('note') or '',
            r.get('btw_number') or '',
        ])

    # UTF-8 BOM so Excel opens it without encoding prompts
    return '﻿'.encode('utf-8') + out.getvalue().encode('utf-8')
