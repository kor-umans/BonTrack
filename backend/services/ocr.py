"""
OCR pipeline for receipt images.

Strategy:
  1. Apply EXIF orientation correction and Tesseract OSD-based rotation.
  2. Run Tesseract with "standard" preprocessing (equalize + contrast + unsharp mask).
  3. If confidence < CONFIDENCE_THRESHOLD, retry with binarize and denoise variants;
     keep whichever variant produced the highest confidence.
  4. Return raw text + per-word bounding-box data for the extractor's font-size heuristic.

Google Vision is available as an alternative provider via OCR_PROVIDER=google.
"""
import os
import re
import logging

logger = logging.getLogger(__name__)

# If overall Tesseract word confidence stays below this, alternative preprocessings are tried.
_CONF_THRESHOLD = float(os.getenv('OCR_CONFIDENCE_THRESHOLD', '0.65'))


# ── Public interface ──────────────────────────────────────────────────────────

def run_ocr(image_path: str) -> dict:
    """
    Returns:
        text        (str)   — full OCR text
        confidence  (float) — average word confidence 0–1
        word_data   (list)  — [{text, conf, left, top, width, height}] for extractor
        source      (str)   — 'tesseract' | 'google'
    """
    provider = os.getenv('OCR_PROVIDER', 'tesseract')
    if provider == 'google' and not os.getenv('GOOGLE_APPLICATION_CREDENTIALS'):
        logger.warning('Google Vision credentials missing — falling back to Tesseract')
        provider = 'tesseract'

    if provider == 'google':
        return _google_vision(image_path)
    return _tesseract(image_path)


# ── Tesseract ─────────────────────────────────────────────────────────────────

def _tesseract(image_path: str) -> dict:
    try:
        from PIL import Image
        import pytesseract  # noqa: F401 (import check)
    except ImportError:
        raise RuntimeError('pytesseract/pillow not installed. Run: pip install pytesseract pillow')

    try:
        img = Image.open(image_path)
        img = _auto_orient(img)

        langs = 'nld+eng' if _lang_available('nld') else 'eng'
        cfg = '--oem 3 --psm 6'

        result = _run_on(_preprocess_standard(img), langs, cfg)

        if result['confidence'] < _CONF_THRESHOLD:
            for variant_fn in (_preprocess_binarize, _preprocess_denoise):
                candidate = _run_on(variant_fn(img), langs, cfg)
                if candidate['confidence'] > result['confidence']:
                    result = candidate
                    logger.debug('Better result with %s (conf=%.2f)', variant_fn.__name__, result['confidence'])

        result['source'] = 'tesseract'
        return result

    except Exception as exc:
        logger.error('Tesseract error: %s', exc)
        raise


def _run_on(img, langs: str, cfg: str) -> dict:
    import pytesseract

    data = pytesseract.image_to_data(img, lang=langs, config=cfg, output_type=pytesseract.Output.DICT)

    word_data = []
    confs = []
    for i in range(len(data['text'])):
        # level 5 = individual words
        if data['level'][i] == 5 and data['text'][i].strip():
            c = int(data['conf'][i])
            if c > 0:
                confs.append(c)
                word_data.append({
                    'text':   data['text'][i],
                    'conf':   c / 100.0,
                    'left':   data['left'][i],
                    'top':    data['top'][i],
                    'width':  data['width'][i],
                    'height': data['height'][i],
                })

    text = pytesseract.image_to_string(img, lang=langs, config=cfg)
    confidence = (sum(confs) / len(confs)) / 100.0 if confs else 0.0
    return {'text': text, 'confidence': round(confidence, 3), 'word_data': word_data}


# ── Image preprocessing variants ─────────────────────────────────────────────

def _auto_orient(img):
    """Fix EXIF orientation then ask Tesseract OSD for rotation angle."""
    from PIL import Image, ImageOps
    import pytesseract

    img = ImageOps.exif_transpose(img)

    try:
        gray = img.convert('L')
        w, h = gray.size
        if w < 600:
            gray = gray.resize((w * 2, h * 2), Image.LANCZOS)
        osd = pytesseract.image_to_osd(gray, config='--psm 0 -c min_characters_to_try=5')
        m = re.search(r'Rotate:\s*(\d+)', osd)
        if m:
            angle = int(m.group(1))
            if angle in (90, 180, 270):
                img = img.rotate(-angle, expand=True)
    except Exception:
        pass  # OSD fails on very sparse text — not critical

    return img


def _preprocess_standard(img):
    """Grayscale → upscale → equalize → contrast → unsharp mask.
    Best for normal phone photos with decent lighting."""
    from PIL import Image, ImageOps, ImageFilter, ImageEnhance

    img = img.convert('L')
    w, h = img.size
    if w < 1000:
        scale = 1000 / w
        img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)

    img = ImageOps.equalize(img)
    img = ImageEnhance.Contrast(img).enhance(1.8)
    img = img.filter(ImageFilter.UnsharpMask(radius=1, percent=150, threshold=3))
    return img


def _preprocess_binarize(img):
    """Denoise → equalize → mean-threshold binarize.
    Best for high-contrast receipts with background noise."""
    from PIL import Image, ImageOps, ImageFilter, ImageStat

    img = img.convert('L')
    w, h = img.size
    if w < 1000:
        scale = 1000 / w
        img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)

    img = img.filter(ImageFilter.MedianFilter(3))
    img = ImageOps.equalize(img)

    stat = ImageStat.Stat(img)
    threshold = int(stat.mean[0] * 1.1)  # slightly above mean → keep dark text
    img = img.point(lambda x: 255 if x > threshold else 0)
    return img


def _preprocess_denoise(img):
    """Double median filter → equalize → strong contrast → sharpen.
    Best for grainy or blurry shots."""
    from PIL import Image, ImageOps, ImageFilter, ImageEnhance

    img = img.convert('L')
    w, h = img.size
    if w < 1000:
        scale = 1000 / w
        img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)

    img = img.filter(ImageFilter.MedianFilter(3))
    img = img.filter(ImageFilter.MedianFilter(3))
    img = ImageOps.equalize(img)
    img = ImageEnhance.Contrast(img).enhance(2.2)
    img = img.filter(ImageFilter.SHARPEN)
    return img


# ── Google Vision ─────────────────────────────────────────────────────────────

def _google_vision(image_path: str) -> dict:
    try:
        from google.cloud import vision
    except ImportError:
        raise RuntimeError('google-cloud-vision not installed. Run: pip install google-cloud-vision')

    try:
        client = vision.ImageAnnotatorClient()
        with open(image_path, 'rb') as f:
            content = f.read()

        response = client.text_detection(image=vision.Image(content=content))

        if response.error.message:
            raise RuntimeError(f'Vision API error: {response.error.message}')

        full = response.full_text_annotation
        if not full.text:
            return {'text': '', 'confidence': 0.0, 'word_data': [], 'source': 'google'}

        confs = [block.confidence for page in full.pages for block in page.blocks]
        avg_conf = sum(confs) / len(confs) if confs else 0.5

        return {
            'text': full.text,
            'confidence': round(avg_conf, 3),
            'word_data': [],  # Vision API word positions not mapped here yet
            'source': 'google',
        }

    except Exception as exc:
        logger.error('Google Vision error: %s', exc)
        raise


def _lang_available(lang: str) -> bool:
    try:
        import pytesseract
        return lang in pytesseract.get_languages()
    except Exception:
        return False
