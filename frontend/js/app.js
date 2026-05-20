/**
 * Main app controller — routing, event wiring, state management.
 */
const App = (() => {
  let currentPage = 'scan';
  let capturedBlob = null;
  let capturedReceiptId = null;
  let supplierDebounceTimer = null;

  // ── Routing ──────────────────────────────────────────────────────────────

  function showPage(name) {
    document.querySelectorAll('.page').forEach((p) => p.classList.add('hidden'));
    const page = document.getElementById(`page-${name}`);
    if (page) {
      page.classList.remove('hidden');
      page.classList.add('slide-up');
      setTimeout(() => page.classList.remove('slide-up'), 300);
    }

    document.querySelectorAll('.nav-btn').forEach((btn) => {
      const active = btn.dataset.page === name;
      btn.classList.toggle('text-brand', active);
      btn.classList.toggle('text-slate-500', !active);
    });

    currentPage = name;
    if (name === 'history') {
      // Pre-fill the month filter with the current month on first open
      const monthInput = document.getElementById('export-month');
      if (monthInput && !monthInput.value) {
        monthInput.value = new Date().toISOString().slice(0, 7);
      }
      loadHistory();
    }
  }

  // ── Toast ────────────────────────────────────────────────────────────────

  function showToast(message, type = 'success') {
    const toast = document.getElementById('toast');
    toast.textContent = message;
    toast.className = toast.className.replace(/bg-\S+/g, '');
    const colorMap = { success: 'bg-emerald-600', error: 'bg-red-600', info: 'bg-brand' };
    toast.classList.add(colorMap[type] || 'bg-brand');
    toast.classList.remove('hidden');
    setTimeout(() => toast.classList.add('hidden'), 3000);
  }

  // ── Scan page ────────────────────────────────────────────────────────────

  function setProcessing(active, label = 'Verwerken...') {
    const state = document.getElementById('processing-state');
    document.getElementById('processing-label').textContent = label;
    state.classList.toggle('hidden', !active);
    if (active) document.getElementById('controls-captured').classList.add('hidden');
  }

  async function handleScan() {
    if (!capturedBlob) return;

    if (!navigator.onLine) {
      try {
        await PWA.enqueueUpload(capturedBlob, 'receipt.jpg');
        showToast('Offline — bonnetje bewaard voor later', 'info');
      } catch (_) {
        showToast('Offline en opslaan mislukt', 'error');
      }
      Camera.reset();
      capturedBlob = null;
      return;
    }

    setProcessing(true, 'OCR uitvoeren...');
    try {
      const result = await Uploader.scanReceipt(capturedBlob);
      // Update usage bar if the server returned usage info
      if (result.usage && typeof Account !== 'undefined') {
        Account.renderUsage(result.usage);
      }
      showScanResult(result);
    } catch (err) {
      // Monthly limit reached — show upgrade modal
      if (err.code === 'monthly_limit_reached' || err.message === 'monthly_limit_reached') {
        if (typeof Account !== 'undefined') Account.showUpgradeModal();
        return;
      }
      // Went offline mid-request — queue for retry
      if (!navigator.onLine || err.message.match(/503|network|fetch/i)) {
        try {
          await PWA.enqueueUpload(capturedBlob, 'receipt.jpg');
          showToast('Offline — bonnetje bewaard voor later', 'info');
          Camera.reset();
          capturedBlob = null;
        } catch (_) {
          showToast(`Scan mislukt: ${err.message}`, 'error');
        }
      } else {
        showToast(`Scan mislukt: ${err.message}`, 'error');
      }
    } finally {
      setProcessing(false);
    }
  }

  function showScanResult(result) {
    fillResultForm(result);
    capturedReceiptId = result.id || null;
    showPage('result');
  }

  // ── Result form ───────────────────────────────────────────────────────────

  function fillResultForm(data) {
    document.getElementById('field-supplier').value = data.supplier || '';
    document.getElementById('field-amount').value   = data.amount != null ? data.amount : '';
    document.getElementById('field-date').value     = data.date || new Date().toISOString().slice(0, 10);
    document.getElementById('field-category').value = data.category || '';
    document.getElementById('field-note').value     = data.note || '';

    // OCR confidence bar
    if (data.confidence != null) {
      const bar  = document.getElementById('confidence-bar');
      const fill = document.getElementById('confidence-fill');
      const val  = document.getElementById('confidence-value');
      bar.classList.remove('hidden');
      const pct = Math.round(data.confidence * 100);
      fill.style.width = `${pct}%`;
      val.textContent = `${pct}%`;
      fill.className = fill.className.replace(/bg-\S+/g, '');
      fill.classList.add(pct >= 70 ? 'bg-emerald-500' : pct >= 40 ? 'bg-yellow-500' : 'bg-red-500');
    }

    // Deductibility card
    if (data.deductibility) {
      fillDeductibility(data.deductibility);
    }
  }

  // ── Deductibility card ────────────────────────────────────────────────────

  let educationExpanded = false;

  function fillDeductibility(d) {
    const card      = document.getElementById('deductibility-card');
    const icon      = document.getElementById('deduct-icon');
    const label     = document.getElementById('deduct-label');
    const pctBadge  = document.getElementById('deduct-pct');
    const btwBadge  = document.getElementById('deduct-btw');
    const rule      = document.getElementById('deduct-rule');
    const education = document.getElementById('deduct-education');
    const matchEl   = document.getElementById('deduct-match');
    const matchTxt  = document.getElementById('deduct-match-text');

    if (!d) { card.classList.add('hidden'); return; }

    card.classList.remove('hidden');

    // Reset education expand state
    educationExpanded = false;
    education.classList.remove('line-clamp-none');
    education.classList.add('line-clamp-2');
    document.getElementById('deduct-toggle-label').textContent = 'Meer lezen';
    document.getElementById('deduct-toggle-icon').style.transform = '';

    const isDeductible  = d.deductible === true;
    const isUnknown     = d.deductible === null || d.deductible === undefined;
    const isNotDeductible = d.deductible === false;

    // Card background + border colour
    card.className = card.className.replace(/bg-\S+\/\d+|border-\S+/g, '').trim();
    if (isDeductible) {
      card.classList.add('bg-emerald-900/30', 'border-emerald-700/60');
    } else if (isNotDeductible) {
      card.classList.add('bg-red-900/30', 'border-red-700/60');
    } else {
      card.classList.add('bg-slate-800/60', 'border-slate-600');
    }

    // Icon
    icon.innerHTML = isDeductible
      ? `<svg class="w-5 h-5 text-emerald-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
           <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M5 13l4 4L19 7"/>
         </svg>`
      : isNotDeductible
      ? `<svg class="w-5 h-5 text-red-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
           <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M6 18L18 6M6 6l12 12"/>
         </svg>`
      : `<svg class="w-5 h-5 text-slate-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
           <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8.228 9c.549-1.165 2.03-2 3.772-2 2.21 0 4 1.343 4 3 0 1.4-1.278 2.575-3.006 2.907-.542.104-.994.54-.994 1.093m0 3h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/>
         </svg>`;
    icon.className = icon.className.replace(/bg-\S+/g, '').trim();
    icon.classList.add(
      'w-10', 'h-10', 'rounded-xl', 'flex', 'items-center', 'justify-center', 'shrink-0', 'mt-0.5',
      isDeductible ? 'bg-emerald-800/60' : isNotDeductible ? 'bg-red-800/60' : 'bg-slate-700',
    );

    // Label
    label.textContent = isDeductible ? 'Aftrekbaar' : isNotDeductible ? 'Niet aftrekbaar' : 'Onbekend';
    label.className = `font-semibold text-sm ${isDeductible ? 'text-emerald-300' : isNotDeductible ? 'text-red-300' : 'text-slate-300'}`;

    // Percentage badge
    if (d.deductible_pct != null && d.deductible_pct > 0) {
      pctBadge.textContent = `${d.deductible_pct}%`;
      pctBadge.className = `text-xs font-bold px-2 py-0.5 rounded-full ${
        isDeductible ? 'bg-emerald-700/60 text-emerald-200' : 'bg-slate-700 text-slate-300'
      }`;
      pctBadge.classList.remove('hidden');
    } else {
      pctBadge.classList.add('hidden');
    }

    // BTW recupereerbaar badge
    if (d.btw_deductible === true) {
      btwBadge.classList.remove('hidden');
    } else {
      btwBadge.classList.add('hidden');
    }

    // Rule + education
    rule.textContent      = d.deductible_rule || '';
    education.textContent = d.education || '';

    // Match info
    if (d.matched_store && d.match_score >= 72) {
      matchEl.classList.remove('hidden');
      matchTxt.textContent = `Herkend als "${d.matched_store}" (score ${d.match_score}%)`;
    } else {
      matchEl.classList.add('hidden');
    }
  }

  // ── Live re-categorize on supplier input ──────────────────────────────────

  async function refreshCategoryFromSupplier(supplierValue) {
    if (!supplierValue.trim()) return;
    try {
      const data = await Uploader.categorizeSupplier(supplierValue);
      // Update the category select to match the new result
      const sel = document.getElementById('field-category');
      if (data.category && data.category !== 'overig') sel.value = data.category;
      fillDeductibility(data);
    } catch (_) { /* silent — network error on live re-categorize is non-critical */ }
  }

  // ── History page ──────────────────────────────────────────────────────────

  // Label map for history list chips
  const CATEGORY_LABELS = {
    brandstof: 'Brandstof', restaurant: 'Restaurant', levensmiddelen: 'Levensmiddelen',
    kantoormateriaal: 'Kantoormateriaal', bouw_materiaal: 'Bouw/Materiaal',
    kleding: 'Kleding', telecom: 'Telecom', transport: 'Transport',
    gezondheidszorg: 'Gezondheidszorg', overig: 'Overig',
  };

  async function loadHistory() {
    const list  = document.getElementById('receipt-list');
    const empty = document.getElementById('empty-state');

    try {
      const data     = await Uploader.listReceipts();
      const receipts = data.receipts || [];

      const now = new Date();
      const thisMonth = receipts.filter((r) => {
        const d = new Date(r.date);
        return d.getMonth() === now.getMonth() && d.getFullYear() === now.getFullYear();
      });
      const total = thisMonth.reduce((s, r) => s + (parseFloat(r.amount) || 0), 0);
      document.getElementById('stat-total').textContent = `€${total.toFixed(2).replace('.', ',')}`;
      document.getElementById('stat-count').textContent = receipts.length;

      list.querySelectorAll('.receipt-item').forEach((el) => el.remove());
      empty.classList.toggle('hidden', receipts.length > 0);

      receipts.forEach((r) => {
        const el = document.createElement('div');
        el.className = 'receipt-item bg-slate-800 rounded-2xl p-4 flex items-center gap-3';
        el.innerHTML = `
          <div class="w-10 h-10 rounded-xl bg-slate-700 flex items-center justify-center shrink-0">
            <svg class="w-5 h-5 text-slate-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2
                   M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2"/>
            </svg>
          </div>
          <div class="flex-1 min-w-0">
            <div class="font-medium text-sm truncate">${r.supplier || 'Onbekend'}</div>
            <div class="text-xs text-slate-400">
              ${r.date || ''} · ${CATEGORY_LABELS[r.category] || r.category || 'Overig'}
            </div>
          </div>
          <div class="text-right shrink-0">
            <div class="font-bold text-brand">
              €${parseFloat(r.amount || 0).toFixed(2).replace('.', ',')}
            </div>
          </div>
        `;
        list.appendChild(el);
      });
    } catch (err) {
      showToast(`Kan geschiedenis niet laden: ${err.message}`, 'error');
    }
  }

  // ── Event listeners ───────────────────────────────────────────────────────

  function init() {
    // Nav
    document.querySelectorAll('.nav-btn').forEach((btn) => {
      btn.addEventListener('click', () => showPage(btn.dataset.page));
    });
    document.getElementById('btn-history').addEventListener('click', () => showPage('history'));
    document.getElementById('btn-back-to-scan').addEventListener('click', () => {
      Camera.reset();
      capturedBlob = null;
      showPage('scan');
    });
    document.getElementById('btn-back-from-history').addEventListener('click', () => showPage('scan'));

    // Camera
    document.getElementById('btn-camera').addEventListener('click', () => Camera.start());
    document.getElementById('btn-cancel-camera').addEventListener('click', () => Camera.reset());
    document.getElementById('btn-capture').addEventListener('click', () => {
      capturedBlob = Camera.dataUrlToBlob(Camera.capture());
    });

    // File upload
    document.getElementById('btn-upload').addEventListener('click', () => {
      document.getElementById('file-input').click();
    });
    document.getElementById('file-input').addEventListener('change', (e) => {
      const file = e.target.files[0];
      if (!file) return;
      capturedBlob = file;
      const reader = new FileReader();
      reader.onload = (ev) => Camera.showPreview(ev.target.result);
      reader.readAsDataURL(file);
      e.target.value = '';
    });

    // Retake / Scan
    document.getElementById('btn-retake').addEventListener('click', () => {
      Camera.reset();
      capturedBlob = null;
    });
    document.getElementById('btn-scan').addEventListener('click', handleScan);

    // Live re-categorize when user edits the supplier field
    document.getElementById('field-supplier').addEventListener('input', (e) => {
      clearTimeout(supplierDebounceTimer);
      supplierDebounceTimer = setTimeout(
        () => refreshCategoryFromSupplier(e.target.value),
        600, // debounce — don't fire on every keystroke
      );
    });

    // Education text expand/collapse
    document.getElementById('deduct-toggle').addEventListener('click', () => {
      educationExpanded = !educationExpanded;
      const edu    = document.getElementById('deduct-education');
      const lbl    = document.getElementById('deduct-toggle-label');
      const icon   = document.getElementById('deduct-toggle-icon');
      if (educationExpanded) {
        edu.classList.remove('line-clamp-2');
        edu.classList.add('line-clamp-none');
        lbl.textContent = 'Minder tonen';
        icon.style.transform = 'rotate(180deg)';
      } else {
        edu.classList.add('line-clamp-2');
        edu.classList.remove('line-clamp-none');
        lbl.textContent = 'Meer lezen';
        icon.style.transform = '';
      }
    });

    // Save receipt
    document.getElementById('result-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const payload = {
        id:       capturedReceiptId,
        supplier: document.getElementById('field-supplier').value,
        amount:   parseFloat(document.getElementById('field-amount').value) || 0,
        date:     document.getElementById('field-date').value,
        category: document.getElementById('field-category').value,
        note:     document.getElementById('field-note').value,
      };
      try {
        await Uploader.saveReceipt(payload);
        showToast('Bonnetje opgeslagen!');
        Camera.reset();
        capturedBlob = null;
        showPage('history');
      } catch (err) {
        showToast(`Opslaan mislukt: ${err.message}`, 'error');
      }
    });

    // Export panel toggle
    document.getElementById('btn-toggle-export').addEventListener('click', () => {
      const panel   = document.getElementById('export-panel');
      const chevron = document.getElementById('export-toggle-chevron');
      const open    = panel.classList.toggle('hidden');
      chevron.style.transform = open ? '' : 'rotate(180deg)';
    });

    // Helper: read current filter values from the export panel
    function exportParams() {
      const month    = document.getElementById('export-month')?.value    || '';
      const category = document.getElementById('export-category')?.value || '';
      const p = {};
      if (month)    p.month    = month;
      if (category) p.category = category;
      return p;
    }

    // Excel
    document.getElementById('btn-export-excel').addEventListener('click', async () => {
      try {
        await Uploader.exportExcel(exportParams());
        showToast('Excel gedownload!');
      } catch (err) {
        showToast(`Export mislukt: ${err.message}`, 'error');
      }
    });

    // PDF
    document.getElementById('btn-export-pdf').addEventListener('click', async () => {
      showToast('PDF wordt gegenereerd...', 'info');
      try {
        await Uploader.exportPDF(exportParams());
        showToast('PDF gedownload!');
      } catch (err) {
        showToast(`Export mislukt: ${err.message}`, 'error');
      }
    });

    // CSV
    document.getElementById('btn-export-csv').addEventListener('click', async () => {
      try {
        await Uploader.exportCSV(exportParams());
        showToast('CSV gedownload!');
      } catch (err) {
        showToast(`Export mislukt: ${err.message}`, 'error');
      }
    });

    // ZIP backup
    document.getElementById('btn-export-zip').addEventListener('click', async () => {
      showToast('ZIP wordt gemaakt...', 'info');
      try {
        await Uploader.exportZIP(exportParams());
        showToast('ZIP gedownload!');
      } catch (err) {
        showToast(`Export mislukt: ${err.message}`, 'error');
      }
    });

    // Service worker
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/sw.js').catch(() => {});
    }
  }

  return { init, showPage, showToast, fillResultForm, showScanResult };
})();

document.addEventListener('DOMContentLoaded', () => {
  App.init();
  PWA.init();
});
