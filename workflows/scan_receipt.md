# Workflow: Bonnetje scannen en verwerken

## Doel
Een bonnetje verwerken van foto → OCR → data-extractie → opgeslagen record.

## Invoer vereist
- Afbeelding van bonnetje (JPG/PNG/WEBP, max 16 MB)
- OCR provider instelling (`OCR_PROVIDER` in `.env`)

## Stappen

### 1. Afbeelding ontvangen
- Via POST `/api/receipts/scan` met `multipart/form-data` field `image`
- Valideer extensie (jpg, jpeg, png, webp, heic, pdf)
- Sla op als `uploads/<uuid>.<ext>`

### 2. OCR uitvoeren
- Script: `backend/services/ocr.py` → `run_ocr(image_path)`
- Provider selectie: `OCR_PROVIDER` env var
  - `tesseract`: lokaal, gratis, werkt offline. Vereist Tesseract geïnstalleerd + `nld` taalpack
  - `google`: Google Cloud Vision API, hogere accuracy, vereist service account JSON
- Output: `{'text': str, 'confidence': float}` (confidence 0.0 – 1.0)

### 3. Data extractie
- Script: `backend/services/extractor.py` → `extract(raw_text)`
- Extraheert: leverancier, bedrag, datum, categorie
- Leverancier: eerste niet-numerieke regel (heuristiek)
- Bedrag: zoekt "totaal/te betalen" patronen, dan €-bedragen
- Datum: regex voor dd-mm-yyyy, yyyy-mm-dd, en Nederlandse maandnamen
- Categorie: keyword matching op leverancier/tekst

### 4. Draft opslaan in database
- Model: `backend/models/receipt.py` → `Receipt`
- Sla raw OCR tekst + confidence op voor later her-verwerken
- Status: draft (gebruiker kan velden nog aanpassen in de UI)

### 5. Gebruiker bevestigt/corrigeert
- Frontend toont pre-ingevuld formulier
- Gebruiker past aan indien nodig
- POST `/api/receipts` met corrected JSON → record bijwerken

### 6. Export (optioneel)
- Script: `backend/services/export.py` → `receipts_to_excel(receipts)`
- GET `/api/receipts/export?month=YYYY-MM` → download .xlsx

## Foutafhandeling
- OCR mislukt: geef lege velden terug, laat gebruiker handmatig invullen
- Tesseract niet geïnstalleerd: duidelijke foutmelding in response
- Google Vision credentials ontbreken: automatisch fallback naar Tesseract

## Bekende beperkingen & aandachtspunten
- Tesseract accuracy op bonnetjes: ~60–80%. Verkreukeld of donker papier geeft slechtere resultaten
- Leverancier extractie is heuristisch — verbeter door eerste regel te nemen na koptekst-filtering
- Bedrag extractie neemt de *laatste* match van "totaal"-patronen (dat is veelal het totaalbedrag na BTW)
- Afbeeldingen worden lokaal opgeslagen; migreer `UPLOAD_FOLDER` naar S3 via `boto3` wanneer schaling nodig is

## Toekomstige verbeteringen
- [ ] LLM-gebaseerde extractie (Claude API) voor hogere nauwkeurigheid
- [ ] S3 image storage (vervang `uploads/` door `boto3.upload_fileobj`)
- [ ] BTW-bedrag extractie
- [ ] Multi-page PDF support
