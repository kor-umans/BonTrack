"""
Claude vision fallback for receipt extraction.

Called from the scan route when Tesseract extraction confidence < CLAUDE_FALLBACK_THRESHOLD.
Sends the original image to Claude claude-sonnet-4-6 with a structured prompt and returns the
same dict shape as extractor.extract().

Prerequisites:
  - pip install anthropic
  - ANTHROPIC_API_KEY set in .env
"""
import re
import os
import base64
import json
import logging
from datetime import date
from typing import Optional

logger = logging.getLogger(__name__)

_MODEL = os.getenv('CLAUDE_MODEL', 'claude-sonnet-4-6')
_MAX_TOKENS = 512

_MEDIA_TYPES = {
    'jpg': 'image/jpeg', 'jpeg': 'image/jpeg',
    'png': 'image/png',  'webp': 'image/webp',
    'gif': 'image/gif',
}

# Structured extraction prompt in Dutch — minimises token usage while being precise
_PROMPT = """\
Dit is een kassabon. Extraheer de volgende velden en geef uitsluitend geldige JSON terug (geen uitleg, geen markdown).

Velden:
{
  "supplier":    "<winkelnaam of null>",
  "amount":      <eindtotaal incl. BTW als getal, of null — neem NIET het subtotaal>,
  "date":        "<datum YYYY-MM-DD of null>",
  "btw_number":  "<BTW-nummer formaat NLxxxxxxxxxBxx of null>",
  "category":    "<één van: boodschappen | restaurant | transport | kantoorbenodigdheden | utilities | kleding | gezondheidszorg | overig>",
  "confidence":  <jouw betrouwbaarheidsscore 0.0–1.0>,
  "field_scores": {
    "supplier": <0.0–1.0>,
    "amount":   <0.0–1.0>,
    "date":     <0.0–1.0>
  }
}

Regels:
- Europese bedragen: "12,50" → 12.5
- Datum op de bon leidend; als niet leesbaar → null
- Als de bon slecht leesbaar is, vul dan de velden in die wél leesbaar zijn en geef een lage confidence
"""


def extract_with_claude(image_path: str) -> Optional[dict]:
    """
    Use Claude vision to extract receipt fields from an image.

    Returns the same dict shape as extractor.extract(), plus
    `extraction_source: 'claude'`. Returns None on any failure so the
    caller can fall back to the (imperfect) Tesseract result.
    """
    try:
        import anthropic
    except ImportError:
        logger.warning('anthropic not installed — skipping Claude fallback (pip install anthropic)')
        return None

    api_key = os.getenv('ANTHROPIC_API_KEY')
    if not api_key:
        logger.debug('ANTHROPIC_API_KEY not set — Claude fallback skipped')
        return None

    ext = image_path.rsplit('.', 1)[-1].lower() if '.' in image_path else 'jpg'
    media_type = _MEDIA_TYPES.get(ext, 'image/jpeg')

    try:
        with open(image_path, 'rb') as f:
            image_b64 = base64.standard_b64encode(f.read()).decode()
    except OSError as exc:
        logger.error('Cannot read image for Claude fallback: %s', exc)
        return None

    try:
        client = anthropic.Anthropic(api_key=api_key)
        message = client.messages.create(
            model=_MODEL,
            max_tokens=_MAX_TOKENS,
            messages=[{
                'role': 'user',
                'content': [
                    {
                        'type': 'image',
                        'source': {
                            'type':       'base64',
                            'media_type': media_type,
                            'data':       image_b64,
                        },
                    },
                    {'type': 'text', 'text': _PROMPT},
                ],
            }],
        )

        raw = message.content[0].text.strip()
        # Strip markdown code fences Claude sometimes adds
        raw = re.sub(r'^```(?:json)?\s*', '', raw, flags=re.MULTILINE)
        raw = re.sub(r'\s*```\s*$',       '', raw, flags=re.MULTILINE)
        raw = raw.strip()

        parsed = json.loads(raw)
        return _normalise(parsed)

    except json.JSONDecodeError as exc:
        logger.error('Claude response is not valid JSON: %s', exc)
        return None
    except Exception as exc:
        logger.error('Claude fallback error: %s', exc)
        return None


def _normalise(parsed: dict) -> dict:
    """Convert Claude's JSON response into the canonical extractor dict shape."""
    amount = parsed.get('amount')
    if amount is not None:
        try:
            amount = round(float(str(amount).replace(',', '.')), 2)
        except (ValueError, TypeError):
            amount = None

    recv_date = parsed.get('date') or date.today().isoformat()

    # Claude returns confidence per field; derive overall as weighted average
    fs_raw = parsed.get('field_scores') or {}
    field_scores = {
        'amount':   float(fs_raw.get('amount',   parsed.get('confidence', 0.8))),
        'date':     float(fs_raw.get('date',     parsed.get('confidence', 0.8))),
        'supplier': float(fs_raw.get('supplier', parsed.get('confidence', 0.8))),
    }
    weights = {'amount': 0.40, 'date': 0.25, 'supplier': 0.35}
    overall = sum(weights[f] * field_scores[f] for f in weights)

    return {
        'supplier':          parsed.get('supplier'),
        'amount':            amount,
        'date':              recv_date,
        'btw_number':        parsed.get('btw_number'),
        'category':          parsed.get('category') or 'overig',
        'confidence':        round(overall, 3),
        'field_scores':      {k: round(v, 3) for k, v in field_scores.items()},
        'note':              '',
        'extraction_source': 'claude',
    }
