/**
 * PWA utilities — install prompt (Android/iOS), offline upload queue, online indicator.
 */
const PWA = (() => {
  const VISIT_KEY     = 'bontrack-visits';
  const DISMISSED_KEY = 'bontrack-install-dismissed';
  const IDB_DB        = 'bontrack-queue';
  const IDB_STORE     = 'uploads';

  let deferredPrompt = null;

  // ── IndexedDB helpers ──────────────────────────────────────────────────────

  function openDB() {
    return new Promise((resolve, reject) => {
      const req = indexedDB.open(IDB_DB, 1);
      req.onupgradeneeded = () => {
        req.result.createObjectStore(IDB_STORE, { keyPath: 'id', autoIncrement: true });
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror   = () => reject(req.error);
    });
  }

  async function dbAdd(record) {
    const db = await openDB();
    return new Promise((resolve, reject) => {
      const tx  = db.transaction(IDB_STORE, 'readwrite');
      const req = tx.objectStore(IDB_STORE).add(record);
      req.onsuccess = () => resolve(req.result);
      req.onerror   = () => reject(req.error);
    });
  }

  async function dbGetAll() {
    const db = await openDB();
    return new Promise((resolve, reject) => {
      const tx  = db.transaction(IDB_STORE, 'readonly');
      const req = tx.objectStore(IDB_STORE).getAll();
      req.onsuccess = () => resolve(req.result);
      req.onerror   = () => reject(req.error);
    });
  }

  async function dbDelete(id) {
    const db = await openDB();
    return new Promise((resolve, reject) => {
      const tx  = db.transaction(IDB_STORE, 'readwrite');
      const req = tx.objectStore(IDB_STORE).delete(id);
      req.onsuccess = () => resolve();
      req.onerror   = () => reject(req.error);
    });
  }

  // ── Queue management ───────────────────────────────────────────────────────

  async function enqueueUpload(blob, filename = 'receipt.jpg') {
    await dbAdd({ blob, filename, ts: Date.now() });
    await _updateQueueBanner();
    // Register background sync so the SW wakes up when connectivity returns
    navigator.serviceWorker?.ready.then((reg) => {
      reg.sync?.register('bontrack-upload-sync').catch(() => {});
    });
  }

  async function processQueue() {
    if (!navigator.onLine) return;
    const items = await dbGetAll();
    if (!items.length) return;

    // Process one at a time so the user can review each result
    const item = items[0];
    try {
      App.showToast('Wachtrij verwerken...', 'info');
      const result = await Uploader.scanReceipt(item.blob, item.filename);
      await dbDelete(item.id);
      await _updateQueueBanner();
      App.showScanResult(result);
      if (items.length > 1) {
        App.showToast(`Bonnetje verwerkt — nog ${items.length - 1} in wachtrij`, 'success');
      } else {
        App.showToast('Bonnetje uit wachtrij verwerkt!', 'success');
      }
    } catch (_) {
      // Scan failed — leave in queue, try next time
    }
  }

  async function _updateQueueBanner() {
    const items   = await dbGetAll();
    const count   = items.length;
    const banner  = document.getElementById('offline-queue-banner');
    const countEl = document.getElementById('offline-queue-count');
    if (!banner) return;
    banner.classList.toggle('hidden', count === 0);
    if (countEl) countEl.textContent = count;
  }

  // ── Online / offline indicator ─────────────────────────────────────────────

  function _updateOnlineStatus() {
    const bar = document.getElementById('offline-indicator');
    if (bar) bar.classList.toggle('hidden', navigator.onLine);
    if (navigator.onLine) processQueue();
  }

  // ── Install prompt ─────────────────────────────────────────────────────────

  function _showInstallBanner(iosMode = false) {
    const banner     = document.getElementById('install-banner');
    const iosHint    = document.getElementById('install-ios-hint');
    const installBtn = document.getElementById('btn-install');
    if (!banner) return;
    iosHint?.classList.toggle('hidden', !iosMode);
    installBtn?.classList.toggle('hidden', iosMode);
    banner.classList.remove('hidden');
  }

  function _hideInstallBanner() {
    document.getElementById('install-banner')?.classList.add('hidden');
  }

  function _initInstallPrompt() {
    // Already installed as standalone
    if (window.matchMedia('(display-mode: standalone)').matches) return;
    if (navigator.standalone) return; // iOS standalone

    const isIOS    = /iPad|iPhone|iPod/.test(navigator.userAgent) && !window.MSStream;
    const isSafari = /^((?!chrome|android).)*safari/i.test(navigator.userAgent);
    const visits   = parseInt(localStorage.getItem(VISIT_KEY) || '0') + 1;
    localStorage.setItem(VISIT_KEY, String(visits));
    const dismissed = !!localStorage.getItem(DISMISSED_KEY);

    // Chrome / Edge / Samsung Internet — native install prompt
    window.addEventListener('beforeinstallprompt', (e) => {
      e.preventDefault();
      deferredPrompt = e;
      if (!dismissed && visits >= 2) _showInstallBanner(false);
    });

    window.addEventListener('appinstalled', () => {
      deferredPrompt = null;
      _hideInstallBanner();
      localStorage.setItem(DISMISSED_KEY, 'true');
    });

    // iOS Safari — manual "Add to Home Screen" instructions
    if (isIOS && isSafari && !dismissed && visits >= 2) {
      _showInstallBanner(true);
    }

    document.getElementById('btn-install')?.addEventListener('click', async () => {
      if (!deferredPrompt) return;
      deferredPrompt.prompt();
      const { outcome } = await deferredPrompt.userChoice;
      if (outcome === 'accepted') localStorage.setItem(DISMISSED_KEY, 'true');
      deferredPrompt = null;
      _hideInstallBanner();
    });

    document.getElementById('btn-dismiss-install')?.addEventListener('click', () => {
      localStorage.setItem(DISMISSED_KEY, 'true');
      _hideInstallBanner();
    });
  }

  // ── Init ───────────────────────────────────────────────────────────────────

  function init() {
    _initInstallPrompt();
    _updateOnlineStatus();
    _updateQueueBanner();

    window.addEventListener('online',  _updateOnlineStatus);
    window.addEventListener('offline', _updateOnlineStatus);

    document.getElementById('btn-process-queue')?.addEventListener('click', processQueue);

    // Handle background sync message from service worker
    navigator.serviceWorker?.addEventListener('message', (event) => {
      if (event.data?.type === 'SYNC_READY') processQueue();
    });
  }

  return { init, enqueueUpload, processQueue };
})();
