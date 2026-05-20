"""
ZIP backup — Excel + CSV + original receipt photos, all in one archive.
"""
import io
import os
import re
import zipfile
from datetime import datetime
from typing import List

from services.export import receipts_to_excel
from services.csv_export import receipts_to_csv
from services.file_utils import safe_image_path


def _safe(name: str, maxlen: int = 30) -> str:
    """Strip characters unsafe in filenames."""
    return re.sub(r'[^\w\s\-]', '', name or 'onbekend')[:maxlen].strip() or 'onbekend'


def receipts_to_zip(receipts: List[dict], upload_folder: str) -> bytes:
    stamp  = datetime.now().strftime('%Y-%m-%d')
    folder = f'BonTrack_{stamp}'
    buf    = io.BytesIO()

    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        # Data exports
        zf.writestr(f'{folder}/BonTrack_data.xlsx', receipts_to_excel(receipts))
        zf.writestr(f'{folder}/BonTrack_data.csv',  receipts_to_csv(receipts))

        # Receipt photos, organised by YYYY-MM/supplier
        for r in receipts:
            img_abs = safe_image_path(r.get('image_path'), upload_folder)
            if not img_abs:
                continue
            img_rel = r.get('image_path')

            date_dir  = (r.get('date') or 'onbekend')[:7]
            supplier  = _safe(r.get('supplier'))
            ext       = img_rel.rsplit('.', 1)[-1].lower() if '.' in img_rel else 'jpg'
            arcname   = f"{folder}/fotos/{date_dir}/{supplier}_{r.get('id', 0)}.{ext}"
            zf.write(img_abs, arcname)

    return buf.getvalue()
