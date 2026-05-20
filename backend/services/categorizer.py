"""
Receipt categorization with Belgian BTW deductibility rules.

Uses fuzzy matching (thefuzz + rapidfuzz backend) so OCR errors and spelling
variants still land on the correct category:
  "Mc Donald" → McDonald's → restaurant (69% aftrekbaar)
  "SHELL" / "Shel" → Shell → brandstof (75% aftrekbaar)

Entry point:  categorize(supplier_name) → dict
Standalone:   categorize_from_text(full_ocr_text) → dict  (keyword fallback)
"""
import re
import warnings
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Minimum fuzzy score (0–100) to accept a store match
_FUZZY_THRESHOLD = 72

# ── Category definitions ───────────────────────────────────────────────────────
# Keys are the canonical category identifiers used throughout the app.
# Each entry has:
#   stores        — known store/chain names for fuzzy matching
#   keywords      — OCR-text keywords as fallback (no supplier needed)
#   deductible    — True | False | None (unknown)
#   deductible_pct— 0–100 or None
#   deductible_rule — short fiscal rule label
#   education     — human-readable explanation shown to the user

CATEGORIES: dict[str, dict] = {
    'brandstof': {
        'label': 'Brandstof',
        'stores': [
            'Shell', 'Q8', 'TotalEnergies', 'Total', 'Esso', 'BP',
            'Texaco', 'Tango', 'Tinq', 'Octa+', 'Lukoil', 'Gulf',
            'Repsol', 'Argos', 'Maes Energie',
        ],
        'keywords': ['tankstation', 'brandstof', 'diesel', 'benzine', 'fuel', 'petrol', 'lpg'],
        'deductible': True,
        'deductible_pct': 75,
        'deductible_rule': '75% aftrekbaar (art. 66 WIB92)',
        'btw_deductible': False,
        'education': (
            'Brandstofkosten zijn voor 75% aftrekbaar als beroepskost '
            '(forfait voor gemengd professioneel/privé gebruik). '
            'Het BTW-gedeelte is NIET recupereerbaar voor een wagen met >50% privégebruik. '
            'Bewaar alle tankbeurten — ze vormen het bewijs voor de belastingaangifte.'
        ),
    },
    'restaurant': {
        'label': 'Restaurant',
        'stores': [
            "McDonald's", 'McDonalds', 'Quick', 'Burger King', 'BurgerKing',
            'Subway', 'KFC', 'Pizza Hut', 'PizzaHut', "Domino's", 'Dominos',
            'New York Pizza', 'Starbucks', 'Panos', 'Exki', 'Lunch Garden',
            'Le Pain Quotidien', 'Frituur', 'Taverne',
        ],
        'keywords': ['restaurant', 'café', 'brasserie', 'bistro', 'taverne', 'frituur',
                     'horeca', 'menu', 'lunch', 'diner'],
        'deductible': True,
        'deductible_pct': 69,
        'deductible_rule': '69% aftrekbaar (restaurantkosten)',
        'btw_deductible': False,
        'education': (
            'Restaurantkosten zijn voor 69% aftrekbaar als beroepskost. '
            'Noteer op de bon de zakelijke reden en de naam van de relatie/klant — '
            'dit is vereist door de fiscus. '
            'Let op: het BTW-gedeelte van restaurantkosten is NIET recupereerbaar, '
            'ook niet voor BTW-plichtige ondernemingen.'
        ),
    },
    'levensmiddelen': {
        'label': 'Levensmiddelen',
        'stores': [
            'Delhaize', 'Carrefour', 'Lidl', 'Aldi', 'Colruyt', 'Albert Heijn',
            'Jumbo', 'Spar', 'Cora', 'Match', 'Intermarché', 'Okay', 'Proxy',
            'Netto', 'Deen', 'Plus', 'Hoogvliet', 'Boni', 'Vomar',
        ],
        'keywords': ['supermarkt', 'supermarket', 'grocery', 'voeding', 'boodschappen',
                     'épicerie', 'alimentation'],
        'deductible': False,
        'deductible_pct': 0,
        'deductible_rule': 'Niet aftrekbaar (privé-levensmiddelen)',
        'btw_deductible': False,
        'education': (
            'Dit bonnetje is waarschijnlijk NIET aftrekbaar omdat levensmiddelen '
            'privé-uitgaven zijn. '
            'Uitzondering: je bent actief in de horeca of voedingssector en '
            'de aankoop is aantoonbaar bestemd voor professioneel gebruik '
            '(klantreceptie, personeelsmaaltijden op de werkplaats).'
        ),
    },
    'kantoormateriaal': {
        'label': 'Kantoormateriaal',
        'stores': [
            'Media Markt', 'Mediamarkt', 'MediaMarkt', 'Krëfel', 'Krefel', 'Kréfel',
            'Saturn', 'BCC', 'Coolblue', 'Fnac', 'Office Depot', 'Staples',
            'Buromarket', 'Viking', 'Bruna', 'Hema', 'Bol.com',
        ],
        'keywords': ['kantoor', 'office', 'bureau', 'printer', 'computer', 'laptop',
                     'toner', 'papier', 'cartridge', 'software'],
        'deductible': True,
        'deductible_pct': 100,
        'deductible_rule': '100% aftrekbaar (kantoormateriaal)',
        'btw_deductible': True,
        'education': (
            'Kantoormateriaal en professionele elektronische apparatuur zijn '
            'volledig aftrekbaar als beroepskost. '
            'Voor dure items (> €1.000 excl. BTW) geldt meerjarige afschrijving. '
            'BTW is volledig recupereerbaar mits professioneel gebruik.'
        ),
    },
    'bouw_materiaal': {
        'label': 'Bouw / Materiaal',
        'stores': [
            'Brico', 'Gamma', 'Leroy Merlin', 'LeroyMerlin', 'Hubo',
            'Bouwmaat', 'Fixami', 'Praxis', 'Bauhaus', 'Action', 'Intratuin',
        ],
        'keywords': ['bouw', 'renovatie', 'materiaal', 'gereedschap', 'doe-het-zelf',
                     'sanitair', 'elektriciteit', 'verf', 'hout'],
        'deductible': True,
        'deductible_pct': 100,
        'deductible_rule': '100% aftrekbaar (professioneel gebruik)',
        'btw_deductible': True,
        'education': (
            'Bouw- en renovatiemateriaal zijn volledig aftrekbaar als ze gebruikt worden '
            'voor professionele doeleinden (bedrijfspand, renovatie beroepslokalen). '
            'Privé-aankopen voor de eigen woning zijn NIET aftrekbaar. '
            'Zorg voor een duidelijke professionele bestemming op de aankoopbon.'
        ),
    },
    'kleding': {
        'label': 'Kleding',
        'stores': [
            'H&M', 'Zara', 'Primark', 'C&A', 'Uniqlo', 'Only', 'Jack & Jones',
            'Mango', 'Esprit', 'G-Star', 'ZEB', 'Torfs', 'Shoe Discount',
            'JBC', 'Kiabi', 'Brantano',
        ],
        'keywords': ['kleding', 'mode', 'fashion', 'schoenen', 'shoes', 'confectie',
                     'lingerie', 'sport', 'jeans', 'vest'],
        'deductible': False,
        'deductible_pct': 0,
        'deductible_rule': 'Niet aftrekbaar (privékleding)',
        'btw_deductible': False,
        'education': (
            'Dit bonnetje is waarschijnlijk NIET aftrekbaar omdat kleding '
            'privé-uitgaven zijn, tenzij het werkkleding is met verplicht logo '
            'of beschermende uitrusting (veiligheidsschoenen, werkbroek, helm). '
            'Representatieve kleding (pak, kostuum) wordt door de Belgische fiscus '
            'zelden aanvaard als beroepskost.'
        ),
    },
    'telecom': {
        'label': 'Telecom',
        'stores': [
            'Proximus', 'Telenet', 'Orange', 'Base', 'VOO', 'EDPnet',
            'Scarlet', 'Mobile Vikings', 'Lycamobile', 'Simyo', 'Join Experience',
            'KPN', 'T-Mobile', 'Vodafone', 'Ziggo',
        ],
        'keywords': ['telecom', 'telefoon', 'internet', 'gsm', 'abonnement',
                     'download', 'upload', 'fiber', 'wifi', 'sim'],
        'deductible': True,
        'deductible_pct': 75,
        'deductible_rule': '75% aftrekbaar (forfait gemengd gebruik)',
        'btw_deductible': True,
        'education': (
            'Telefoon- en internetkosten zijn voor 75% aftrekbaar als beroepskost '
            '(forfait gemengd privé/professioneel gebruik). '
            'Bij bewezen 100% professioneel gebruik kan het volledige bedrag afgetrokken worden — '
            'voeg een onderbouwde motivatie toe aan je boekhouding. '
            'BTW op professioneel telecomgebruik is recupereerbaar.'
        ),
    },
    'transport': {
        'label': 'Transport',
        'stores': [
            'NMBS', 'NS', 'De Lijn', 'MIVB', 'TEC', 'Uber', 'Lyft',
            'Taxi', 'Brussels Airlines', 'Ryanair', 'easyJet', 'Thalys',
            'Eurostar', 'Flixbus', 'Parking',
        ],
        'keywords': ['trein', 'bus', 'tram', 'metro', 'taxi', 'vlucht', 'vliegtuig',
                     'parking', 'toll', 'tol', 'autosnelweg', 'ferry'],
        'deductible': True,
        'deductible_pct': 100,
        'deductible_rule': '100% aftrekbaar (professionele verplaatsing)',
        'btw_deductible': True,
        'education': (
            'Professionele verplaatsingskosten zijn volledig aftrekbaar. '
            'Bewaar naast de bon ook het bewijs van de professionele reden '
            '(klantbezoek, opleiding, vergadering). '
            'Woon-werkverkeer met openbaar vervoer is volledig aftrekbaar; '
            'met de wagen geldt een forfait van €0,15/km.'
        ),
    },
    'gezondheidszorg': {
        'label': 'Gezondheidszorg',
        'stores': [
            'Apotheek', 'Pharmacie', 'Etos', 'Kruidvat', 'Di', 'Newpharma',
            'Farmaline', 'Medi-Market',
        ],
        'keywords': ['apotheek', 'pharmacie', 'geneesmiddel', 'dokter', 'arts',
                     'ziekenhuis', 'kliniek', 'tandarts', 'optiek'],
        'deductible': False,
        'deductible_pct': 0,
        'deductible_rule': 'Niet aftrekbaar (privégezondheid)',
        'btw_deductible': False,
        'education': (
            'Medische kosten zijn doorgaans privé-uitgaven en niet aftrekbaar '
            'als beroepskost. '
            'Uitzondering: de werkgever vergoedt medische kosten als extra-legaal '
            'voordeel, of je hebt een specifieke beroepsziekte. '
            'Vergeet niet: medische kosten kunnen wel fiscaal verrekend worden '
            'via de belastingaangifte als ziektekosten.'
        ),
    },
}

# Returned when no category can be matched
_UNKNOWN_RESULT = {
    'category': 'overig',
    'label': 'Overig',
    'deductible': None,
    'deductible_pct': None,
    'deductible_rule': 'Onbekend — raadpleeg uw boekhouder',
    'btw_deductible': None,
    'education': (
        'De aftrekbaarheid van dit bonnetje kon niet automatisch bepaald worden. '
        'Raadpleeg uw boekhouder voor de correcte fiscale behandeling.'
    ),
    'match_score': 0,
    'matched_store': None,
}

# ── Lazy-loaded lookup table (store name → category key) ─────────────────────
_store_index: dict[str, str] = {}
_store_names: list[str] = []


def _build_index() -> None:
    global _store_index, _store_names
    if _store_index:
        return
    for cat_key, cat in CATEGORIES.items():
        for store in cat['stores']:
            _store_index[store] = cat_key
    _store_names = list(_store_index.keys())


# ── Public interface ──────────────────────────────────────────────────────────

def categorize(supplier: Optional[str]) -> dict:
    """
    Categorize a receipt by supplier name.

    Uses fuzzy token-sort matching so OCR errors and spacing variants
    still produce correct results. Falls back to keyword matching if
    no fuzzy match exceeds the threshold.

    Returns a dict with: category, label, deductible, deductible_pct,
    deductible_rule, btw_deductible, education, match_score, matched_store.
    """
    if not supplier or not supplier.strip():
        return _UNKNOWN_RESULT.copy()

    _build_index()
    supplier_clean = supplier.strip()

    # ── Fuzzy match ───────────────────────────────────────────────────────────
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            from thefuzz import fuzz, process as fuzz_process

        result = fuzz_process.extractOne(
            supplier_clean,
            _store_names,
            scorer=fuzz.token_sort_ratio,
            score_cutoff=_FUZZY_THRESHOLD,
        )
        if result:
            matched_store, score = result[0], result[1]
            cat_key = _store_index[matched_store]
            return _build_result(cat_key, score, matched_store)

    except ImportError:
        logger.warning('thefuzz not installed — falling back to keyword matching')

    # ── Keyword fallback ──────────────────────────────────────────────────────
    lower = supplier_clean.lower()
    for cat_key, cat in CATEGORIES.items():
        if any(kw in lower for kw in cat['keywords']):
            return _build_result(cat_key, score=50, matched_store=None)
        # Also try simple substring match against store names
        if any(store.lower() in lower or lower in store.lower()
               for store in cat['stores'] if len(store) > 3):
            return _build_result(cat_key, score=65, matched_store=None)

    return _UNKNOWN_RESULT.copy()


def categorize_from_text(ocr_text: Optional[str]) -> dict:
    """
    Keyword-based categorization when no clean supplier name is available.
    Lower confidence than categorize() but works on raw OCR output.
    """
    if not ocr_text:
        return _UNKNOWN_RESULT.copy()

    lower = ocr_text.lower()
    for cat_key, cat in CATEGORIES.items():
        if any(kw in lower for kw in cat['keywords']):
            return _build_result(cat_key, score=40, matched_store=None)

    return _UNKNOWN_RESULT.copy()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _build_result(cat_key: str, score: int, matched_store: Optional[str]) -> dict:
    cat = CATEGORIES[cat_key]
    return {
        'category':       cat_key,
        'label':          cat['label'],
        'deductible':     cat['deductible'],
        'deductible_pct': cat['deductible_pct'],
        'deductible_rule':cat['deductible_rule'],
        'btw_deductible': cat['btw_deductible'],
        'education':      cat['education'],
        'match_score':    score,
        'matched_store':  matched_store,
    }
