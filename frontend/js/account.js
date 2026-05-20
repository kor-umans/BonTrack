/**
 * account.js — auth check, user state, account page, upgrade modal, billing.
 * Loaded after app.js; exposes Account.init() and Account.showUpgradeModal().
 */
const Account = (() => {
  let currentUser = null;

  // ── API helpers ─────────────────────────────────────────────────────────

  async function _get(path) {
    const res = await fetch(path, { credentials: 'include' });
    if (!res.ok) throw Object.assign(new Error(`HTTP ${res.status}`), { status: res.status });
    return res.json();
  }

  async function _post(path, body) {
    const res = await fetch(path, {
      method:      'POST',
      credentials: 'include',
      headers:     { 'Content-Type': 'application/json' },
      body:        body !== undefined ? JSON.stringify(body) : undefined,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  // ── Usage bar (scan page) ────────────────────────────────────────────────

  function renderUsage(usage) {
    if (!usage) return;
    const wrap  = document.getElementById('usage-bar-wrap');
    const label = document.getElementById('usage-label');
    const fill  = document.getElementById('usage-fill');
    const btn   = document.getElementById('btn-upgrade-from-bar');

    if (usage.month_limit === null) {
      // Pro/Business — hide bar
      wrap.classList.add('hidden');
      return;
    }

    wrap.classList.remove('hidden');
    const used  = usage.month_count;
    const limit = usage.month_limit;
    const pct   = Math.min(100, Math.round((used / limit) * 100));

    label.textContent = `${used} / ${limit}`;
    fill.style.width  = `${pct}%`;
    fill.className = fill.className.replace(/bg-\S+/g, '').trim();
    fill.classList.add(pct >= 100 ? 'bg-red-500' : pct >= 80 ? 'bg-amber-500' : 'bg-brand');

    btn.classList.toggle('hidden', pct < 80);
  }

  // ── Header / verify banner ───────────────────────────────────────────────

  function renderUserInfo(user) {
    if (!user) return;
    currentUser = user;

    // Tier badge in header
    const badge = document.getElementById('header-tier-badge');
    if (user.tier !== 'free') {
      badge.textContent = user.tier.charAt(0).toUpperCase() + user.tier.slice(1);
      badge.classList.remove('hidden');
    } else {
      badge.classList.add('hidden');
    }

    // Email verification banner
    const verifyBanner = document.getElementById('verify-banner');
    if (verifyBanner) {
      verifyBanner.classList.toggle('hidden', user.is_verified);
    }

    // Usage bar
    if (user.usage) renderUsage(user.usage);
  }

  // ── Account page ─────────────────────────────────────────────────────────

  function loadAccountPage(user) {
    if (!user) return;

    // Avatar initial
    const initial = (user.first_name || user.email || '?')[0].toUpperCase();
    document.getElementById('account-avatar-initial').textContent = initial;
    document.getElementById('account-name').textContent  = user.full_name || user.email;
    document.getElementById('account-email').textContent = user.email;

    // Tier badge
    const tierBadge = document.getElementById('account-tier-badge');
    const tierLabels = { free: 'Free', pro: 'Pro', business: 'Business' };
    tierBadge.textContent = tierLabels[user.tier] || user.tier;
    tierBadge.className   = `text-xs font-bold px-3 py-1 rounded-full ${
      user.tier === 'business' ? 'bg-indigo-700/50 text-indigo-200' :
      user.tier === 'pro'      ? 'bg-blue-700/50 text-blue-200' :
                                 'bg-slate-700 text-slate-300'
    }`;

    // Subscription status badge
    const statusBadge = document.getElementById('account-status-badge');
    if (user.subscription_status === 'past_due') {
      statusBadge.textContent = 'Betaling mislukt';
      statusBadge.classList.remove('hidden');
    } else if (user.subscription_status === 'canceled') {
      statusBadge.textContent = 'Opgezegd';
      statusBadge.classList.remove('hidden');
    } else {
      statusBadge.classList.add('hidden');
    }

    // Period end
    const periodEl = document.getElementById('account-period-end');
    if (user.subscription_period_end) {
      const d = new Date(user.subscription_period_end);
      periodEl.textContent = `Geldig tot ${d.toLocaleDateString('nl-BE')}`;
    } else {
      periodEl.textContent = '';
    }

    // Usage card (free only)
    const usageCard = document.getElementById('account-usage-card');
    if (user.usage && user.tier === 'free') {
      usageCard.classList.remove('hidden');
      const used  = user.usage.month_count;
      const limit = user.usage.month_limit;
      document.getElementById('account-usage-label').textContent = `${used} / ${limit}`;
      const pct = Math.min(100, Math.round((used / limit) * 100));
      const fill = document.getElementById('account-usage-fill');
      fill.style.width = `${pct}%`;
      fill.className = fill.className.replace(/bg-\S+/g, '').trim();
      fill.classList.add(pct >= 100 ? 'bg-red-500' : pct >= 80 ? 'bg-amber-500' : 'bg-brand');
    } else {
      usageCard.classList.add('hidden');
    }

    // Upgrade / manage buttons
    document.getElementById('btn-upgrade-pro').classList.toggle(
      'hidden', user.tier !== 'free',
    );
    document.getElementById('btn-upgrade-business').classList.toggle(
      'hidden', user.tier === 'business',
    );
    document.getElementById('btn-manage-subscription').classList.toggle(
      'hidden', user.tier === 'free',
    );
  }

  // ── Upgrade modal ────────────────────────────────────────────────────────

  function showUpgradeModal() {
    document.getElementById('upgrade-modal').classList.remove('hidden');
  }

  function hideUpgradeModal() {
    document.getElementById('upgrade-modal').classList.add('hidden');
  }

  async function startCheckout(tier) {
    try {
      const data = await _post('/api/billing/checkout', { tier });
      if (data.url) window.location.href = data.url;
    } catch (err) {
      App.showToast(`Kan betaalpagina niet openen: ${err.message}`, 'error');
    }
  }

  async function openPortal() {
    try {
      const data = await _post('/api/billing/portal');
      if (data.url) window.location.href = data.url;
    } catch (err) {
      App.showToast(`Kan abonnementspagina niet openen: ${err.message}`, 'error');
    }
  }

  // ── Change password ──────────────────────────────────────────────────────

  function showChangePwModal() {
    document.getElementById('pw-current').value = '';
    document.getElementById('pw-new').value = '';
    document.getElementById('pw-change-error').classList.add('hidden');
    document.getElementById('change-pw-modal').classList.remove('hidden');
  }

  function hideChangePwModal() {
    document.getElementById('change-pw-modal').classList.add('hidden');
  }

  async function handleChangePassword(e) {
    e.preventDefault();
    const current  = document.getElementById('pw-current').value;
    const newPw    = document.getElementById('pw-new').value;
    const errorEl  = document.getElementById('pw-change-error');
    errorEl.classList.add('hidden');

    if (newPw.length < 8) {
      errorEl.textContent = 'Nieuw wachtwoord moet minimaal 8 tekens zijn';
      errorEl.classList.remove('hidden');
      return;
    }

    try {
      await _post('/api/auth/change-password', { current_password: current, new_password: newPw });
      hideChangePwModal();
      App.showToast('Wachtwoord gewijzigd');
    } catch (err) {
      errorEl.textContent = err.message;
      errorEl.classList.remove('hidden');
    }
  }

  // ── GDPR export ──────────────────────────────────────────────────────────

  async function downloadGdprExport() {
    App.showToast('Export wordt gemaakt...', 'info');
    try {
      const res = await fetch('/api/gdpr/export', { credentials: 'include' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const url  = URL.createObjectURL(blob);
      const a    = document.createElement('a');
      a.href     = url;
      a.download = `bontrack_export_${new Date().toISOString().slice(0, 10)}.zip`;
      a.click();
      URL.revokeObjectURL(url);
      App.showToast('Export gedownload');
    } catch (err) {
      App.showToast(`Export mislukt: ${err.message}`, 'error');
    }
  }

  // ── Logout ────────────────────────────────────────────────────────────────

  async function handleLogout() {
    try {
      await _post('/api/auth/logout');
    } catch (_) {}
    window.location.href = '/auth.html';
  }

  // ── Init ──────────────────────────────────────────────────────────────────

  async function init() {
    // Check auth — redirect to auth.html if not logged in
    let user;
    try {
      user = await _get('/api/auth/me');
    } catch (err) {
      if (err.status === 401) {
        window.location.href = '/auth.html';
        return;
      }
      // Network error — let the app run offline
    }

    if (user) {
      renderUserInfo(user);
      currentUser = user;
    }

    // Handle ?billing_success=1 redirect from Stripe
    if (new URLSearchParams(window.location.search).has('billing_success')) {
      App.showToast('Abonnement geactiveerd! Welkom bij BonTrack Pro.', 'success');
      history.replaceState(null, '', '/');
      // Reload user to get updated tier
      try {
        const fresh = await _get('/api/auth/me');
        renderUserInfo(fresh);
        currentUser = fresh;
      } catch (_) {}
    }

    // ── Event listeners ─────────────────────────────────────────────────────

    // Resend verification
    document.getElementById('btn-resend-verify')?.addEventListener('click', async () => {
      try {
        await _post('/api/auth/resend-verification');
        App.showToast('Verificatie-e-mail verstuurd');
      } catch (err) {
        App.showToast(err.message, 'error');
      }
    });

    // Back from account page
    document.getElementById('btn-back-from-account')?.addEventListener('click', () => {
      App.showPage('scan');
    });

    // Nav tab for account
    document.querySelectorAll('.nav-btn[data-page="account"]').forEach((btn) => {
      btn.addEventListener('click', () => {
        App.showPage('account');
        if (currentUser) loadAccountPage(currentUser);
        // Refresh user data
        _get('/api/auth/me').then((u) => {
          currentUser = u;
          loadAccountPage(u);
          renderUserInfo(u);
        }).catch(() => {});
      });
    });

    // Upgrade buttons on account page
    document.getElementById('btn-upgrade-pro')?.addEventListener('click', () => startCheckout('pro'));
    document.getElementById('btn-upgrade-business')?.addEventListener('click', () => startCheckout('business'));
    document.getElementById('btn-manage-subscription')?.addEventListener('click', openPortal);

    // Upgrade from usage bar
    document.getElementById('btn-upgrade-from-bar')?.addEventListener('click', showUpgradeModal);

    // Upgrade modal
    document.getElementById('modal-upgrade-pro')?.addEventListener('click', () => startCheckout('pro'));
    document.getElementById('modal-upgrade-business')?.addEventListener('click', () => startCheckout('business'));
    document.getElementById('modal-close')?.addEventListener('click', hideUpgradeModal);
    document.getElementById('upgrade-modal')?.addEventListener('click', (e) => {
      if (e.target === e.currentTarget) hideUpgradeModal();
    });

    // Change password
    document.getElementById('btn-change-password')?.addEventListener('click', showChangePwModal);
    document.getElementById('btn-cancel-pw')?.addEventListener('click', hideChangePwModal);
    document.getElementById('change-pw-modal')?.addEventListener('click', (e) => {
      if (e.target === e.currentTarget) hideChangePwModal();
    });
    document.getElementById('form-change-pw')?.addEventListener('submit', handleChangePassword);

    // GDPR export
    document.getElementById('btn-gdpr-export')?.addEventListener('click', downloadGdprExport);

    // Logout
    document.getElementById('btn-logout')?.addEventListener('click', handleLogout);

    // Delete account (stub — requires confirmation flow)
    document.getElementById('btn-delete-account')?.addEventListener('click', () => {
      const confirmed = window.confirm(
        'Weet je zeker dat je je account wilt verwijderen?\n\n' +
        'Financiële gegevens blijven bewaard conform Belgische wetgeving (7 jaar). ' +
        'Persoonlijke gegevens worden direct verwijderd.'
      );
      if (!confirmed) return;
      const password = window.prompt('Voer je wachtwoord in ter bevestiging:');
      if (!password) return;

      fetch('/api/gdpr/account', {
        method:      'DELETE',
        credentials: 'include',
        headers:     { 'Content-Type': 'application/json' },
        body:        JSON.stringify({ password }),
      })
        .then((r) => r.json())
        .then((data) => {
          if (data.error) { App.showToast(data.error, 'error'); return; }
          window.location.href = '/auth.html';
        })
        .catch(() => App.showToast('Verwijderen mislukt', 'error'));
    });
  }

  return { init, showUpgradeModal, renderUsage, currentUser: () => currentUser };
})();

// Called from app.js DOMContentLoaded
document.addEventListener('DOMContentLoaded', () => Account.init());
