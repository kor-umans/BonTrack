/**
 * Auth page controller — handles login, register, forgot/reset password,
 * email verification (via ?verify=TOKEN) and password reset (via ?reset=TOKEN).
 */
(() => {
  const API = '/api/auth';

  async function _post(path, body) {
    const res = await fetch(`${API}${path}`, {
      method:      'POST',
      credentials: 'include',
      headers:     { 'Content-Type': 'application/json' },
      body:        JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  // ── Toast ──────────────────────────────────────────────────────────────────

  function toast(msg, type = 'success') {
    const el = document.getElementById('toast');
    el.textContent = msg;
    el.className = `fixed bottom-6 left-4 right-4 max-w-sm mx-auto py-3 px-4 rounded-2xl
                    font-medium text-sm text-center shadow-xl z-50 transition-all duration-300 ${
                      type === 'error' ? 'bg-red-600' : type === 'info' ? 'bg-blue-600' : 'bg-emerald-600'
                    }`;
    el.classList.remove('hidden');
    setTimeout(() => el.classList.add('hidden'), 4000);
  }

  // ── Form visibility ────────────────────────────────────────────────────────

  function showForm(name) {
    ['login', 'register', 'forgot', 'reset'].forEach((f) => {
      const el = document.getElementById(`form-${f}`);
      if (el) {
        el.classList.toggle('hidden', f !== name);
        el.classList.toggle('flex', f === name);
      }
    });

    // Tab active state (only for login/register tabs)
    const tabLogin    = document.getElementById('tab-login');
    const tabRegister = document.getElementById('tab-register');
    if (tabLogin && tabRegister) {
      const isLogin    = name === 'login';
      const isRegister = name === 'register';
      tabLogin.classList.toggle('bg-slate-700', isLogin);
      tabLogin.classList.toggle('text-white',   isLogin);
      tabLogin.classList.toggle('text-slate-400', !isLogin);
      tabRegister.classList.toggle('bg-slate-700', isRegister);
      tabRegister.classList.toggle('text-white',   isRegister);
      tabRegister.classList.toggle('text-slate-400', !isRegister);
    }
  }

  function setLoading(btnId, spinnerId, loading) {
    const btn     = document.getElementById(btnId);
    const spinner = document.getElementById(spinnerId);
    btn.disabled = loading;
    spinner.classList.toggle('hidden', !loading);
  }

  function showError(elId, msg) {
    const el = document.getElementById(elId);
    el.textContent = msg;
    el.classList.remove('hidden');
  }

  function clearError(elId) {
    const el = document.getElementById(elId);
    el.classList.add('hidden');
    el.textContent = '';
  }

  // ── Handlers ───────────────────────────────────────────────────────────────

  async function handleLogin(e) {
    e.preventDefault();
    clearError('login-error');
    const email    = document.getElementById('login-email').value.trim();
    const password = document.getElementById('login-password').value;

    if (!email || !password) {
      showError('login-error', 'Vul je e-mailadres en wachtwoord in');
      return;
    }

    setLoading('btn-login', 'login-spinner', true);
    try {
      await _post('/login', { email, password, remember: true });
      window.location.href = '/';
    } catch (err) {
      showError('login-error', err.message);
    } finally {
      setLoading('btn-login', 'login-spinner', false);
    }
  }

  async function handleRegister(e) {
    e.preventDefault();
    clearError('reg-error');

    const email    = document.getElementById('reg-email').value.trim();
    const password = document.getElementById('reg-password').value;
    const first    = document.getElementById('reg-first').value.trim();
    const last     = document.getElementById('reg-last').value.trim();
    const gdpr     = document.getElementById('reg-gdpr').checked;

    if (!email || !password) {
      showError('reg-error', 'E-mail en wachtwoord zijn verplicht');
      return;
    }
    if (password.length < 8) {
      showError('reg-error', 'Wachtwoord moet minimaal 8 tekens zijn');
      return;
    }
    if (!gdpr) {
      showError('reg-error', 'Bevestig de GDPR toestemming om door te gaan');
      return;
    }

    setLoading('btn-register', 'reg-spinner', true);
    try {
      await _post('/register', { email, password, first_name: first, last_name: last, gdpr_consent: true });
      window.location.href = '/';
    } catch (err) {
      showError('reg-error', err.message);
    } finally {
      setLoading('btn-register', 'reg-spinner', false);
    }
  }

  async function handleForgot(e) {
    e.preventDefault();
    const email   = document.getElementById('forgot-email').value.trim();
    const msgEl   = document.getElementById('forgot-msg');
    msgEl.classList.add('hidden');

    if (!email) {
      msgEl.textContent = 'Vul je e-mailadres in';
      msgEl.className = 'text-sm text-center py-2 px-3 rounded-xl bg-red-900/30 border border-red-800 text-red-400';
      msgEl.classList.remove('hidden');
      return;
    }

    setLoading('btn-forgot-submit', 'forgot-spinner', true);
    try {
      const data = await _post('/forgot-password', { email });
      msgEl.textContent = data.message;
      msgEl.className = 'text-sm text-center py-2 px-3 rounded-xl bg-emerald-900/30 border border-emerald-800 text-emerald-400';
      msgEl.classList.remove('hidden');
    } catch (err) {
      msgEl.textContent = err.message;
      msgEl.className = 'text-sm text-center py-2 px-3 rounded-xl bg-red-900/30 border border-red-800 text-red-400';
      msgEl.classList.remove('hidden');
    } finally {
      setLoading('btn-forgot-submit', 'forgot-spinner', false);
    }
  }

  async function handleReset(e) {
    e.preventDefault();
    const token    = new URLSearchParams(window.location.search).get('reset') || '';
    const password = document.getElementById('reset-password').value;
    const msgEl    = document.getElementById('reset-msg');
    msgEl.classList.add('hidden');

    if (password.length < 8) {
      msgEl.textContent = 'Wachtwoord moet minimaal 8 tekens zijn';
      msgEl.className = 'text-sm text-center py-2 px-3 rounded-xl bg-red-900/30 border border-red-800 text-red-400';
      msgEl.classList.remove('hidden');
      return;
    }

    setLoading('btn-reset-submit', 'reset-spinner', true);
    try {
      const data = await _post('/reset-password', { token, password });
      msgEl.textContent = data.message + ' Je wordt doorgestuurd...';
      msgEl.className = 'text-sm text-center py-2 px-3 rounded-xl bg-emerald-900/30 border border-emerald-800 text-emerald-400';
      msgEl.classList.remove('hidden');
      setTimeout(() => { window.location.href = '/auth.html'; }, 2000);
    } catch (err) {
      msgEl.textContent = err.message;
      msgEl.className = 'text-sm text-center py-2 px-3 rounded-xl bg-red-900/30 border border-red-800 text-red-400';
      msgEl.classList.remove('hidden');
    } finally {
      setLoading('btn-reset-submit', 'reset-spinner', false);
    }
  }

  async function handleVerify(token) {
    const banner = document.getElementById('verify-banner');
    const msgEl  = document.getElementById('verify-msg');
    try {
      const data = await _post('/verify-email', { token });
      banner.classList.remove('hidden');
      msgEl.textContent = data.message + ' Je kunt nu inloggen.';
    } catch (err) {
      banner.classList.remove('hidden');
      banner.className = banner.className.replace('emerald', 'red');
      msgEl.textContent = err.message;
      msgEl.className = 'text-red-300 text-sm font-medium';
    }
  }

  // ── Init ───────────────────────────────────────────────────────────────────

  document.addEventListener('DOMContentLoaded', async () => {
    const params = new URLSearchParams(window.location.search);

    // Handle URL-based flows first
    if (params.has('verify')) {
      await handleVerify(params.get('verify'));
      showForm('login');
      return;
    }

    if (params.has('reset')) {
      showForm('reset');
      document.getElementById('form-reset').addEventListener('submit', handleReset);
      return;
    }

    if (params.has('invite')) {
      // Pre-fill register form with the invited email if we get it from the backend
      const token = params.get('invite');
      fetch(`/api/team/join?token=${encodeURIComponent(token)}`, { credentials: 'include' })
        .then((r) => r.json())
        .then((data) => {
          if (data.invite?.email) {
            document.getElementById('reg-email').value = data.invite.email;
            document.getElementById('reg-email').readOnly = true;
          }
          // Store invite token so registration can link them
          sessionStorage.setItem('invite_token', token);
        })
        .catch(() => {});
      showForm('register');
    } else {
      showForm('login');
    }

    // Tab switching
    document.getElementById('tab-login').addEventListener('click', () => showForm('login'));
    document.getElementById('tab-register').addEventListener('click', () => showForm('register'));

    // Forms
    document.getElementById('form-login').addEventListener('submit', handleLogin);
    document.getElementById('form-register').addEventListener('submit', handleRegister);
    document.getElementById('form-forgot').addEventListener('submit', handleForgot);

    // Forgot / back links
    document.getElementById('btn-forgot').addEventListener('click', () => showForm('forgot'));
    document.getElementById('btn-back-to-login').addEventListener('click', () => showForm('login'));

    // Password visibility toggles
    document.querySelectorAll('.toggle-pw').forEach((btn) => {
      btn.addEventListener('click', () => {
        const input = document.getElementById(btn.dataset.target);
        input.type = input.type === 'password' ? 'text' : 'password';
      });
    });

    // Custom checkbox rendering for GDPR
    const gdprInput = document.getElementById('reg-gdpr');
    gdprInput.addEventListener('change', () => {
      const box = gdprInput.nextElementSibling;
      const check = box?.querySelector('svg');
      if (check) check.classList.toggle('hidden', !gdprInput.checked);
    });
  });
})();
