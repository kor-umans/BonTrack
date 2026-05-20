/**
 * Upload module — sends image to Flask backend and returns OCR result.
 */
const Uploader = (() => {
  const API_BASE = window.location.origin;

  async function scanReceipt(blob, filename = 'receipt.jpg') {
    const formData = new FormData();
    formData.append('image', blob, filename);

    const response = await fetch(`${API_BASE}/api/receipts/scan`, {
      method:      'POST',
      credentials: 'include',
      body:        formData,
    });

    if (!response.ok) {
      const err = await response.json().catch(() => ({}));
      throw new Error(err.error || `HTTP ${response.status}`);
    }

    return response.json();
  }

  async function saveReceipt(data) {
    const response = await fetch(`${API_BASE}/api/receipts`, {
      method:      'POST',
      credentials: 'include',
      headers:     { 'Content-Type': 'application/json' },
      body:        JSON.stringify(data),
    });

    if (!response.ok) {
      const err = await response.json().catch(() => ({}));
      throw new Error(err.error || `HTTP ${response.status}`);
    }

    return response.json();
  }

  async function listReceipts(params = {}) {
    const qs = new URLSearchParams(params).toString();
    const response = await fetch(`${API_BASE}/api/receipts${qs ? '?' + qs : ''}`, {
      credentials: 'include',
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  function _stamp(params) {
    return params.month || new Date().toISOString().slice(0, 10);
  }

  async function _fetchAndDownload(url, filename) {
    const response = await fetch(url, { credentials: 'include' });
    if (!response.ok) {
      const err = await response.json().catch(() => ({}));
      throw new Error(err.error || `HTTP ${response.status}`);
    }
    const blob = await response.blob();
    const a    = document.createElement('a');
    a.href     = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  async function exportExcel(params = {}) {
    const qs = new URLSearchParams(params).toString();
    await _fetchAndDownload(
      `${API_BASE}/api/receipts/export${qs ? '?' + qs : ''}`,
      `bonnetjes_${_stamp(params)}.xlsx`,
    );
  }

  async function exportPDF(params = {}) {
    const qs = new URLSearchParams(params).toString();
    await _fetchAndDownload(
      `${API_BASE}/api/receipts/export/pdf${qs ? '?' + qs : ''}`,
      `bonnetjes_${_stamp(params)}.pdf`,
    );
  }

  async function exportCSV(params = {}) {
    const qs = new URLSearchParams(params).toString();
    await _fetchAndDownload(
      `${API_BASE}/api/receipts/export/csv${qs ? '?' + qs : ''}`,
      `bonnetjes_${_stamp(params)}.csv`,
    );
  }

  async function exportZIP(params = {}) {
    const qs = new URLSearchParams(params).toString();
    await _fetchAndDownload(
      `${API_BASE}/api/receipts/export/zip${qs ? '?' + qs : ''}`,
      `bontrack_backup_${_stamp(params)}.zip`,
    );
  }

  async function categorizeSupplier(supplier) {
    const qs = new URLSearchParams({ supplier }).toString();
    const response = await fetch(`${API_BASE}/api/receipts/categorize?${qs}`, {
      credentials: 'include',
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  return { scanReceipt, saveReceipt, listReceipts,
           exportExcel, exportPDF, exportCSV, exportZIP,
           categorizeSupplier };
})();
