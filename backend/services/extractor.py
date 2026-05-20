"""
Extract structured fields from OCR text of a Dutch receipt.

Confidence scoring (0.0–1.0 per field):
  amount   — 40% of overall score
  date     — 25%
  supplier — 35%

Overall confidence < 0.70 triggers the Claude vision fallback in the scan route.
"""
import re
from datetime import date
from typing import Optional, Tuple, List


# ── Total-keyword patterns (ordered: highest specificity first) ───────────────
# Each entry: (compiled regex, base confidence score if matched)

_TOTAL_PATTERNS: List[Tuple[re.Pattern, float]] = [
    (re.compile(r'totaal\s+incl',           re.I), 0.95),
    (re.compile(r'totaal\s+te\s+betalen',   re.I), 0.95),
    (re.compile(r'\btotaalbedrag\b',        re.I), 0.92),
    (re.compile(r'te\s+betalen\s+totaal',   re.I), 0.92),
    (re.compile(r'\bte\s+betalen\b',        re.I), 0.90),
    (re.compile(r'\btotaal\b',              re.I), 0.85),
    (re.compile(r'\bgrand\s+total\b',       re.I), 0.90),
    (re.compile(r'\btotal\s+amount\b',      re.I), 0.88),
    (re.compile(r'\bpinbetaling\b',         re.I), 0.75),
    (re.compile(r'\bpin\s+betaling\b',      re.I), 0.75),
    (re.compile(r'\bcontant\b',             re.I), 0.72),
    (re.compile(r'\bafrekening\b',          re.I), 0.70),
    # Lower priority: subtotals may appear before taxes are added
    (re.compile(r'\bsubtotaal\b',           re.I), 0.45),
    (re.compile(r'\bsub\s*total\b',         re.I), 0.45),
]

# Lines matching any of these are skipped — they are NOT the grand total
_EXCLUDE_PATTERNS: List[re.Pattern] = [
    re.compile(r'\bkorting\b',   re.I),   # discount
    re.compile(r'\bterug\b',     re.I),   # change returned
    re.compile(r'\bwisselgeld\b',re.I),   # change
    re.compile(r'\bbtw\s+\d',    re.I),   # "BTW 21%" line (partial amount)
]

# ── Date patterns (ordered: most-to-least specific) ───────────────────────────
# Format codes: dmy4=dd-mm-yyyy, ymd=yyyy-mm-dd, dmy2=dd-mm-yy, dword4=dd month yyyy

_DATE_PATTERNS: List[Tuple[re.Pattern, str]] = [
    # With timestamp → unambiguous
    (re.compile(r'\b(\d{2})[.\-/](\d{2})[.\-/](\d{4})\s+\d{2}:\d{2}'), 'dmy4'),
    (re.compile(r'\b(\d{4})[.\-/](\d{2})[.\-/](\d{2})\s+\d{2}:\d{2}'), 'ymd'),
    # Pure date, 4-digit year
    (re.compile(r'\b(\d{2})[.\-/](\d{2})[.\-/](\d{4})\b'), 'dmy4'),
    (re.compile(r'\b(\d{4})[.\-/](\d{2})[.\-/](\d{2})\b'), 'ymd'),
    # 2-digit year (lower confidence)
    (re.compile(r'\b(\d{2})[.\-/](\d{2})[.\-/](\d{2})\b'), 'dmy2'),
    # Written Dutch month name
    (re.compile(
        r'\b(\d{1,2})\s+'
        r'(jan(?:uari)?|feb(?:ruari)?|mrt|maart|apr(?:il)?|mei|'
        r'jun(?:i)?|jul(?:i)?|aug(?:ustus)?|sep(?:tember)?|'
        r'okt(?:ober)?|nov(?:ember)?|dec(?:ember)?)'
        r'\s+(\d{4})\b', re.I
    ), 'dword4'),
]

_MONTH_MAP = {
    'jan': 1, 'januari': 1,   'feb': 2, 'februari': 2,
    'mrt': 3, 'maart': 3,     'apr': 4, 'april': 4,
    'mei': 5,                 'jun': 6, 'juni': 6,
    'jul': 7, 'juli': 7,      'aug': 8, 'augustus': 8,
    'sep': 9, 'september': 9, 'okt': 10, 'oktober': 10,
    'nov': 11, 'november': 11,'dec': 12, 'december': 12,
}

# ── BTW number ────────────────────────────────────────────────────────────────
# Dutch format: NL + 9 digits + B + 2 digits
_BTW_RE = re.compile(r'\bNL\s*(\d{9})\s*B\s*(\d{2})\b', re.I)

# ── Category keyword map (regex patterns per category) ───────────────────────
_CATEGORIES = {
    'boodschappen': [
        r'\balbert\s+heijn\b', r'\bah\b', r'\bjumbo\b', r'\blidl\b',
        r'\baldi\b', r'\bplus\s+supermarkt\b', r'\bdirk\b', r'\bsupermarkt\b',
        r'\bcoop\b', r'\bspar\b', r'\bdeen\b', r'\bhoogvliet\b',
        r'\bvomar\b', r'\bboni\b', r'\bpicnic\b', r'\bnettorama\b',
    ],
    'restaurant': [
        r'\brestaurant\b', r'\bcaf[eé]\b', r'\bmcdonalds?\b', r'\bsubway\b',
        r'\bburger\s+king\b', r'\bpizza\b', r'\bsushi\b', r'\bkebab\b',
        r'\bsnackbar\b', r'\bcafetaria\b', r'\bstarbucks\b', r'\bdominos?\b',
        r'\bthailand\b', r'\bchinees\b', r'\bindelicious\b',
    ],
    'transport': [
        r'\bns\b', r'\btrein\b', r'\bov[- ]chipkaart\b', r'\btaxi\b',
        r'\buber\b', r'\bshell\b', r'\bbp\b', r'\besso\b',
        r'\btankstation\b', r'\bparkeren\b', r'\bparking\b',
        r'\bq8\b', r'\btinq\b', r'\bconnex+ion\b', r'\bgvb\b', r'\bret\b',
    ],
    'kantoorbenodigdheden': [
        r'\bstaples\b', r'\bhema\b', r'\bbruna\b', r'\boffice\s+depot\b',
        r'\bcoolblue\b', r'\bmediamarkt\b', r'\bbcc\b',
    ],
    'utilities': [
        r'\bvattenfall\b', r'\beneco\b', r'\bessent\b', r'\bziggo\b',
        r'\bkpn\b', r'\bt-mobile\b', r'\bvodafone\b', r'\bgreenchoice\b',
    ],
    'kleding': [
        r'\bh&m\b', r'\bzara\b', r'\bprimark\b', r'\bc&a\b', r'\buniqlo\b',
        r'\bnike\b', r'\badidas\b', r'\bkleding\b', r'\bschoenen\b',
        r'\bwehkamp\b', r'\bzalando\b',
    ],
    'gezondheidszorg': [
        r'\bapotheek\b', r'\betos\b', r'\bkruidvat\b', r'\bhuisarts\b',
        r'\btandarts\b', r'\bdrogisterij\b', r'\bda\s+drogist\b',
    ],
}

# Lines matching these prefixes are almost certainly not the store name
_NOISE_PREFIXES = frozenset({
    'kassabon', 'bon', 'fiscaal bon', 'bon nr', 'bon nr.', 'bonnr',
    'kassa', 'bonummer', 'bonnummer', 'receipt', 'ticket', 'recu',
    'factura', 'nota', 'invoice', 'kvk', 'kvk:', 'btw nr', 'btw-nr',
    'tel:', 'tel.', 'www.', 'http', 'bedankt', 'dank u', 'welkom',
    'betaalmethode', 'betaling', 'pin', 'pincode', 'contant',
    'subtotaal', 'totaal', 'korting', 'omzet',
})

_SCORE_WEIGHTS = {'amount': 0.40, 'date': 0.25, 'supplier': 0.35}
_AMOUNT_RE = re.compile(r'[€$]?\s*(\d{1,5}[.,]\d{2})\b')


# ── Public interface ──────────────────────────────────────────────────────────

def extract(raw_text: str, word_data: Optional[List[dict]] = None) -> dict:
    """
    Extract structured receipt data from OCR text.

    Args:
        raw_text:  Full OCR text string.
        word_data: Optional list of per-word dicts from Tesseract
                   (each: {text, conf, left, top, width, height}).
                   When provided, enables the font-size-based supplier heuristic.

    Returns dict with:
        supplier, amount, date, btw_number, category,
        confidence (float 0-1), field_scores {amount, date, supplier}, note
    """
    if not raw_text or not raw_text.strip():
        return _empty_result()

    lines = [l.rstrip() for l in raw_text.splitlines()]
    non_empty = [l for l in lines if l.strip()]

    supplier, s_score = _extract_supplier(non_empty, word_data)
    amount, a_score   = _extract_amount(non_empty)
    recv_date, d_score = _extract_date(raw_text.lower())
    btw_number         = _extract_btw(raw_text)
    category           = _infer_category(raw_text.lower(), supplier or '')

    field_scores = {
        'amount':   round(a_score, 3),
        'date':     round(d_score, 3),
        'supplier': round(s_score, 3),
    }
    overall = sum(_SCORE_WEIGHTS[f] * field_scores[f] for f in _SCORE_WEIGHTS)

    return {
        'supplier':    supplier,
        'amount':      amount,
        'date':        recv_date,
        'btw_number':  btw_number,
        'category':    category,
        'confidence':  round(overall, 3),
        'field_scores': field_scores,
        'note':        '',
    }


def _empty_result() -> dict:
    return {
        'supplier': None, 'amount': None, 'date': date.today().isoformat(),
        'btw_number': None, 'category': 'overig', 'confidence': 0.0,
        'field_scores': {'amount': 0.0, 'date': 0.0, 'supplier': 0.0},
        'note': '',
    }


# ── Supplier extraction ───────────────────────────────────────────────────────

def _extract_supplier(
    lines: List[str],
    word_data: Optional[List[dict]],
) -> Tuple[Optional[str], float]:
    if word_data:
        candidate = _supplier_from_word_data(word_data)
        if candidate:
            score = 0.90 if _is_known_store(candidate.lower()) else 0.72
            return candidate, score

    return _supplier_from_lines(lines)


def _supplier_from_word_data(word_data: List[dict]) -> Optional[str]:
    """
    Identify store name by finding the largest-font text in the top 25% of the image.
    Tesseract word heights are a reliable proxy for font size on receipts.
    """
    if not word_data:
        return None

    max_bottom = max(w['top'] + w['height'] for w in word_data)
    if max_bottom == 0:
        return None
    cutoff = max_bottom * 0.25

    top_words = [w for w in word_data if w['top'] < cutoff and w['conf'] > 0.3]
    if not top_words:
        return None

    avg_h = sum(w['height'] for w in top_words) / len(top_words)
    prominent = [w for w in top_words if w['height'] >= avg_h * 1.1] or top_words

    # Group words onto lines by bucketing their 'top' coordinate to nearest 10px
    line_buckets: dict = {}
    for w in sorted(prominent, key=lambda x: x['top']):
        bucket = round(w['top'] / 10) * 10
        line_buckets.setdefault(bucket, []).append(w)

    # Pick the line whose words are tallest on average (the headline store name)
    best_line = max(
        line_buckets.values(),
        key=lambda ws: sum(w['height'] for w in ws) / len(ws),
    )
    best_line.sort(key=lambda w: w['left'])
    candidate = ' '.join(w['text'] for w in best_line if w['text'].strip()).strip()

    if not re.search(r'[a-zA-ZÀ-ÿ]{2,}', candidate):
        return None

    clean = re.sub(r'[^a-zA-ZÀ-ÿ0-9\s&\-.]', ' ', candidate)
    clean = re.sub(r'\s+', ' ', clean).strip()
    return clean.title() if 2 <= len(clean) <= 60 else None


def _supplier_from_lines(lines: List[str]) -> Tuple[Optional[str], float]:
    """Scan the first 8 non-empty lines for a plausible store name."""
    for line in lines[:8]:
        stripped = line.strip()
        lower = stripped.lower()

        if len(stripped) < 3:
            continue
        if any(lower.startswith(n) or lower == n for n in _NOISE_PREFIXES):
            continue
        # Skip lines that are only numbers / currency symbols / punctuation
        if re.match(r'^[\d\s€.,\-:\/]+$', stripped):
            continue
        # Skip date lines
        if re.search(r'\d{1,2}[.\-/]\d{1,2}[.\-/]\d{2,4}', stripped):
            continue
        # Skip time-only lines (HH:MM)
        if re.match(r'^\d{2}:\d{2}', stripped):
            continue
        if re.search(r'btw|tel:|www\.|kvk', lower):
            continue
        # Need at least 2 consecutive letters
        if not re.search(r'[a-zA-ZÀ-ÿ]{2,}', stripped):
            continue

        clean = re.sub(r'[^a-zA-ZÀ-ÿ0-9\s&\-.]', ' ', stripped)
        clean = re.sub(r'\s+', ' ', clean).strip()
        if 2 <= len(clean) <= 60:
            score = 0.90 if _is_known_store(lower) else 0.55
            return clean.title(), score

    return None, 0.0


def _is_known_store(text: str) -> bool:
    for patterns in _CATEGORIES.values():
        if any(re.search(p, text) for p in patterns):
            return True
    return False


# ── Amount extraction ─────────────────────────────────────────────────────────

def _extract_amount(lines: List[str]) -> Tuple[Optional[float], float]:
    """
    Three-pass strategy:
      1. Scan every line for high-priority total keywords (in pattern priority order).
      2. Largest amount in the bottom 50% of the receipt.
      3. Largest amount anywhere (last resort).
    """
    n = len(lines)

    # Pass 1: keyword-driven
    for line_idx, line in enumerate(lines):
        lower = line.lower()
        # Never treat discount / change-given lines as the total
        if any(excl.search(lower) for excl in _EXCLUDE_PATTERNS):
            continue

        for pattern, base_score in _TOTAL_PATTERNS:
            if pattern.search(lower):
                amount = _parse_amount_from_line(lower)
                if amount is not None:
                    # Small bonus when the total appears near the receipt bottom
                    pos_bonus = 0.04 if line_idx > n * 0.45 else 0.0
                    return amount, min(0.97, base_score + pos_bonus)

    # Pass 2: largest amount in bottom half
    bottom_text = '\n'.join(l.lower() for l in lines[max(0, int(n * 0.45)):])
    amount = _largest_amount_in(bottom_text)
    if amount is not None:
        return amount, 0.40

    # Pass 3: largest amount anywhere
    amount = _largest_amount_in('\n'.join(l.lower() for l in lines))
    if amount is not None:
        return amount, 0.22

    return None, 0.0


def _parse_amount_from_line(line: str) -> Optional[float]:
    """Return the first valid currency amount on a line."""
    for m in re.finditer(r'[€$]?\s*(\d{1,5}[.,]\d{2})\b', line):
        try:
            val = float(m.group(1).replace(',', '.'))
            if 0.01 <= val <= 99_999.99:
                return round(val, 2)
        except ValueError:
            continue
    return None


def _largest_amount_in(text: str) -> Optional[float]:
    amounts = []
    for m in _AMOUNT_RE.finditer(text):
        try:
            val = float(m.group(1).replace(',', '.'))
            if 0.01 <= val <= 99_999.99:
                amounts.append(val)
        except ValueError:
            continue
    return max(amounts) if amounts else None


# ── Date extraction ───────────────────────────────────────────────────────────

def _extract_date(lower: str) -> Tuple[str, float]:
    for pattern, fmt in _DATE_PATTERNS:
        m = pattern.search(lower)
        if not m:
            continue
        try:
            parsed, score = _parse_date_match(m.groups(), fmt)
            if parsed and parsed <= date.today():
                return parsed.isoformat(), score
        except (ValueError, OverflowError):
            continue

    # Could not find a date — return today with zero confidence
    return date.today().isoformat(), 0.0


def _parse_date_match(groups: tuple, fmt: str) -> Tuple[Optional[date], float]:
    if fmt == 'dmy4':
        return date(int(groups[2]), int(groups[1]), int(groups[0])), 0.95
    if fmt == 'ymd':
        return date(int(groups[0]), int(groups[1]), int(groups[2])), 0.95
    if fmt == 'dmy2':
        yy = int(groups[2])
        y = 2000 + yy if yy < 50 else 1900 + yy
        return date(y, int(groups[1]), int(groups[0])), 0.75
    if fmt == 'dword4':
        key = groups[1].lower()
        m_num = (_MONTH_MAP.get(key) or
                 _MONTH_MAP.get(key[:4]) or
                 _MONTH_MAP.get(key[:3]))
        if not m_num:
            return None, 0.0
        return date(int(groups[2]), m_num, int(groups[0])), 0.92
    return None, 0.0


# ── BTW number extraction ─────────────────────────────────────────────────────

def _extract_btw(text: str) -> Optional[str]:
    m = _BTW_RE.search(text)
    return f"NL{m.group(1)}B{m.group(2)}" if m else None


# ── Category inference ────────────────────────────────────────────────────────

def _infer_category(lower_text: str, supplier: str) -> str:
    combined = lower_text + ' ' + supplier.lower()
    for category, patterns in _CATEGORIES.items():
        if any(re.search(p, combined) for p in patterns):
            return category
    return 'overig'
