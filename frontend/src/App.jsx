import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { api, download, getToken, setToken, ApiError } from './api.js';
import { translate, DEFAULT_LOCALE } from './i18n.js';
import { asArray, computeTotals, fmtDate, fmtDateTime, fmtMoney, fmtNumber, DOC_TYPES, CURRENCIES, COUNTRIES } from './utils.js';

const Ctx = createContext(null);
const useApp = () => useContext(Ctx);

function useHashRoute() {
  const [hash, setHash] = useState(() => window.location.hash || '#/');
  useEffect(() => {
    const on = () => setHash(window.location.hash || '#/');
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  return hash.replace(/^#\/?/, '').split('?')[0].split('/').filter(Boolean).map(decodeURIComponent);
}
export const go = (path) => { window.location.hash = `#/${path}`; };

function useFetch(path, deps = []) {
  const [state, setState] = useState({ data: null, loading: true, error: null });
  const load = useCallback(async () => {
    if (!path) { setState({ data: null, loading: false, error: null }); return; }
    setState((s) => ({ ...s, loading: true, error: null }));
    try { setState({ data: await api.get(path), loading: false, error: null }); }
    catch (error) { setState({ data: null, loading: false, error }); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  useEffect(() => { load(); }, [load]);
  return { ...state, reload: load };
}

function LangSelect({ dark }) {
  const { locale, setLocale, t } = useApp();
  return (
    <select className="lang-select" aria-label={t('language')} value={locale} onChange={(e) => setLocale(e.target.value)}>
      <option value="ar">العربية</option>
      <option value="en">English</option>
      <option value="fr">Français</option>
    </select>
  );
}

function Logo() {
  const { t, me } = useApp();
  const logoUrl = me?.company?.logo_url;
  const label = me?.company?.name || t('brandShort');
  return <a className="logo" href="#/">
    <span className="mark">◆{logoUrl && <img src={logoUrl} alt="" onError={(event) => { event.currentTarget.style.display = 'none'; }} />}</span>{label}
  </a>;
}

function Loading() { return <div className="spinner" role="status" />; }

function Empty({ title, sub }) {
  const { t } = useApp();
  return <div className="state"><div className="icon">🗂️</div><h3>{title || t('noData')}</h3><p>{sub || t('emptySub')}</p></div>;
}

function ErrorState({ error, onRetry }) {
  const { t } = useApp();
  const down = error instanceof ApiError && error.network;
  return (
    <div className="state">
      <div className="icon">{down ? '📡' : '⚠️'}</div>
      <h3>{down ? t('backendDown') : t('loadError')}</h3>
      <p>{down ? t('backendDownHint') : (error?.message || t('errorGeneric'))}</p>
      {onRetry && <button className="btn soft" onClick={onRetry}>{t('retry')}</button>}
    </div>
  );
}

function StatusBadge({ status }) {
  const { t } = useApp();
  const s = String(status || 'draft').toLowerCase();
  const tone = ['paid', 'refunded', 'active', 'accepted', 'completed', 'compliant'].includes(s) ? 'ok'
    : ['overdue', 'rejected', 'cancelled', 'failed'].includes(s) ? 'bad'
    : ['sent', 'issued', 'partially_paid', 'partially_refunded', 'pending'].includes(s) ? 'warn' : 'info';
  const key = `status_${s}`;
  const label = t(key) === key ? s.replace(/_/g, ' ') : t(key);
  return <span className={`badge ${tone}`}>{label}</span>;
}

function Modal({ title, onClose, children }) {
  const { t } = useApp();
  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label={title}>
        <div className="row"><h2>{title}</h2><span className="spacer" />
          <button className="btn ghost sm" onClick={onClose} aria-label={t('close')}>✕</button></div>
        {children}
      </div>
    </div>
  );
}

function Field({ label, error, hint, hintTone, children }) {
  return (
    <div className="field">
      {label && <label>{label}</label>}
      {children}
      {hint && <div className={`hint ${hintTone || ''}`}>{hint}</div>}
      {error && <div className="err">{error}</div>}
    </div>
  );
}

function PageHead({ title, sub, children }) {
  return (
    <div className="page-head">
      <div><h1>{title}</h1>{sub && <p>{sub}</p>}</div>
      <span className="spacer" />{children}
    </div>
  );
}

/* ================= Landing ================= */
function Landing() {
  const { t, locale } = useApp();
  const plansQ = useFetch('/api/plans');
  const plans = asArray(plansQ.data);
  const planLabels = {
    free: ['planFree', 'planFreeDesc'],
    starter: ['planStarter', 'planStarterDesc'],
    pro: ['planPro', 'planProDesc'],
    business: ['planBusiness', 'planBusinessDesc'],
  };
  const feats = [['🧾', 'f1t', 'f1d'], ['🛡️', 'f2t', 'f2d'], ['💳', 'f3t', 'f3d'], ['⏰', 'f4t', 'f4d'], ['🔁', 'f5t', 'f5d'], ['📊', 'f6t', 'f6d']];
  const faqs = [1, 2, 3, 4, 5];
  return (
    <div className="landing">
      <div className="wrap">
        <header className="topnav">
          <Logo /><span className="spacer" />
          <nav>
            <a href="#features" onClick={(e) => { e.preventDefault(); document.getElementById('features')?.scrollIntoView({ behavior: 'smooth' }); }}>{t('navFeatures')}</a>
            <a href="#pricing" onClick={(e) => { e.preventDefault(); document.getElementById('pricing')?.scrollIntoView({ behavior: 'smooth' }); }}>{t('navPricing')}</a>
            <a href="#faq" onClick={(e) => { e.preventDefault(); document.getElementById('faq')?.scrollIntoView({ behavior: 'smooth' }); }}>{t('navFaq')}</a>
          </nav>
          <LangSelect dark />
          <button className="btn ghost sm" onClick={() => go('login')}>{t('signIn')}</button>
          <button className="btn sm" onClick={() => go('register')}>{t('getStarted')}</button>
        </header>

        <section className="hero">
          <div>
            <span className="pill">✦ {t('heroBadge')}</span>
            <h1>{t('heroTitle')}</h1>
            <p>{t('heroSub')}</p>
            <div className="row">
              <button className="btn" onClick={() => go('register')}>{t('heroCta')} →</button>
              <button className="btn ghost" onClick={() => document.getElementById('features')?.scrollIntoView({ behavior: 'smooth' })}>{t('heroSecondary')}</button>
            </div>
            <p className="small" style={{ marginBlockStart: 16 }}>{t('heroNote')}</p>
            <div className="hero-stats">
              <div><div className="v num">{fmtNumber(locale, 6)}</div><div className="l">{t('statInvoices')}</div></div>
              <div><div className="v num">{fmtNumber(locale, 3)}</div><div className="l">{t('statLanguages')}</div></div>
              <div><div className="v num">{fmtNumber(locale, 2)}</div><div className="l">{t('statUptime')}</div></div>
            </div>
          </div>
          <div className="preview" aria-hidden="true">
            <div className="row"><span className="badge brand">{t('doc_invoice')}</span><span className="spacer" /><StatusBadge status="paid" /></div>
            <div className="bar w60" /><div className="bar w40" />
            <div style={{ marginBlockStart: 22 }}>
              <div className="bar w80" /><div className="bar w60" /><div className="bar w80" /><div className="bar w40" />
            </div>
            <div className="totals">
              <div className="row"><span className="muted">{t('subtotal')}</span><span className="bar w40" style={{ margin: 0 }} /></div>
              <div className="row"><span className="muted">{t('taxTotal')}</span><span className="bar w40" style={{ margin: 0 }} /></div>
              <div className="row"><b>{t('grandTotal')}</b><span className="badge ok">{t('status_paid')}</span></div>
            </div>
            <p className="small muted" style={{ marginBlockStart: 16 }}>{t('previewSub')}</p>
          </div>
        </section>
      </div>

      <section className="section light" id="features">
        <div className="wrap">
          <h2>{t('featuresTitle')}</h2><p className="sub">{t('featuresSub')}</p>
          <div className="feat-grid">
            {feats.map(([ic, title, desc]) => (
              <div className="feat" key={title}><div className="ic">{ic}</div><h3>{t(title)}</h3><p>{t(desc)}</p></div>
            ))}
          </div>
        </div>
      </section>

      <div className="wrap">
        <section className="section" id="pricing">
          <h2>{t('pricingTitle')}</h2><p className="sub">{t('pricingSub')}</p>
          {plansQ.loading ? <Loading /> : plansQ.error ? <ErrorState error={plansQ.error} onRetry={plansQ.reload} /> : (
            <div className="price-grid">
              {plans.map((p) => {
                const [nameKey, descKey] = planLabels[p.id] || ['planBusiness', 'planBusinessDesc'];
                const limits = p.limits || {};
                return (
                  <div className={`plan-card ${p.id === 'pro' ? 'hot' : ''}`} key={p.id}>
                    <div className="row"><b>{t(nameKey)}</b>{p.id === 'pro' && <span className="badge brand">{t('popular')}</span>}</div>
                    <p className="muted small" style={{ margin: '8px 0 0' }}>{t(descKey)}</p>
                    <div className="price num">{fmtMoney(locale, p.price_monthly ?? 0, p.currency || 'USD')}<span className="small muted"> {t('perMonth')}</span></div>
                    <ul>
                      <li>{t('pfDocs')}: <b className="num">{fmtNumber(locale, limits.invoices_month ?? 0)}</b></li>
                      <li>{t('planCustomers')}: <b className="num">{fmtNumber(locale, limits.customers ?? 0)}</b></li>
                      <li>{t('planUsers')}: <b className="num">{fmtNumber(locale, limits.users ?? 0)}</b></li>
                    </ul>
                    <span className="spacer" />
                    <button className={`btn block ${p.id === 'pro' ? '' : 'ghost'}`} onClick={() => go('register')}>{t('choosePlan')}</button>
                  </div>
                );
              })}
            </div>
          )}
          <p className="small muted" style={{ textAlign: 'center', marginBlockStart: 18 }}>{t('billingNote')}</p>
        </section>
      </div>

      <section className="section light" id="faq">
        <div className="wrap">
          <h2>{t('faqTitle')}</h2><p className="sub">{t('featuresSub')}</p>
          <div className="faq">
            {faqs.map((n) => <details key={n}><summary>{t(`q${n}`)}</summary><p>{t(`a${n}`)}</p></details>)}
          </div>
          <div style={{ height: 56 }} />
          <div className="cta">
            <h2>{t('ctaTitle')}</h2><p>{t('ctaSub')}</p>
            <button className="btn" onClick={() => go('register')}>{t('getStarted')} →</button>
          </div>
        </div>
      </section>

      <footer className="site"><div className="wrap">
        <div className="cols">
          <div><Logo /><p style={{ lineHeight: 1.7, maxWidth: '26em' }}>{t('tagline')}</p></div>
          <div><h4>{t('footerProduct')}</h4><a href="#/register">{t('navFeatures')}</a><a href="#/register">{t('navPricing')}</a><a href="#/login">{t('signIn')}</a></div>
          <div><h4>{t('footerCompany')}</h4><a href="#/">{t('footerAbout')}</a><a href="#/">{t('footerContact')}</a></div>
          <div><h4>{t('footerLegal')}</h4><a href="#/">{t('footerPrivacy')}</a><a href="#/">{t('footerTerms')}</a></div>
        </div>
        <div className="row small"><span>© {new Date().getFullYear()} {t('brand')}. {t('footerRights')}</span><span className="spacer" /><LangSelect dark /></div>
      </div></footer>
    </div>
  );
}

/* ================= Auth ================= */
function AuthShell({ wide, children }) {
  return (
    <div className="auth"><div className={`auth-card ${wide ? 'wide' : ''}`}>
      <div className="row"><Logo /><span className="spacer" /><LangSelect /></div>
      {children}
    </div></div>
  );
}

function useSubmit() {
  const { t, notify } = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const run = async (fn) => {
    setBusy(true); setError(null);
    try { return await fn(); }
    catch (e) {
      setError(e instanceof ApiError && e.network ? `${t('backendDown')}. ${t('backendDownHint')}` : (e.message || t('errorGeneric')));
      return null;
    } finally { setBusy(false); }
  };
  return { busy, error, run, notify };
}

function Login() {
  const { t } = useApp();
  const { busy, error, run } = useSubmit();
  const [form, setForm] = useState({ email: '', password: '' });
  const submit = async (e) => {
    e.preventDefault();
    const res = await run(() => api.post('/api/auth/login', form, { auth: false }));
    if (res?.access_token) { setToken(res.access_token); go('dashboard'); }
  };
  return (
    <AuthShell>
      <h1>{t('loginTitle')}</h1><p className="sub">{t('loginSub')}</p>
      {error && <div className="banner err">⚠️<span>{error}</span></div>}
      <form onSubmit={submit}>
        <Field label={t('email')}><input type="email" required autoComplete="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
        <Field label={t('password')}><input type="password" required autoComplete="current-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
        <button className="btn block" disabled={busy}>{busy ? t('loading') : t('signIn')}</button>
      </form>
      <p className="muted" style={{ textAlign: 'center', marginBlockStart: 20 }}>{t('noAccount')} <a href="#/register" style={{ color: 'var(--brand)', fontWeight: 800 }}>{t('createAccount')}</a></p>
    </AuthShell>
  );
}

function Register() {
  const { t, locale, setLocale } = useApp();
  const { busy, error, run } = useSubmit();
  const [form, setForm] = useState({ email: '', password: '', name: '', company_name: '', slug: '', country: 'AE', currency: 'AED', language: locale });
  const [slugState, setSlugState] = useState(null); // {checking, available, url}
  const timer = useRef(null);
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  useEffect(() => {
    const slug = form.slug.trim();
    if (!slug) { setSlugState(null); return; }
    if (!/^[a-z0-9-]{3,40}$/.test(slug)) { setSlugState({ invalid: true }); return; }
    setSlugState({ checking: true });
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      try {
        const r = await api.get(`/api/workspaces/check-slug?slug=${encodeURIComponent(slug)}`, { auth: false });
        setSlugState({ available: !!r?.available, url: r?.url });
      } catch (e) { setSlugState({ error: e }); }
    }, 450);
    return () => clearTimeout(timer.current);
  }, [form.slug]);

  const submit = async (e) => {
    e.preventDefault();
    const res = await run(() => api.post('/api/auth/register', { ...form, slug: form.slug.trim() }, { auth: false }));
    if (res?.access_token) { setToken(res.access_token); setLocale(form.language); go('dashboard'); }
  };
  const slugHint = slugState?.invalid ? t('slugInvalid') : slugState?.checking ? t('slugChecking')
    : slugState?.available ? t('slugAvailable') : slugState && !slugState.error ? t('slugTaken')
    : slugState?.error?.network ? t('backendDown') : t('slugHint');
  const slugTone = slugState?.available ? 'ok' : (slugState?.invalid || (slugState && !slugState.checking && !slugState.available)) ? 'bad' : '';

  return (
    <AuthShell wide>
      <h1>{t('registerTitle')}</h1><p className="sub">{t('registerSub')}</p>
      {error && <div className="banner err">⚠️<span>{error}</span></div>}
      <form onSubmit={submit}>
        <div className="form-grid">
          <Field label={t('fullName')}><input required autoComplete="name" value={form.name} onChange={(e) => set('name', e.target.value)} /></Field>
          <Field label={t('email')}><input type="email" required autoComplete="email" value={form.email} onChange={(e) => set('email', e.target.value)} /></Field>
          <Field label={t('password')} hint={t('passwordHint')}><input type="password" required minLength={8} autoComplete="new-password" value={form.password} onChange={(e) => set('password', e.target.value)} /></Field>
          <Field label={t('companyName')}><input required value={form.company_name} onChange={(e) => {
            set('company_name', e.target.value);
            if (!form.slug) set('slug', e.target.value.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40));
          }} /></Field>
          <Field label={t('slug')} hint={slugHint} hintTone={slugTone}>
            <input required dir="ltr" value={form.slug} onChange={(e) => set('slug', e.target.value.toLowerCase())} />
          </Field>
          <Field label={t('yourWorkspace')}>
            <div className="slug-preview">{slugState?.url || `${form.slug || 'your-company'}.nova.app`}</div>
          </Field>
          <Field label={t('country')}>
            <select value={form.country} onChange={(e) => set('country', e.target.value)}>
              {COUNTRIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </Field>
          <Field label={t('currency')}>
            <select value={form.currency} onChange={(e) => set('currency', e.target.value)}>
              {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </Field>
          <Field label={t('preferredLanguage')}>
            <select value={form.language} onChange={(e) => { set('language', e.target.value); setLocale(e.target.value); }}>
              <option value="ar">العربية</option><option value="en">English</option><option value="fr">Français</option>
            </select>
          </Field>
        </div>
        <button className="btn block" disabled={busy || slugState?.checking || slugState?.invalid || (slugState && slugState.available === false)}>
          {busy ? t('loading') : t('createAccount')}
        </button>
      </form>
      <p className="muted" style={{ textAlign: 'center', marginBlockStart: 20 }}>{t('haveAccount')} <a href="#/login" style={{ color: 'var(--brand)', fontWeight: 800 }}>{t('signIn')}</a></p>
    </AuthShell>
  );
}

/* ================= App shell ================= */
const NAV = [
  ['dashboard', '🏠', 'dashboard'], ['documents', '🧾', 'documents'], ['customers', '👥', 'customers'],
  ['suppliers', '🏭', 'suppliers'], ['catalog', '📦', 'catalog'], ['purchases', '🛒', 'purchases'],
  ['payments', '💳', 'payments'], ['reminders', '⏰', 'reminders'], ['recurring', '🔁', 'recurring'],
  ['reports', '📊', 'reports'], ['tax', '🛡️', 'taxCompliance'], ['team', '🤝', 'team'],
  ['subscription', '💎', 'subscription'], ['company', '🏢', 'companySettings'], ['audit', '📜', 'audit'],
];

function Shell({ route, children }) {
  const { t, me, meError, reloadMe } = useApp();
  const [open, setOpen] = useState(false);
  const user = me?.user || me || {};
  const company = me?.company || {};
  const signOut = async () => {
    try { await api.post('/api/auth/logout'); } catch { /* local sign-out must still work offline */ }
    finally { setToken(null); go(''); }
  };
  return (
    <div className="shell">
      <aside className={`sidebar ${open ? 'open' : ''}`}>
        <Logo />
        <div className="ws">
          <b>{company.name || company.company_name || t('workspace')}</b>
          <span className="small">{user.name || user.email || ''}</span>
        </div>
        {NAV.map(([key, ic, label]) => (
          <a key={key} href={`#/${key}`} className={`side-link ${route === key ? 'on' : ''}`} onClick={() => setOpen(false)}>
            <span className="ic">{ic}</span>{t(label)}
          </a>
        ))}
        <span className="spacer" />
        <button className="side-link" style={{ background: 'none', border: 'none', textAlign: 'start' }} onClick={signOut}>
          <span className="ic">↩</span>{t('signOut')}
        </button>
      </aside>
      <main className="main">
        <div className="topbar">
          <button className="btn ghost sm burger" onClick={() => setOpen(!open)} aria-label={t('menu')}>☰</button>
          <span className="spacer" />
          <LangSelect />
          <div className="avatar" title={user.email || ''}>{(user.name || user.email || 'N').slice(0, 1).toUpperCase()}</div>
        </div>
        {meError && (
          <div className="banner">📡<span><b>{t('backendDown')}.</b> {t('backendDownHint')}</span>
            <span className="spacer" /><button className="btn soft sm" onClick={reloadMe}>{t('retry')}</button></div>
        )}
        {children}
      </main>
    </div>
  );
}

/* ================= Dashboard ================= */
function docRow(d, locale, t) {
  return (
    <tr key={d.id} onClick={() => go(`documents/${d.id}`)} style={{ cursor: 'pointer' }}>
      <td><b>{d.number || `#${d.id}`}</b><div className="small muted">{t(`doc_${d.doc_type}`) === `doc_${d.doc_type}` ? d.doc_type : t(`doc_${d.doc_type}`)}</div></td>
      <td>{d.customer_name || '—'}</td>
      <td className="num">{fmtDate(locale, d.due_date || d.issue_date)}</td>
      <td className="num"><b>{fmtMoney(locale, d.total, d.currency)}</b></td>
      <td><StatusBadge status={d.status} /></td>
    </tr>
  );
}

function DocTable({ docs, emptyTitle }) {
  const { t, locale } = useApp();
  if (!docs?.length) return <Empty title={emptyTitle} />;
  return (
    <div className="table-wrap"><table>
      <thead><tr><th>{t('number')}</th><th>{t('customer')}</th><th>{t('dueDate')}</th><th>{t('total')}</th><th>{t('status')}</th></tr></thead>
      <tbody>{docs.map((d) => docRow(d, locale, t))}</tbody>
    </table></div>
  );
}

function Dashboard() {
  const { t, locale } = useApp();
  const analytics = useFetch('/api/analytics/summary');
  const docsQ = useFetch('/api/documents');
  const docs = asArray(docsQ.data);
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const isOpen = (d) => !['paid', 'cancelled', 'draft'].includes(String(d.status).toLowerCase());
  const overdue = docs.filter((d) => isOpen(d) && d.due_date && new Date(d.due_date) < today);
  const upcoming = docs.filter((d) => isOpen(d) && d.due_date && new Date(d.due_date) >= today)
    .sort((a, b) => new Date(a.due_date) - new Date(b.due_date)).slice(0, 6);
  const recent = [...docs].sort((a, b) => new Date(b.issue_date || 0) - new Date(a.issue_date || 0)).slice(0, 6);

  // KPI per currency: prefer analytics payload, fall back to deriving from real documents.
  const byCurrency = useMemo(() => {
    const a = analytics.data;
    const raw = a?.by_currency || a?.totals_by_currency || a?.per_currency || a?.currencies;
    if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
      return Object.entries(raw).map(([currency, v]) => ({
        currency,
        invoiced: v.invoiced ?? v.total_invoiced ?? v.revenue ?? v.total ?? 0,
        collected: v.collected ?? v.paid ?? v.total_paid ?? 0,
        outstanding: v.outstanding ?? v.balance_due ?? v.due ?? 0,
        overdue: v.overdue ?? v.overdue_amount ?? 0,
        count: v.documents ?? v.count ?? 0,
      }));
    }
    if (Array.isArray(raw) && raw.length) {
      return raw.map((v) => ({
        currency: v.currency || 'USD',
        invoiced: v.invoiced ?? v.total_invoiced ?? v.revenue ?? v.total ?? 0,
        collected: v.collected ?? v.paid ?? 0,
        outstanding: v.outstanding ?? v.balance_due ?? 0,
        overdue: v.overdue ?? 0, count: v.documents ?? v.count ?? 0,
      }));
    }
    const map = {};
    for (const d of docs) {
      const c = d.currency || 'USD';
      map[c] ||= { currency: c, invoiced: 0, collected: 0, outstanding: 0, overdue: 0, count: 0 };
      map[c].invoiced += Number(d.total) || 0;
      map[c].collected += Number(d.paid_amount) || 0;
      map[c].outstanding += Number(d.balance_due ?? ((Number(d.total) || 0) - (Number(d.paid_amount) || 0))) || 0;
      if (isOpen(d) && d.due_date && new Date(d.due_date) < today) map[c].overdue += Number(d.balance_due ?? d.total) || 0;
      map[c].count += 1;
    }
    return Object.values(map);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [analytics.data, docsQ.data]);

  const trend = useMemo(() => {
    const raw = analytics.data?.trend || analytics.data?.monthly || analytics.data?.revenue_trend;
    if (Array.isArray(raw) && raw.length) {
      return raw.map((p) => ({ label: p.label || p.month || p.period || p.date || '', value: Number(p.value ?? p.total ?? p.revenue ?? p.amount) || 0 }));
    }
    const map = {};
    for (const d of docs) {
      if (!d.issue_date) continue;
      const key = String(d.issue_date).slice(0, 7);
      map[key] = (map[key] || 0) + (Number(d.total) || 0);
    }
    return Object.entries(map).sort().slice(-8).map(([label, value]) => ({ label, value }));
  }, [analytics.data, docsQ.data]); // eslint-disable-line
  const maxTrend = Math.max(1, ...trend.map((p) => p.value));

  if (docsQ.loading && analytics.loading) return <><PageHead title={t('dashboard')} sub={t('dashboardSub')} /><Loading /></>;
  if (docsQ.error && analytics.error) return <><PageHead title={t('dashboard')} sub={t('dashboardSub')} /><div className="card"><ErrorState error={docsQ.error} onRetry={() => { docsQ.reload(); analytics.reload(); }} /></div></>;

  return (
    <>
      <PageHead title={t('dashboard')} sub={t('dashboardSub')}>
        <button className="btn" onClick={() => go('documents/new')}>＋ {t('createInvoice')}</button>
      </PageHead>
      <div className="row" style={{ marginBlockEnd: 18 }}>
        <span className="muted small" style={{ fontWeight: 800, textTransform: 'uppercase', letterSpacing: '.05em' }}>{t('quickActions')}</span>
        <button className="btn soft sm" onClick={() => go('documents/new')}>🧾 {t('createInvoice')}</button>
        <button className="btn soft sm" onClick={() => go('customers')}>👥 {t('addCustomer')}</button>
        <button className="btn soft sm" onClick={() => go('purchases')}>🛒 {t('addExpense')}</button>
        <button className="btn soft sm" onClick={() => go('reports')}>📊 {t('viewReports')}</button>
      </div>

      {byCurrency.length === 0 ? <div className="card"><Empty /></div> : byCurrency.map((c) => (
        <div key={c.currency}>
          <p className="muted small" style={{ fontWeight: 800 }}>{t('perCurrency')} · {c.currency}</p>
          <div className="kpi-grid">
            <div className="kpi"><div className="l">{t('kpiRevenue')}</div><div className="v num">{fmtMoney(locale, c.invoiced, c.currency)}</div><div className="s">{fmtNumber(locale, c.count)} {t('kpiDocuments')}</div></div>
            <div className="kpi"><div className="l">{t('kpiCollected')}</div><div className="v num">{fmtMoney(locale, c.collected, c.currency)}</div></div>
            <div className="kpi"><div className="l">{t('kpiOutstanding')}</div><div className="v num">{fmtMoney(locale, c.outstanding, c.currency)}</div></div>
            <div className="kpi"><div className="l">{t('kpiOverdue')}</div><div className="v num" style={{ color: c.overdue > 0 ? 'var(--bad)' : undefined }}>{fmtMoney(locale, c.overdue, c.currency)}</div></div>
          </div>
        </div>
      ))}

      <div className="dash-grid">
        <div className="card">
          <div className="row"><h3 style={{ margin: 0 }}>{t('trend')}</h3><span className="spacer" /><span className="small muted">{t('chartRevenue')}</span></div>
          {trend.length === 0 ? <Empty /> : (
            <div className="chart">
              {trend.map((p, i) => (
                <div className="col" key={i} title={`${p.label}: ${fmtNumber(locale, p.value)}`}>
                  <span className="small muted num">{fmtNumber(locale, p.value)}</span>
                  <div className="bar" style={{ height: `${Math.max(3, (p.value / maxTrend) * 100)}%` }} />
                  <span className="lab">{p.label}</span>
                </div>
              ))}
            </div>
          )}
        </div>
        <div className="card">
          <div className="row"><h3 style={{ margin: 0 }}>{t('upcomingDue')}</h3><span className="spacer" /><a href="#/documents" className="small" style={{ color: 'var(--brand)', fontWeight: 800 }}>{t('viewAll')}</a></div>
          <DocTable docs={upcoming} />
        </div>
      </div>
      <div className="dash-grid">
        <div className="card">
          <div className="row"><h3 style={{ margin: 0 }}>{t('recentDocuments')}</h3><span className="spacer" /><a href="#/documents" className="small" style={{ color: 'var(--brand)', fontWeight: 800 }}>{t('viewAll')}</a></div>
          <DocTable docs={recent} />
        </div>
        <div className="card">
          <h3 style={{ margin: '0 0 6px' }}>{t('overdueInvoices')}</h3>
          <DocTable docs={overdue.slice(0, 6)} />
        </div>
      </div>
    </>
  );
}

/* ================= Documents list ================= */
function Documents() {
  const { t, locale, notify } = useApp();
  const [type, setType] = useState('all');
  const [status, setStatus] = useState('all');
  const [q, setQ] = useState('');
  const query = type === 'all' ? '/api/documents' : `/api/documents?doc_type=${type}`;
  const { data, loading, error, reload } = useFetch(query);
  let docs = asArray(data);
  if (status !== 'all') docs = docs.filter((d) => String(d.status).toLowerCase() === status);
  if (q) docs = docs.filter((d) => `${d.number || ''} ${d.customer_name || ''}`.toLowerCase().includes(q.toLowerCase()));
  const statuses = ['draft', 'issued', 'sent', 'partially_paid', 'paid', 'overdue', 'cancelled'];
  const remove = async (d) => {
    if (!window.confirm(t('confirmDelete'))) return;
    try { await api.del(`/api/documents/${d.id}`); notify(t('deleted')); reload(); }
    catch (e) { notify(e.network ? t('backendDown') : e.message, true); }
  };
  return (
    <>
      <PageHead title={t('documents')} sub={t('documentsSub')}>
        <button className="btn" onClick={() => go(`documents/new${type !== 'all' ? `?type=${type}` : ''}`)}>＋ {t('newDocument')}</button>
      </PageHead>
      <div className="tabs">
        <button className={`tab ${type === 'all' ? 'on' : ''}`} onClick={() => setType('all')}>{t('all')}</button>
        {DOC_TYPES.map((dt) => <button key={dt} className={`tab ${type === dt ? 'on' : ''}`} onClick={() => setType(dt)}>{t(`doc_${dt}`)}</button>)}
      </div>
      <div className="toolbar">
        <div className="grow"><input placeholder={t('search')} value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <select aria-label={t('filterStatus')} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="all">{t('allStatuses')}</option>
          {statuses.map((s) => <option key={s} value={s}>{t(`status_${s}`)}</option>)}
        </select>
      </div>
      <div className="card">
        {loading ? <Loading /> : error ? <ErrorState error={error} onRetry={reload} /> : docs.length === 0 ? <Empty /> : (
          <div className="table-wrap"><table>
            <thead><tr><th>{t('number')}</th><th>{t('docType')}</th><th>{t('customer')}</th><th>{t('issueDate')}</th><th>{t('dueDate')}</th><th>{t('total')}</th><th>{t('balance')}</th><th>{t('status')}</th><th>{t('memberSince')}</th></tr></thead>
            <tbody>{docs.map((d) => (
              <tr key={d.id}>
                <td><a href={`#/documents/${d.id}`} style={{ fontWeight: 800, color: 'var(--brand)' }}>{d.number || `#${d.id}`}</a></td>
                <td>{t(`doc_${d.doc_type}`) === `doc_${d.doc_type}` ? d.doc_type : t(`doc_${d.doc_type}`)}</td>
                <td>{d.customer_name || '—'}</td>
                <td className="num">{fmtDate(locale, d.issue_date)}</td>
                <td className="num">{fmtDate(locale, d.due_date)}</td>
                <td className="num"><b>{fmtMoney(locale, d.total, d.currency)}</b></td>
                <td className="num">{fmtMoney(locale, d.balance_due, d.currency)}</td>
                <td><StatusBadge status={d.status} /></td>
                <td><div className="row" style={{ flexWrap: 'nowrap' }}>
                  <button className="btn soft sm" onClick={() => go(`documents/${d.id}`)}>{t('edit')}</button>
                  <button className="btn danger sm" onClick={() => remove(d)}>{t('delete')}</button>
                </div></td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
        {!loading && !error && <p className="small muted">{t('showing')} {fmtNumber(locale, docs.length)} {t('results')}</p>}
      </div>
    </>
  );
}

/* ================= Document editor ================= */
const blankLine = (taxRate = 0) => ({ description: '', quantity: 1, unit_price: 0, tax_rate: Number(taxRate) || 0, discount_percent: 0 });

function DocumentEditor({ id }) {
  const { t, locale, notify, me } = useApp();
  const isNew = !id || id === 'new';
  const params = new URLSearchParams(window.location.hash.split('?')[1] || '');
  const [doc, setDoc] = useState(null);
  const [loading, setLoading] = useState(!isNew);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [payOpen, setPayOpen] = useState(false);
  const [convertOpen, setConvertOpen] = useState(false);
  const customersQ = useFetch('/api/customers');
  const companyQ = useFetch('/api/company');
  const taxSettingsQ = useFetch('/api/tax/calculation-settings');
  const customers = asArray(customersQ.data);
  const taxRates = Array.isArray(taxSettingsQ.data?.rates) ? taxSettingsQ.data.rates : [];
  const taxSettings = taxSettingsQ.data || {};
  const company = companyQ.data?.company || companyQ.data || me?.company || {};
  const defaultTaxRate = Number(company.default_tax_rate) || 0;

  useEffect(() => {
    if (isNew) {
      if (!companyQ.data) return;
      const today = new Date().toISOString().slice(0, 10);
      const due = new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10);
      setDoc({
        doc_type: params.get('type') || 'invoice', customer_id: '', issue_date: today, due_date: due,
        currency: company.currency || 'USD', language: locale, status: 'draft', notes: '',
        discount_percent: 0, shipping: 0, lines: [blankLine(defaultTaxRate)],
      });
      return;
    }
    (async () => {
      try {
        const d = await api.get(`/api/documents/${id}`);
        setDoc({ ...d, lines: (d.lines?.length ? d.lines : [blankLine(defaultTaxRate)]) });
      } catch (e) { setError(e); } finally { setLoading(false); }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, defaultTaxRate, companyQ.data]);

  const totals = useMemo(() => computeTotals(doc?.lines || [], {
    discountPercent: doc?.discount_percent,
    shipping: doc?.shipping,
    taxInclusive: taxSettings.tax_inclusive,
    reverseCharge: taxSettings.reverse_charge,
  }), [doc?.lines, doc?.discount_percent, doc?.shipping, taxSettingsQ.data]);
  if (loading) return <Loading />;
  if (error) return <div className="card"><ErrorState error={error} onRetry={() => window.location.reload()} /></div>;
  if (!doc) return <Loading />;

  const set = (k, v) => setDoc((d) => ({ ...d, [k]: v }));
  const setLine = (i, k, v) => setDoc((d) => ({ ...d, lines: d.lines.map((l, j) => (j === i ? { ...l, [k]: v } : l)) }));
  const payload = () => ({
    doc_type: doc.doc_type,
    customer_id: doc.customer_id ? Number(doc.customer_id) || doc.customer_id : null,
    issue_date: doc.issue_date || null, due_date: doc.due_date || null,
    currency: doc.currency, language: doc.language, notes: doc.notes || '',
    discount_percent: Number(doc.discount_percent) || 0, shipping: Number(doc.shipping) || 0,
    lines: totals.lines.map((l) => ({
      description: l.description, quantity: Number(l.quantity) || 0, unit_price: Number(l.unit_price) || 0,
      tax_rate: Number(l.tax_rate) || 0, discount_percent: Number(l.discount_percent) || 0, line_total: l.line_total,
    })),
    subtotal: totals.subtotal, tax_total: totals.tax_total, total: totals.total,
  });
  const act = async (fn, msg) => {
    setBusy(true);
    try { const r = await fn(); notify(msg || t('actionDone')); return r; }
    catch (e) { notify(e.network ? t('backendDown') : (e.message || t('errorGeneric')), true); return null; }
    finally { setBusy(false); }
  };
  const save = async () => {
    if (isNew) {
      const r = await act(() => api.post('/api/documents', payload()), t('created'));
      if (r?.id) go(`documents/${r.id}`);
    } else {
      const r = await act(() => api.patch(`/api/documents/${doc.id}`, payload()), t('saved'));
      if (r) setDoc((d) => ({ ...d, ...r, lines: r.lines?.length ? r.lines : d.lines }));
    }
  };
  const action = (name) => act(async () => {
    const r = await api.post(`/api/documents/${doc.id}/${name}`, name === 'send' ? { channel: 'email' } : {});
    if (name === 'duplicate' && r?.id) go(`documents/${r.id}`);
    else if (r && typeof r === 'object') setDoc((d) => ({ ...d, ...r, lines: r.lines?.length ? r.lines : d.lines }));
    return r;
  });
  const dl = (kind) => act(() => download(`/api/documents/${doc.id}/${kind}`, `${doc.number || doc.id}.${kind === 'pdf' ? 'pdf' : 'xml'}`));
  const publicUrl = doc.public_token ? `${window.location.origin}${window.location.pathname}#/public/${doc.public_token}` : null;

  return (
    <>
      <PageHead title={isNew ? t('newDocument') : `${t(`doc_${doc.doc_type}`)} ${doc.number || ''}`} sub={t('previewSub')}>
        <button className="btn ghost" onClick={() => go('documents')}>← {t('back')}</button>
        <button className="btn" disabled={busy} onClick={save}>{busy ? t('loading') : t('save')}</button>
      </PageHead>
      <div className="editor-grid">
        <div className="card">
          <div className="form-grid">
            <Field label={t('docType')}>
              <select value={doc.doc_type} onChange={(e) => set('doc_type', e.target.value)}>
                {DOC_TYPES.filter((dt) => !isNew || !['credit_note', 'debit_note'].includes(dt))
                  .map((dt) => <option key={dt} value={dt}>{t(`doc_${dt}`)}</option>)}
              </select>
            </Field>
            <Field label={t('customer')}>
              <select value={doc.customer_id || ''} onChange={(e) => set('customer_id', e.target.value)}>
                <option value="">{t('selectCustomer')}</option>
                {customers.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </Field>
            <Field label={t('issueDate')}><input type="date" value={(doc.issue_date || '').slice(0, 10)} onChange={(e) => set('issue_date', e.target.value)} /></Field>
            <Field label={t('dueDate')}><input type="date" value={(doc.due_date || '').slice(0, 10)} onChange={(e) => set('due_date', e.target.value)} /></Field>
            <Field label={t('currency')}>
              <select value={doc.currency} onChange={(e) => set('currency', e.target.value)}>
                {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </Field>
            <Field label={t('language')}>
              <select value={doc.language || locale} onChange={(e) => set('language', e.target.value)}>
                <option value="ar">العربية</option><option value="en">English</option><option value="fr">Français</option>
              </select>
            </Field>
            <Field label={t('discount')}><input type="number" min="0" max="100" step="0.001" value={doc.discount_percent ?? 0} onChange={(e) => set('discount_percent', e.target.value)} /></Field>
            <Field label={t('shipping')}><input type="number" min="0" step="0.01" value={doc.shipping ?? 0} onChange={(e) => set('shipping', e.target.value)} /></Field>
          </div>
          {!isNew && <div className="row" style={{ marginBlockEnd: 14 }}><span className="muted small">{t('status')}</span><StatusBadge status={doc.status} />
            <span className="muted small">{t(doc.doc_type === 'credit_note' ? 'refundedAmount' : 'paidAmount')}: <b className="num">{fmtMoney(locale, doc.paid_amount, doc.currency)}</b></span>
            <span className="muted small">{t('balance')}: <b className="num">{fmtMoney(locale, doc.balance_due, doc.currency)}</b></span></div>}

          {taxRates.length > 0 && <datalist id="configured-tax-rates">
            {taxRates.map((rate, index) => <option key={index} value={rate.rate}>{rate.name}</option>)}
          </datalist>}
          <div className="table-wrap"><table>
            <thead><tr><th>{t('description')}</th><th>{t('quantity')}</th><th>{t('unitPrice')}</th><th>{t('discount')}</th><th>{t('taxRate')}</th><th>{t('lineTotal')}</th><th /></tr></thead>
            <tbody>
              {doc.lines.map((l, i) => (
                <tr key={i}>
                  <td style={{ minWidth: 190 }}><input className="line-input" value={l.description || ''} onChange={(e) => setLine(i, 'description', e.target.value)} /></td>
                  <td><input className="line-input" type="number" min="0" step="any" value={l.quantity} onChange={(e) => setLine(i, 'quantity', e.target.value)} /></td>
                  <td><input className="line-input" type="number" min="0" step="any" value={l.unit_price} onChange={(e) => setLine(i, 'unit_price', e.target.value)} /></td>
                  <td><input className="line-input" type="number" min="0" max="100" step="any" value={l.discount_percent} onChange={(e) => setLine(i, 'discount_percent', e.target.value)} /></td>
                  <td><input className="line-input" type="number" min="0" max="100" step="0.001" list={taxRates.length ? 'configured-tax-rates' : undefined} value={l.tax_rate} onChange={(e) => setLine(i, 'tax_rate', e.target.value)} /></td>
                  <td className="num"><b>{fmtMoney(locale, totals.lines[i]?.line_total, doc.currency)}</b></td>
                  <td><button className="btn danger sm" aria-label={t('removeLine')} disabled={doc.lines.length === 1}
                    onClick={() => setDoc((d) => ({ ...d, lines: d.lines.filter((_, j) => j !== i) }))}>✕</button></td>
                </tr>
              ))}
            </tbody>
          </table></div>
          <button className="btn soft sm" style={{ marginBlockStart: 12 }} onClick={() => setDoc((d) => ({ ...d, lines: [...d.lines, blankLine(defaultTaxRate)] }))}>＋ {t('addLine')}</button>
          <div style={{ height: 16 }} />
          <Field label={t('notes')}><textarea rows={3} value={doc.notes || ''} onChange={(e) => set('notes', e.target.value)} /></Field>
        </div>

        <div style={{ display: 'grid', gap: 18 }}>
          <div className="card totals-box">
            <h3 style={{ margin: '0 0 8px' }}>{t('previewTitle')}</h3>
            <div className="row"><span className="muted">{t('subtotal')}</span><span className="num">{fmtMoney(locale, totals.subtotal, doc.currency)}</span></div>
            {totals.discount_total > 0 && <div className="row"><span className="muted">{t('discount')}</span><span className="num">{fmtMoney(locale, -totals.discount_total, doc.currency)}</span></div>}
            <div className="row"><span className="muted">{t('taxTotal')}</span><span className="num">{fmtMoney(locale, totals.tax_total, doc.currency)}</span></div>
            {totals.shipping > 0 && <div className="row"><span className="muted">{t('shipping')}</span><span className="num">{fmtMoney(locale, totals.shipping, doc.currency)}</span></div>}
            <div className="row grand"><span>{t('grandTotal')}</span><span className="num">{fmtMoney(locale, totals.total, doc.currency)}</span></div>
          </div>
          <div className="card">
            <h3 style={{ margin: '0 0 14px' }}>{t('actions')}</h3>
            {isNew && <p className="small muted">{t('saveFirst')}</p>}
            <div style={{ display: 'grid', gap: 9 }}>
              <button className="btn block" disabled={busy} onClick={save}>{t('save')}</button>
              <button className="btn soft block" disabled={busy || isNew} onClick={() => action('issue')}>✔ {t('issue')}</button>
              <button className="btn soft block" disabled={busy || isNew} onClick={() => action('send')}>✉ {t('send')}</button>
              <button className="btn soft block" disabled={busy || isNew} onClick={() => action('remind')}>⏰ {t('remind')}</button>
              {doc.doc_type === 'credit_note' && doc.customer_id && !doc.supplier_id ? (
                <button className="btn ghost block" disabled={busy || isNew || !['issued', 'partially_refunded'].includes(doc.status) || Number(doc.balance_due) <= 0}
                  onClick={() => setPayOpen(true)}>↩ {t('refundCreditNote')}</button>
              ) : ['invoice', 'debit_note'].includes(doc.doc_type) && (!doc.supplier_id || doc.customer_id) ? (
                <button className="btn ghost block" disabled={busy || isNew || ['draft', 'cancelled'].includes(doc.status) || Number(doc.balance_due) <= 0}
                  onClick={() => setPayOpen(true)}>💳 {t('recordPayment')}</button>
              ) : null}
              <button className="btn ghost block" disabled={busy || isNew} onClick={() => dl('pdf')}>⬇ {t('downloadPdf')}</button>
              {['invoice', 'credit_note'].includes(doc.doc_type) && (
                <button className="btn ghost block" disabled={busy || isNew} onClick={() => dl('ubl')}>⬇ {t('downloadUbl')}</button>
              )}
              <button className="btn ghost block" disabled={busy || isNew} onClick={() => action('duplicate')}>⧉ {t('duplicate')}</button>
              <button className="btn ghost block" disabled={busy || isNew} onClick={() => setConvertOpen(true)}>⇄ {t('convert')}</button>
              {!isNew && <button className="btn danger block" disabled={busy} onClick={async () => {
                if (!window.confirm(t('confirmDelete'))) return;
                const r = await act(() => api.del(`/api/documents/${doc.id}`), t('deleted'));
                if (r !== null) go('documents');
              }}>{t('delete')}</button>}
            </div>
            {publicUrl && (
              <div style={{ marginBlockStart: 16 }}>
                <label>{t('publicLink')}</label>
                <div className="slug-preview" style={{ fontSize: 12.5 }}>{publicUrl}</div>
                <button className="btn soft sm" style={{ marginBlockStart: 9 }} onClick={async () => {
                  try { await navigator.clipboard.writeText(publicUrl); notify(t('copied')); } catch { notify(publicUrl); }
                }}>{t('copyLink')}</button>
              </div>
            )}
          </div>
        </div>
      </div>

      {payOpen && <PaymentModal doc={doc} refund={doc.doc_type === 'credit_note'} onClose={() => setPayOpen(false)} onDone={(r) => {
        setPayOpen(false);
        if (r && typeof r === 'object' && r.id && r.doc_type) setDoc((d) => ({ ...d, ...r }));
      }} />}
      {convertOpen && (
        <Modal title={t('convertTo')} onClose={() => setConvertOpen(false)}>
          <div style={{ display: 'grid', gap: 9 }}>
            {DOC_TYPES.filter((dt) => dt !== doc.doc_type).map((dt) => (
              <button key={dt} className="btn ghost block" disabled={busy} onClick={async () => {
                const r = await act(() => api.post(`/api/documents/${doc.id}/convert`, { target_type: dt }));
                setConvertOpen(false);
                if (r?.id) go(`documents/${r.id}`);
              }}>{t(`doc_${dt}`)}</button>
            ))}
          </div>
        </Modal>
      )}
    </>
  );
}

function PaymentModal({ doc, refund = false, onClose, onDone }) {
  const { t, notify } = useApp();
  const { busy, error, run } = useSubmit();
  const [form, setForm] = useState({
    amount: doc?.balance_due ?? doc?.total ?? '', method: 'bank_transfer', reference: '',
    payment_date: new Date().toISOString().slice(0, 10),
  });
  const submit = async (e) => {
    e.preventDefault();
    const payload = {
      amount: Number(form.amount), method: form.method,
      reference: form.reference, date: form.payment_date,
    };
    const r = await run(() => refund
      ? api.post(`/api/credit-notes/${doc.id}/refund`, payload)
      : api.post('/api/payments', { ...payload, document_id: doc.id, currency: doc.currency }));
    if (r !== null) { notify(t('created')); onDone(r.document || r); }
  };
  return (
    <Modal title={t(refund ? 'refundCreditNote' : 'recordPayment')} onClose={onClose}>
      {refund && <div className="banner info">{t('refundManualOnly')}</div>}
      {error && <div className="banner err">⚠️<span>{error}</span></div>}
      <form onSubmit={submit}>
        <Field label={`${t('amount')} (${doc.currency || ''})`}><input type="number" min="0" step="any" required value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} /></Field>
        <Field label={t('method')}>
          <select value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value })}>
            <option value="cash">{t('methodCash')}</option>
            <option value="bank_transfer">{t('methodBank')}</option>
            <option value="card">{t('methodCard')}</option>
            <option value="other">{t('methodOther')}</option>
          </select>
        </Field>
        <Field label={t('paymentDate')}><input type="date" value={form.payment_date} onChange={(e) => setForm({ ...form, payment_date: e.target.value })} /></Field>
        <Field label={t('reference')}><input value={form.reference} onChange={(e) => setForm({ ...form, reference: e.target.value })} /></Field>
        <div className="row"><button type="button" className="btn ghost" onClick={onClose}>{t('cancel')}</button><span className="spacer" />
          <button className="btn" disabled={busy}>{busy ? t('loading') : t('save')}</button></div>
      </form>
    </Modal>
  );
}

/* ================= Generic CRUD ================= */
// fields: [{key,label,type:'text|email|number|date|select|checkbox|textarea',options:[{value,labelKey|label}],required}]
function CrudPage({ title, sub, endpoint, fields, columns, extraActions, createLabel }) {
  const { t, locale, notify } = useApp();
  const { data, loading, error, reload } = useFetch(endpoint);
  const [q, setQ] = useState('');
  const [editing, setEditing] = useState(null); // {} = create, record = edit
  let rows = asArray(data);
  if (q) rows = rows.filter((r) => JSON.stringify(r).toLowerCase().includes(q.toLowerCase()));

  const remove = async (r) => {
    if (!window.confirm(t('confirmDelete'))) return;
    try { await api.del(`${endpoint}/${r.id}`); notify(t('deleted')); reload(); }
    catch (e) { notify(e.network ? t('backendDown') : e.message, true); }
  };
  const cell = (r, c) => {
    const v = r[c.key];
    if (c.render) return c.render(r);
    if (v === null || v === undefined || v === '') return '—';
    if (c.money) return <span className="num">{fmtMoney(locale, v, r.currency || c.currency)}</span>;
    if (c.multiCurrency) return <span>{Object.entries(v || {})
      .map(([currency, balance]) => `${currency}: ${fmtMoney(locale, balance.outstanding, currency)}`)
      .join(' · ') || '—'}</span>;
    if (c.date) return <span className="num">{fmtDate(locale, v)}</span>;
    if (c.status) return <StatusBadge status={v} />;
    if (typeof v === 'boolean') return v ? t('yes') : t('no');
    return String(v);
  };
  return (
    <>
      <PageHead title={title} sub={sub}>
        <button className="btn" onClick={() => setEditing({})}>＋ {createLabel || t('add')}</button>
      </PageHead>
      <div className="toolbar"><div className="grow"><input placeholder={t('search')} value={q} onChange={(e) => setQ(e.target.value)} /></div></div>
      <div className="card">
        {rows.some((r) => r.status === 'completed') && <div className="banner info">{t('refundManualOnly')}</div>}
        {loading ? <Loading /> : error ? <ErrorState error={error} onRetry={reload} /> : rows.length === 0 ? <Empty /> : (
          <div className="table-wrap"><table>
            <thead><tr>{columns.map((c) => <th key={c.key}>{t(c.label)}</th>)}<th>{t('actions')}</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id}>
                {columns.map((c) => <td key={c.key}>{cell(r, c)}</td>)}
                <td><div className="row" style={{ flexWrap: 'nowrap' }}>
                  {extraActions && extraActions(r, reload)}
                  <button className="btn soft sm" onClick={() => setEditing(r)}>{t('edit')}</button>
                  <button className="btn danger sm" onClick={() => remove(r)}>{t('delete')}</button>
                </div></td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
        {!loading && !error && <p className="small muted">{t('showing')} {fmtNumber(locale, rows.length)} {t('results')}</p>}
      </div>
      {editing && (
        <CrudForm endpoint={endpoint} fields={fields} record={editing}
          title={`${editing.id ? t('edit') : t('add')} — ${title}`}
          onClose={() => setEditing(null)}
          onDone={() => { setEditing(null); reload(); }} />
      )}
    </>
  );
}

function CrudForm({ endpoint, fields, record, title, onClose, onDone, method }) {
  const { t, notify } = useApp();
  const { busy, error, run } = useSubmit();
  const [form, setForm] = useState(() => Object.fromEntries(fields.map((f) => [
    f.key,
    f.type === 'json' && record?.[f.key] !== undefined
      ? JSON.stringify(record[f.key] ?? [], null, 2)
      : (record?.[f.key] ?? f.default ?? (f.type === 'checkbox' ? true : '')),
  ])));
  const submit = async (e) => {
    e.preventDefault();
    const body = {};
    for (const f of fields) {
      let v = form[f.key];
      if (f.type === 'number') v = v === '' ? null : Number(v);
      if (f.type === 'checkbox') v = !!v;
      if (f.type === 'json') {
        try { v = JSON.parse(v || '[]'); }
        catch { notify(t('invalidJson'), true); return; }
      }
      if (f.type === 'lines') {
        v = (v || []).map((line) => ({
          ...line,
          quantity: Number(line.quantity),
          unit_price: Number(line.unit_price),
          tax_rate: Number(line.tax_rate || 0),
          discount_percent: Number(line.discount_percent || 0),
        }));
      }
      if (v === '') v = null;
      body[f.key] = v;
    }
    const r = await run(() => (record?.id
      ? (method === 'PUT' ? api.put(`${endpoint}/${record.id}`, body) : api.patch(`${endpoint}/${record.id}`, body))
      : api.post(endpoint, body)));
    if (r !== null) { notify(record?.id ? t('updated') : t('created')); onDone(r); }
  };
  return (
    <Modal title={title} onClose={onClose}>
      {error && <div className="banner err">⚠️<span>{error}</span></div>}
      <form onSubmit={submit}>
        {fields.map((f) => (
          <Field key={f.key} label={f.type === 'checkbox' ? null : t(f.label)}>
            {f.type === 'checkbox' ? (
              <label className="check"><input type="checkbox" checked={!!form[f.key]} onChange={(e) => setForm({ ...form, [f.key]: e.target.checked })} />{t(f.label)}</label>
            ) : f.type === 'select' ? (
              <select required={f.required} value={form[f.key] ?? ''} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}>
                <option value="">—</option>
                {(f.options || []).map((o) => <option key={o.value} value={o.value}>{o.labelKey ? t(o.labelKey) : o.label}</option>)}
              </select>
            ) : f.type === 'lines' ? (
              <div style={{ display: 'grid', gap: 12 }}>
                {(form[f.key] || []).map((line, index) => (
                  <div className="card" key={index}>
                    <div className="form-grid">
                      <Field label={t('description')}>
                        <input required value={line.description || ''} onChange={(e) => {
                          const next = [...form[f.key]]; next[index] = { ...line, description: e.target.value };
                          setForm({ ...form, [f.key]: next });
                        }} />
                      </Field>
                      <Field label={t('quantity')}>
                        <input type="number" min="0.001" step="any" required value={line.quantity ?? 1} onChange={(e) => {
                          const next = [...form[f.key]]; next[index] = { ...line, quantity: e.target.value };
                          setForm({ ...form, [f.key]: next });
                        }} />
                      </Field>
                      <Field label={t('unitPrice')}>
                        <input type="number" min="0" step="0.01" required value={line.unit_price ?? 0} onChange={(e) => {
                          const next = [...form[f.key]]; next[index] = { ...line, unit_price: e.target.value };
                          setForm({ ...form, [f.key]: next });
                        }} />
                      </Field>
                      <Field label={t('taxRate')}>
                        <input type="number" min="0" max="100" step="any" value={line.tax_rate ?? 0} onChange={(e) => {
                          const next = [...form[f.key]]; next[index] = { ...line, tax_rate: e.target.value };
                          setForm({ ...form, [f.key]: next });
                        }} />
                      </Field>
                      <Field label={t('discountPercent')}>
                        <input type="number" min="0" max="100" step="any" value={line.discount_percent ?? 0} onChange={(e) => {
                          const next = [...form[f.key]]; next[index] = { ...line, discount_percent: e.target.value };
                          setForm({ ...form, [f.key]: next });
                        }} />
                      </Field>
                    </div>
                    <div className="row">
                      <span className="spacer" />
                      <button type="button" className="btn danger sm" disabled={(form[f.key] || []).length <= 1}
                        onClick={() => setForm({ ...form, [f.key]: form[f.key].filter((_, i) => i !== index) })}>
                        {t('removeLine')}
                      </button>
                    </div>
                  </div>
                ))}
                <button type="button" className="btn soft sm" onClick={() => setForm({
                  ...form, [f.key]: [...(form[f.key] || []), {
                    description: '', quantity: 1, unit_price: 0, tax_rate: 0, discount_percent: 0,
                  }],
                })}>＋ {t('addLine')}</button>
              </div>
            ) : f.type === 'json' ? (
              <textarea rows={8} spellCheck={false} value={form[f.key] ?? ''}
                onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
            ) : f.type === 'textarea' ? (
              <textarea rows={3} value={form[f.key] ?? ''} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
            ) : (
              <input type={f.type || 'text'} required={f.required} step={f.type === 'number' ? 'any' : undefined}
                value={form[f.key] ?? ''} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
            )}
          </Field>
        ))}
        <div className="row"><button type="button" className="btn ghost" onClick={onClose}>{t('cancel')}</button><span className="spacer" />
          <button className="btn" disabled={busy}>{busy ? t('loading') : t('save')}</button></div>
      </form>
    </Modal>
  );
}

const partyFields = [
  { key: 'name', label: 'nameField', required: true },
  { key: 'email', label: 'email', type: 'email' },
  { key: 'phone', label: 'phone' },
  { key: 'tax_id', label: 'taxId' },
  { key: 'address', label: 'address' },
  { key: 'city', label: 'city' },
  { key: 'country', label: 'country', type: 'select', options: COUNTRIES.map((c) => ({ value: c, label: c })) },
  { key: 'currency', label: 'currency', type: 'select', options: CURRENCIES.map((c) => ({ value: c, label: c })) },
  { key: 'notes', label: 'notes', type: 'textarea' },
];
const partyColumns = [
  { key: 'name', label: 'nameField' }, { key: 'email', label: 'email' }, { key: 'phone', label: 'phone' },
  { key: 'tax_id', label: 'taxId' }, { key: 'city', label: 'city' }, { key: 'country', label: 'country' },
  { key: 'balance', label: 'outstanding', money: true },
  { key: 'overdue', label: 'overdue', money: true },
  { key: 'balances_by_currency', label: 'balancesByCurrency', multiCurrency: true },
];

function Customers() {
  const { t } = useApp();
  return <CrudPage title={t('customersTitle')} sub={t('customersSub')} endpoint="/api/customers" fields={partyFields} columns={partyColumns} createLabel={t('addCustomer')} />;
}
function Suppliers() {
  const { t } = useApp();
  return <CrudPage title={t('suppliersTitle')} sub={t('suppliersSub')} endpoint="/api/suppliers" fields={partyFields} columns={partyColumns} />;
}
function Catalog() {
  const { t } = useApp();
  return <CrudPage title={t('catalogTitle')} sub={t('catalogSub')} endpoint="/api/catalog"
    fields={[
      { key: 'name', label: 'itemName', required: true },
      { key: 'sku', label: 'sku' },
      { key: 'category', label: 'category' },
      { key: 'description', label: 'description', type: 'textarea' },
      { key: 'price', label: 'unitPrice', type: 'number' },
      { key: 'currency', label: 'currency', type: 'select', options: CURRENCIES.map((c) => ({ value: c, label: c })) },
      { key: 'unit', label: 'unit' },
      { key: 'tax_rate', label: 'taxRate', type: 'number' },
      { key: 'active', label: 'activeField', type: 'checkbox' },
    ]}
    columns={[
      { key: 'name', label: 'itemName' }, { key: 'sku', label: 'sku' }, { key: 'category', label: 'category' },
      { key: 'price', label: 'unitPrice', money: true }, { key: 'unit', label: 'unit' }, { key: 'tax_rate', label: 'taxRate' },
    ]} />;
}

function Purchases() {
  const { t, notify } = useApp();
  const [paying, setPaying] = useState(null);
  const [history, setHistory] = useState(null);
  const suppliersQ = useFetch('/api/suppliers');
  const supplierOptions = asArray(suppliersQ.data).map((supplier) => ({
    value: supplier.id, label: supplier.name,
  }));
  return (
    <>
      <CrudPage title={t('purchasesTitle')} sub={t('purchasesSub')} endpoint="/api/purchases" createLabel={t('addExpense')}
        fields={[
          { key: 'number', label: 'purchaseNumber' },
          { key: 'supplier_id', label: 'supplier', type: 'select', options: supplierOptions },
          { key: 'category', label: 'category' },
          { key: 'amount', label: 'amount', type: 'number', required: true },
          { key: 'tax_amount', label: 'taxAmount', type: 'number', default: 0 },
          { key: 'currency', label: 'currency', type: 'select', default: 'USD',
            options: CURRENCIES.map((currency) => ({ value: currency, label: currency })) },
          { key: 'date', label: 'billDate', type: 'date' },
          { key: 'due_date', label: 'dueDate', type: 'date' },
          { key: 'notes', label: 'notes', type: 'textarea' },
        ]}
        columns={[
          { key: 'number', label: 'purchaseNumber' },
          { key: 'supplier_name', label: 'supplier' },
          { key: 'category', label: 'category' },
          { key: 'date', label: 'billDate', date: true },
          { key: 'total', label: 'total', money: true },
          { key: 'paid_amount', label: 'paidAmount', money: true },
          { key: 'balance_due', label: 'balanceDue', money: true },
          { key: 'status', label: 'status', status: true },
        ]}
        extraActions={(record, reload) => (
          <>
            <button className="btn soft sm" disabled={Number(record.balance_due) <= 0}
              onClick={() => setPaying({ record, reload })}>{t('pay')}</button>
            <button className="btn ghost sm" onClick={() => setHistory({ record, reload })}>{t('paymentHistory')}</button>
          </>
        )} />
      {paying && <AmountModal title={t('payNow')} initial={paying.record.balance_due ?? paying.record.total}
        onClose={() => setPaying(null)}
        onSubmit={async (payment) => {
          await api.post(`/api/purchases/${paying.record.id}/pay`, payment);
          notify(t('actionDone')); paying.reload(); setPaying(null);
        }} />}
      {history && <PurchasePaymentsHistory record={history.record} onChanged={history.reload} onClose={() => setHistory(null)} />}
    </>
  );
}

function AmountModal({ title, initial, onClose, onSubmit }) {
  const { t } = useApp();
  const { busy, error, run } = useSubmit();
  const [amount, setAmount] = useState(initial ?? '');
  const [method, setMethod] = useState('bank_transfer');
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [reference, setReference] = useState('');
  const [notes, setNotes] = useState('');
  return (
    <Modal title={title} onClose={onClose}>
      {error && <div className="banner err">⚠️<span>{error}</span></div>}
      <form onSubmit={async (e) => {
        e.preventDefault();
        await run(() => onSubmit({ amount: Number(amount), method, date, reference, notes }));
      }}>
        <Field label={t('amount')}><input type="number" min="0.01" step="0.01" required value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
        <Field label={t('method')}>
          <select value={method} onChange={(e) => setMethod(e.target.value)}>
            <option value="bank_transfer">{t('methodBank')}</option>
            <option value="cash">{t('methodCash')}</option>
            <option value="card">{t('methodCard')}</option>
            <option value="other">{t('methodOther')}</option>
          </select>
        </Field>
        <Field label={t('paymentDate')}><input type="date" required value={date} onChange={(e) => setDate(e.target.value)} /></Field>
        <Field label={t('reference')}><input value={reference} onChange={(e) => setReference(e.target.value)} /></Field>
        <Field label={t('notes')}><textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
        <div className="row"><button type="button" className="btn ghost" onClick={onClose}>{t('cancel')}</button><span className="spacer" />
          <button className="btn" disabled={busy}>{busy ? t('loading') : t('save')}</button></div>
      </form>
    </Modal>
  );
}

function PurchasePaymentsHistory({ record, onClose, onChanged }) {
  const { t, locale, notify } = useApp();
  const { data, loading, error, reload } = useFetch(`/api/purchases/${record.id}/payments`);
  const payments = asArray(data);
  const refund = async (payment) => {
    if (!window.confirm(t('confirmManualRefund'))) return;
    try {
      await api.post(`/api/purchases/${record.id}/payments/${payment.id}/refund`, {});
      notify(t('actionDone')); reload(); onChanged?.();
    } catch (err) {
      notify(err.network ? t('backendDown') : err.message, true);
    }
  };
  return (
    <Modal title={t('paymentHistory')} onClose={onClose}>
      {payments.some((payment) => payment.status === 'completed') && (
        <div className="banner info">{t('refundManualOnly')}</div>
      )}
      {loading ? <Loading /> : error ? <ErrorState error={error} onRetry={reload} /> : payments.length === 0 ? <Empty /> : (
        <div className="table-wrap"><table>
          <thead><tr><th>{t('paymentDate')}</th><th>{t('amount')}</th><th>{t('method')}</th><th>{t('reference')}</th><th>{t('status')}</th><th>{t('actions')}</th></tr></thead>
          <tbody>{payments.map((payment) => (
            <tr key={payment.id}>
              <td className="num">{fmtDate(locale, payment.date)}</td>
              <td className="num">{fmtMoney(locale, payment.amount, record.currency)}</td>
              <td>{t(({ cash: 'methodCash', bank_transfer: 'methodBank', card: 'methodCard', other: 'methodOther' })[payment.method] || 'methodOther')}</td><td>{payment.reference || '—'}</td>
              <td><StatusBadge status={payment.status} /></td>
              <td>{payment.status === 'completed' && (
                <button className="btn danger sm" onClick={() => refund(payment)}>{t('recordRefund')}</button>
              )}</td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </Modal>
  );
}

function Payments() {
  const { t, locale, notify } = useApp();
  const { data, loading, error, reload } = useFetch('/api/payments');
  const [creating, setCreating] = useState(false);
  const rows = asArray(data);
  const refund = async (r) => {
    if (!window.confirm(t('confirmManualRefund'))) return;
    try { await api.post(`/api/payments/${r.id}/refund`, {}); notify(t('actionDone')); reload(); }
    catch (e) { notify(e.network ? t('backendDown') : e.message, true); }
  };
  return (
    <>
      <PageHead title={t('paymentsTitle')} sub={t('paymentsSub')}>
        <button className="btn" onClick={() => setCreating(true)}>＋ {t('recordPayment')}</button>
      </PageHead>
      <div className="card">
        {rows.some((r) => r.status === 'completed') && <div className="banner info">{t('refundManualOnly')}</div>}
        {loading ? <Loading /> : error ? <ErrorState error={error} onRetry={reload} /> : rows.length === 0 ? <Empty /> : (
          <div className="table-wrap"><table>
            <thead><tr><th>{t('paymentDate')}</th><th>{t('documentRef')}</th><th>{t('customer')}</th><th>{t('method')}</th><th>{t('reference')}</th><th>{t('amount')}</th><th>{t('status')}</th><th>{t('actions')}</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id}>
                <td className="num">{fmtDate(locale, r.date || r.created_at)}</td>
                <td>{r.document_number || r.document_id || '—'}</td>
                <td>{r.customer_name || '—'}</td>
                <td>{r.method || '—'}</td>
                <td>{r.reference || '—'}</td>
                <td className="num"><b>{fmtMoney(locale, r.amount, r.currency)}</b></td>
                <td>{r.status ? <StatusBadge status={r.status} /> : '—'}</td>
                <td>{r.status === 'completed' ? <button className="btn danger sm" onClick={() => refund(r)}>{t('refund')}</button> : '—'}</td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </div>
      {creating && (
        <CrudForm endpoint="/api/payments" record={{}} title={t('recordPayment')}
          fields={[
            { key: 'document_id', label: 'documentRef', type: 'number', required: true },
            { key: 'amount', label: 'amount', type: 'number', required: true },
            { key: 'method', label: 'method', type: 'select', options: [
              { value: 'cash', labelKey: 'methodCash' }, { value: 'bank_transfer', labelKey: 'methodBank' },
              { value: 'card', labelKey: 'methodCard' }, { value: 'other', labelKey: 'methodOther' }] },
            { key: 'date', label: 'paymentDate', type: 'date' },
            { key: 'reference', label: 'reference' },
          ]}
          onClose={() => setCreating(false)} onDone={() => { setCreating(false); reload(); }} />
      )}
    </>
  );
}

function Recurring() {
  const { t, notify } = useApp();
  const customersQ = useFetch('/api/customers');
  const customerOptions = asArray(customersQ.data).map((customer) => ({
    value: customer.id, label: customer.name,
  }));
  const customerNames = new Map(customerOptions.map((option) => [Number(option.value), option.label]));
  return (
    <CrudPage title={t('recurringTitle')} sub={t('recurringSub')} endpoint="/api/recurring"
      fields={[
        { key: 'name', label: 'scheduleName', required: true },
        { key: 'customer_id', label: 'customer', type: 'select', options: customerOptions },
        { key: 'doc_type', label: 'docType', type: 'select', default: 'invoice',
          options: [{ value: 'invoice', labelKey: 'doc_invoice' }] },
        { key: 'interval', label: 'frequency', type: 'select', default: 'monthly',
          options: ['weekly', 'monthly', 'quarterly', 'annual'].map((frequency) => ({
            value: frequency, labelKey: frequency === 'annual' ? 'yearly' : frequency,
          })) },
        { key: 'next_date', label: 'nextRun', type: 'date' },
        { key: 'due_days', label: 'dueDays', type: 'number', default: 30 },
        { key: 'discount_percent', label: 'discountPercent', type: 'number', default: 0 },
        { key: 'shipping', label: 'shipping', type: 'number', default: 0 },
        { key: 'currency', label: 'currency', type: 'select', default: 'USD',
          options: CURRENCIES.map((currency) => ({ value: currency, label: currency })) },
        { key: 'language', label: 'language', type: 'select', default: 'en',
          options: [{ value: 'ar', labelKey: 'languageArabic' }, { value: 'en', labelKey: 'languageEnglish' }, { value: 'fr', labelKey: 'languageFrench' }] },
        { key: 'auto_issue', label: 'autoIssue', type: 'checkbox', default: true },
        { key: 'active', label: 'activeField', type: 'checkbox', default: true },
        { key: 'lines', label: 'invoiceLines', type: 'lines',
          default: [{ description: 'Subscription', quantity: 1, unit_price: 0, tax_rate: 0, discount_percent: 0 }]},
      ]}
      columns={[
        { key: 'name', label: 'scheduleName' },
        { key: 'customer_id', label: 'customer', render: (record) => customerNames.get(Number(record.customer_id)) || '—' },
        { key: 'doc_type', label: 'docType', render: (record) => t(`doc_${record.doc_type}`) },
        { key: 'interval', label: 'frequency', render: (record) => t(record.interval === 'annual' ? 'yearly' : record.interval) },
        { key: 'next_date', label: 'nextRun', date: true },
        { key: 'auto_issue', label: 'autoIssue' },
        { key: 'active', label: 'activeField' },
      ]}
      extraActions={(record, reload) => (
        <button className="btn soft sm" onClick={async () => {
          try { await api.post(`/api/recurring/${record.id}/run`, {}); notify(t('actionDone')); reload(); }
          catch (error) { notify(error.network ? t('backendDown') : error.message, true); }
        }}>{t('runNow')}</button>
      )} />
  );
}

/* ================= Reminders ================= */
function Reminders() {
  const { t, locale, notify } = useApp();
  const settingsQ = useFetch('/api/reminders/settings');
  const logsQ = useFetch('/api/reminders/logs');
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (settingsQ.data && !form) {
      const s = settingsQ.data.settings || settingsQ.data;
      setForm({
        enabled: s.enabled ?? s.is_enabled ?? false,
        days_before: Math.abs((s.offsets_days||[]).find((x)=>x<0) ?? -3), days_after: (s.offsets_days||[]).find((x)=>x>0) ?? 7,
        max_reminders: s.max_reminders ?? 3, channel: s.channel || 'email',
      });
    }
  }, [settingsQ.data]); // eslint-disable-line
  const save = async (e) => {
    e.preventDefault(); setBusy(true);
    try { await api.put('/api/reminders/settings', {
      enabled: form.enabled, channel: form.channel,
      offsets_days: [-Number(form.days_before), 0, Number(form.days_after)],
      max_reminders: Number(form.max_reminders),
    }); notify(t('saved')); }
    catch (err) { notify(err.network ? t('backendDown') : err.message, true); }
    finally { setBusy(false); }
  };
  const run = async () => {
    setBusy(true);
    try { await api.post('/api/reminders/run', {}); notify(t('actionDone')); logsQ.reload(); }
    catch (err) { notify(err.network ? t('backendDown') : err.message, true); }
    finally { setBusy(false); }
  };
  const logs = asArray(logsQ.data);
  return (
    <>
      <PageHead title={t('remindersTitle')} sub={t('remindersSub')}>
        <button className="btn" disabled={busy || !form?.enabled} onClick={run}>▶ {t('runReminders')}</button>
      </PageHead>
      <div className="dash-grid">
        <div className="card">
          <h3 style={{ marginTop: 0 }}>{t('reminderSettings')}</h3>
          {settingsQ.loading ? <Loading /> : settingsQ.error ? <ErrorState error={settingsQ.error} onRetry={settingsQ.reload} /> : form && (
            <form onSubmit={save}>
              <Field><label className="check"><input type="checkbox" checked={!!form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} />{t('enableReminders')}</label></Field>
              <div className="form-grid">
                <Field label={t('daysBefore')}><input type="number" min="0" value={form.days_before} onChange={(e) => setForm({ ...form, days_before: e.target.value })} /></Field>
                <Field label={t('daysAfter')}><input type="number" min="0" value={form.days_after} onChange={(e) => setForm({ ...form, days_after: e.target.value })} /></Field>
                <Field label={t('maxReminders')}><input type="number" min="0" value={form.max_reminders} onChange={(e) => setForm({ ...form, max_reminders: e.target.value })} /></Field>
                <Field label={t('channel')}>
                  <select value={form.channel} onChange={(e) => setForm({ ...form, channel: e.target.value })}>
                    <option value="email">{t('channelEmail')}</option>
                  </select>
                </Field>
              </div>
              <button className="btn" disabled={busy}>{busy ? t('loading') : t('save')}</button>
            </form>
          )}
        </div>
        <div className="card">
          <h3 style={{ marginTop: 0 }}>{t('reminderLogs')}</h3>
          {logsQ.loading ? <Loading /> : logsQ.error ? <ErrorState error={logsQ.error} onRetry={logsQ.reload} /> : logs.length === 0 ? <Empty /> : (
            <div className="table-wrap"><table>
              <thead><tr><th>{t('sentAt')}</th><th>{t('documentRef')}</th><th>{t('recipient')}</th><th>{t('channel')}</th><th>{t('status')}</th></tr></thead>
              <tbody>{logs.map((l, i) => (
                <tr key={l.id || i}>
                  <td className="num">{fmtDateTime(locale, l.sent_at || l.created_at)}</td>
                  <td>{l.document_number || l.document_id || '—'}</td>
                  <td>{l.recipient || l.email || '—'}</td>
                  <td>{l.channel || '—'}</td>
                  <td>{l.status ? <StatusBadge status={l.status} /> : '—'}</td>
                </tr>
              ))}</tbody>
            </table></div>
          )}
        </div>
      </div>
    </>
  );
}

/* ================= Reports ================= */
const REPORT_KINDS = [
  { key: 'sales', endpoint: 'sales' },
  { key: 'tax', endpoint: 'tax' },
  { key: 'customers', endpoint: 'customer-balances' },
  { key: 'payments', endpoint: 'collections' },
  { key: 'expenses', endpoint: 'expenses' },
  { key: 'aging', endpoint: 'aging' },
  { key: 'purchases', endpoint: 'purchases' },
];
function Reports() {
  const { t, locale, notify } = useApp();
  const [kind, setKind] = useState('sales');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [state, setState] = useState({ rows: null, totals: null, loading: false, error: null });
  const selected = REPORT_KINDS.find((item) => item.key === kind) || REPORT_KINDS[0];
  const reportUrl = (format = 'json') => {
    const params = new URLSearchParams();
    if (dateFrom) params.set('from', dateFrom);
    if (dateTo) params.set('to', dateTo);
    if (format !== 'json') params.set('format', format);
    const query = params.toString();
    return `/api/reports/${selected.endpoint}${query ? `?${query}` : ''}`;
  };
  const generate = async () => {
    if (dateFrom && dateTo && dateFrom > dateTo) {
      setState({ rows: null, totals: null, loading: false, error: new Error(t('invalidDateRange')) });
      return;
    }
    setState({ rows: null, totals: null, loading: true, error: null });
    try {
      const data = await api.get(reportUrl());
      const rows = Array.isArray(data) ? data : Array.isArray(data?.rows) ? data.rows : [];
      setState({ rows, totals: data?.totals ?? null, loading: false, error: null });
    } catch (error) {
      setState({ rows: null, totals: null, loading: false, error });
    }
  };
  useEffect(() => { generate(); }, [kind]); // eslint-disable-line
  const columns = state.rows?.length ? Object.keys(state.rows[0]) : [];
  const totalEntries = state.totals && typeof state.totals === 'object'
    ? Object.entries(state.totals) : [];
  return (
    <>
      <PageHead title={t('reportsTitle')} sub={t('reportsSub')}>
        <button className="btn ghost" disabled={state.loading} onClick={async () => {
          try { await download(reportUrl('csv'), `${kind}-report.csv`); }
          catch (e) { notify(e.network ? t('backendDown') : e.message, true); }
        }}>⬇ {t('downloadCsv')}</button>
        <button className="btn" disabled={state.loading} onClick={generate}>{t('generate')}</button>
      </PageHead>
      <div className="tabs">
        {REPORT_KINDS.map((item) => <button key={item.key} className={`tab ${kind === item.key ? 'on' : ''}`} onClick={() => setKind(item.key)}>{t(`report_${item.key}`)}</button>)}
      </div>
      <div className="card">
        <div className="form-grid">
          <Field label={t('startDate')}><input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} /></Field>
          <Field label={t('endDate')}><input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} /></Field>
        </div>
        {dateFrom && dateTo && dateFrom > dateTo && <p className="err">{t('invalidDateRange')}</p>}
      </div>
      {totalEntries.length > 0 && (
        <div className="grid two">
          {totalEntries.map(([currency, values]) => (
            <div className="card" key={currency}>
              <h3>{currency === 'total' ? t('reportTotals') : currency}</h3>
              {values && typeof values === 'object'
                ? Object.entries(values).map(([key, value]) => (
                  <div className="row" key={key}><span className="muted">{t(key) === key ? key.replace(/_/g, ' ') : t(key)}</span><strong className="num">{typeof value === 'number' ? fmtNumber(locale, value) : String(value ?? '—')}</strong></div>
                ))
                : <strong className="num">{typeof values === 'number' ? fmtNumber(locale, values) : String(values ?? '—')}</strong>}
            </div>
          ))}
        </div>
      )}
      <div className="card">
        {state.loading ? <Loading /> : state.error ? <ErrorState error={state.error} onRetry={generate} />
          : !state.rows?.length ? <Empty /> : (
            <div className="table-wrap"><table>
              <thead><tr>{columns.map((column) => <th key={column}>{column.replace(/_/g, ' ')}</th>)}</tr></thead>
              <tbody>{state.rows.map((row, index) => (
                <tr key={index}>{columns.map((column) => {
                  const value = row[column];
                  return <td key={column} className={typeof value === 'number' ? 'num' : ''}>
                    {typeof value === 'number' ? fmtNumber(locale, value) : String(value ?? '—')}
                  </td>;
                })}</tr>
              ))}</tbody>
            </table></div>
          )}
      </div>
    </>
  );
}
/* ================= Tax & compliance ================= */
function Tax() {
  const { t, notify } = useApp();
  const settingsQ = useFetch('/api/tax/settings');
  const complianceQ = useFetch('/api/compliance/status');
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (settingsQ.data && !form) {
      const settings = settingsQ.data.settings || settingsQ.data;
      setForm({
        country: settings.country || 'AE',
        tax_id: settings.tax_id || '',
        rates: Array.isArray(settings.rates) ? settings.rates : [],
        tax_inclusive: !!settings.tax_inclusive,
        reverse_charge: !!settings.reverse_charge,
        required_fields: Array.isArray(settings.required_fields) ? settings.required_fields : [],
        required_fields_text: Array.isArray(settings.required_fields) ? settings.required_fields.join(', ') : '',
      });
    }
  }, [settingsQ.data]); // eslint-disable-line
  const updateRate = (index, field, value) => setForm((current) => ({
    ...current,
    rates: current.rates.map((rate, i) => i === index
      ? { ...rate, [field]: field === 'rate' ? value : value } : rate),
  }));
  const addRate = () => setForm((current) => ({
    ...current, rates: [...current.rates, { name: '', rate: 0 }],
  }));
  const removeRate = (index) => setForm((current) => ({
    ...current, rates: current.rates.filter((_, i) => i !== index),
  }));
  const save = async (event) => {
    event.preventDefault();
    const normalizedRates = form.rates.map((rate) => ({
      name: String(rate.name || '').trim(),
      rate: Number(rate.rate),
    }));
    if (normalizedRates.some((rate) => !rate.name || !Number.isFinite(rate.rate) || rate.rate < 0 || rate.rate > 100)) {
      notify(t('invalidTaxRates'), true);
      return;
    }
    setBusy(true);
    try {
      await api.put('/api/tax/settings', {
        ...form,
        tax_id: String(form.tax_id || '').trim(),
        rates: normalizedRates,
        required_fields: form.required_fields_text.split(',').map((value) => value.trim()).filter(Boolean),
      });
      notify(t('saved'));
      settingsQ.reload();
      complianceQ.reload();
    } catch (error) {
      notify(error.network ? t('backendDown') : error.message, true);
    } finally {
      setBusy(false);
    }
  };
  const comp = complianceQ.data || null;
  const missing = Array.isArray(comp?.missing) ? comp.missing : [];
  const validationErrors = Array.isArray(comp?.validation_errors) ? comp.validation_errors : [];
  const submissions = Array.isArray(comp?.submissions) ? comp.submissions : [];
  const adapters = Array.isArray(comp?.adapters) ? comp.adapters : [];
  return (
    <>
      <PageHead title={t('taxTitle')} sub={t('taxSub')} />
      <div className="dash-grid">
        <div className="card">
          <h3 style={{ marginTop: 0 }}>{t('settings')}</h3>
          {settingsQ.loading ? <Loading /> : settingsQ.error ? <ErrorState error={settingsQ.error} onRetry={settingsQ.reload} /> : form && (
            <form onSubmit={save}>
              <Field label={t('country')}>
                <select value={form.country} onChange={(event) => setForm({ ...form, country: event.target.value })}>
                  {COUNTRIES.map((country) => <option key={country} value={country}>{country}</option>)}
                </select>
              </Field>
              <Field label={t('taxNumber')}>
                <input maxLength={100} value={form.tax_id} onChange={(event) => setForm({ ...form, tax_id: event.target.value })} />
              </Field>
              <div className="row" style={{ marginBlock: 14 }}>
                <strong>{t('taxRates')}</strong><span className="spacer" />
                <button type="button" className="btn soft sm" onClick={addRate}>＋ {t('addTaxRate')}</button>
              </div>
              {form.rates.map((rate, index) => (
                <div className="form-grid" key={index}>
                  <Field label={t('taxRateName')}>
                    <input maxLength={80} value={rate.name || ''} onChange={(event) => updateRate(index, 'name', event.target.value)} />
                  </Field>
                  <Field label={t('vatRate')}>
                    <div className="row">
                      <input type="number" min="0" max="100" step="0.001" value={rate.rate ?? 0} onChange={(event) => updateRate(index, 'rate', event.target.value)} />
                      <button type="button" className="btn danger sm" aria-label={t('removeTaxRate')} onClick={() => removeRate(index)}>×</button>
                    </div>
                  </Field>
                </div>
              ))}
              {form.rates.length === 0 && <p className="muted">{t('noTaxRates')}</p>}
              <Field>
                <label className="check"><input type="checkbox" checked={form.tax_inclusive} onChange={(event) => setForm({ ...form, tax_inclusive: event.target.checked })} />{t('taxInclusive')}</label>
              </Field>
              <Field>
                <label className="check"><input type="checkbox" checked={form.reverse_charge} onChange={(event) => setForm({ ...form, reverse_charge: event.target.checked })} />{t('reverseCharge')}</label>
              </Field>
              <Field label={t('requiredTaxFields')}>
                <input value={form.required_fields_text} onChange={(event) => setForm({
                  ...form, required_fields_text: event.target.value,
                })} placeholder="company_name, company_tax_id" />
              </Field>
              <button className="btn" disabled={busy}>{busy ? t('loading') : t('save')}</button>
            </form>
          )}
        </div>
        <div className="card">
          <div className="row"><h3 style={{ margin: 0 }}>{t('complianceStatus')}</h3><span className="spacer" />
            {typeof comp?.completeness === 'number' && <span className={`badge ${comp.completeness === 100 ? 'ok' : 'bad'}`}>{comp.completeness}%</span>}
          </div>
          {complianceQ.loading ? <Loading /> : complianceQ.error ? <ErrorState error={complianceQ.error} onRetry={complianceQ.reload} /> : !comp ? <Empty /> : (
            <div style={{ display: 'grid', gap: 14, marginBlockStart: 18 }}>
              <div><strong>{t('missingComplianceFields')}</strong>
                {missing.length ? <ul>{missing.map((field) => <li key={field}>{field.replace(/_/g, ' ')}</li>)}</ul> : <p className="muted">{t('noMissingFields')}</p>}
              </div>
              <div><strong>{t('documentValidation')}</strong>
                {validationErrors.length ? validationErrors.map((item, index) => (
                  <div className="row" key={index}><span>{item.number || `#${item.document_id}`}</span><span className="spacer" /><span className="muted">{item.error}</span></div>
                )) : <p className="muted">{t('noValidationErrors')}</p>}
              </div>
              {adapters.map((adapter) => (
                <div key={adapter.name}><strong>{adapter.name}</strong><p className="muted">{adapter.detail}</p></div>
              ))}
              {comp.note && <p className="muted">{comp.note}</p>}
              {submissions.length > 0 && <div><strong>{t('submissions')}</strong>
                {submissions.map((item) => <div className="row" key={item.id}><span>{item.adapter} · #{item.document_id}</span><span className="spacer" /><StatusBadge status={item.status} /></div>)}
              </div>}
            </div>
          )}
        </div>
      </div>
    </>
  );
}

/* ================= Team ================= */
function Team() {
  const { t, locale, notify } = useApp();
  const { data, loading, error, reload } = useFetch('/api/team');
  const [inviting, setInviting] = useState(false);
  const rows = asArray(data);
  const roles = ['owner', 'admin', 'accountant', 'finance_manager', 'sales', 'read_only'];
  const patch = async (r, body) => {
    try { await api.patch(`/api/team/${r.id}`, body); notify(t('updated')); reload(); }
    catch (e) { notify(e.network ? t('backendDown') : e.message, true); }
  };
  return (
    <>
      <PageHead title={t('teamTitle')} sub={t('teamSub')}>
        <button className="btn" onClick={() => setInviting(true)}>＋ {t('inviteMember')}</button>
      </PageHead>
      <div className="card">
        {loading ? <Loading /> : error ? <ErrorState error={error} onRetry={reload} /> : rows.length === 0 ? <Empty /> : (
          <div className="table-wrap"><table>
            <thead><tr><th>{t('nameField')}</th><th>{t('email')}</th><th>{t('role')}</th><th>{t('status')}</th><th>{t('actions')}</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id}>
                <td><b>{r.name || '—'}</b></td><td>{r.email || '—'}</td>
                <td>
                  <select style={{ width: 'auto', padding: '7px 10px' }} value={r.role || 'read_only'} disabled={r.role === 'owner'} aria-label={t('role')}
                    onChange={(e) => patch(r, { role: e.target.value })}>
                    {roles.map((role) => <option key={role} value={role}>{t(`role_${role}`)}</option>)}
                  </select>
                </td>
                <td>{r.status ? <StatusBadge status={r.status} /> : <StatusBadge status={r.active === false ? 'inactive' : 'active'} />}</td>
                <td className="num">{r.created_at ? fmtDate(locale, r.created_at) : ''}</td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </div>
      {inviting && (
        <CrudForm endpoint="/api/team/invite" record={{}} title={t('inviteMember')}
          fields={[
            { key: 'email', label: 'email', type: 'email', required: true },
            { key: 'role', label: 'role', type: 'select', options: roles.filter((r) => r !== 'owner').map((r) => ({ value: r, labelKey: `role_${r}` })) },
          ]}
          onClose={() => setInviting(false)} onDone={() => { setInviting(false); reload(); }} />
      )}
    </>
  );
}

/* ================= Subscription ================= */
function Subscription() {
  const { t, locale, notify } = useApp();
  const subQ = useFetch('/api/subscription');
  const plansQ = useFetch('/api/plans');
  const sub = subQ.data?.subscription || subQ.data || {};
  const plans = asArray(plansQ.data);
  const currentCode = sub.plan_code || sub.plan?.code || sub.plan?.name || sub.plan_name || sub.plan;
  const billingConfigured = Boolean(sub.billing_configured);
  const change = async (plan) => {
    if (!window.confirm(t('confirmAction'))) return;
    try {
      await api.post('/api/subscription/change', { plan: plan.code || plan.name || plan.id });
      notify(t('updated')); subQ.reload();
    } catch (e) { notify(e.network ? t('backendDown') : e.message, true); }
  };
  return (
    <>
      <PageHead title={t('subscriptionTitle')} sub={t('subscriptionSub')} />
      <div className="card" style={{ marginBlockEnd: 20 }}>
        {subQ.loading ? <Loading /> : subQ.error ? <ErrorState error={subQ.error} onRetry={subQ.reload} /> : (
          <div className="row" style={{ gap: 34 }}>
            <div><div className="muted small">{t('currentPlan')}</div><div style={{ fontSize: 26, fontWeight: 900 }}>{String(currentCode || '—')}</div></div>
            {sub.status && <div><div className="muted small">{t('status')}</div><StatusBadge status={sub.status} /></div>}
            {(sub.renews_at || sub.current_period_end) && <div><div className="muted small">{t('renewsOn')}</div><b className="num">{fmtDate(locale, sub.renews_at || sub.current_period_end)}</b></div>}
            {(sub.documents_used !== undefined || sub.usage !== undefined) && (
              <div><div className="muted small">{t('documentsUsed')}</div><b className="num">{fmtNumber(locale, sub.documents_used ?? sub.usage)}</b></div>
            )}
          </div>
        )}
      </div>
      <h3>{t('plans')}</h3>
      {plansQ.loading ? <Loading /> : plansQ.error ? <div className="card"><ErrorState error={plansQ.error} onRetry={plansQ.reload} /></div>
        : plans.length === 0 ? <div className="card"><Empty /></div> : (
          <div className="price-grid" style={{ gridTemplateColumns: 'repeat(auto-fit,minmax(240px,1fr))' }}>
            {plans.map((p) => {
              const isCurrent = String(p.code || p.name) === String(currentCode) || p.id === sub.plan_id;
              return (
                <div className="card" key={p.id || p.code || p.name} style={isCurrent ? { borderColor: 'var(--brand)', borderWidth: 2 } : undefined}>
                  <div className="row"><b style={{ fontSize: 18 }}>{p.name || p.code}</b>{isCurrent && <span className="badge brand">{t('currentPlan')}</span>}</div>
                  {p.description && <p className="muted small">{p.description}</p>}
                  <div style={{ fontSize: 36, fontWeight: 900, marginBlock: '12px 4px' }} className="num">
                    {fmtMoney(locale, p.price ?? p.monthly_price ?? 0, p.currency || 'USD')}
                    <span className="small muted"> {t('perMonth')}</span>
                  </div>
                  {Array.isArray(p.features) && <ul style={{ color: 'var(--muted)', lineHeight: 1.9, paddingInlineStart: 18 }}>
                    {p.features.map((f, i) => <li key={i}>{String(f)}</li>)}</ul>}
                  {p.document_limit !== undefined && <p className="small muted">{t('pfDocs')}: <b className="num">{p.document_limit ?? t('pfUnlimited')}</b></p>}
                  <button className={`btn block ${isCurrent ? 'ghost' : ''}`} disabled={isCurrent || (!billingConfigured && String(p.code || p.id || p.name).toLowerCase() !== 'free')} onClick={() => change(p)}>
                    {isCurrent ? t('currentPlan') : (!billingConfigured && String(p.code || p.id || p.name).toLowerCase() !== 'free' ? t('billingUnavailable') : t('changePlan'))}
                  </button>
                </div>
              );
            })}
          </div>
        )}
    </>
  );
}

/* ================= Company ================= */
function Company() {
  const { t, notify, reloadMe } = useApp();
  const { data, loading, error, reload } = useFetch('/api/company');
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (data && !form) {
      const c = data.company || data;
      setForm({
        name: c.name || '', legal_name: c.legal_name || '', email: c.email || '', phone: c.phone || '',
        website: c.website || '', address: c.address || '', city: c.city || '', country: c.country || 'AE',
        currency: c.currency || 'USD', language: c.language || 'ar', tax_id: c.tax_id || '',
        default_tax_rate: Number(c.default_tax_rate) || 0,
        registration_number: c.registration_number || '', invoice_prefix: c.invoice_prefix || '',
        brand_color: c.brand_color || '#2563eb', logo_url: c.logo_url || '',
        bank_details: c.bank_details || '', footer_text: c.footer_text || '',
      });
    }
  }, [data]); // eslint-disable-line
  const save = async (e) => {
    e.preventDefault(); setBusy(true);
    try { await api.patch('/api/company', form); notify(t('saved')); reloadMe(); }
    catch (err) { notify(err.network ? t('backendDown') : err.message, true); }
    finally { setBusy(false); }
  };
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  return (
    <>
      <PageHead title={t('companyTitle')} sub={t('companySub')} />
      <div className="card">
        {loading ? <Loading /> : error ? <ErrorState error={error} onRetry={reload} /> : form && (
          <form onSubmit={save}>
            <div className="form-grid">
              <Field label={t('companyName')}><input required value={form.name} onChange={(e) => set('name', e.target.value)} /></Field>
              <Field label={t('legalName')}><input value={form.legal_name} onChange={(e) => set('legal_name', e.target.value)} /></Field>
              <Field label={t('email')}><input type="email" value={form.email} onChange={(e) => set('email', e.target.value)} /></Field>
              <Field label={t('phone')}><input value={form.phone} onChange={(e) => set('phone', e.target.value)} /></Field>
              <Field label={t('website')}><input value={form.website} onChange={(e) => set('website', e.target.value)} /></Field>
              <Field label={t('address')}><input value={form.address} onChange={(e) => set('address', e.target.value)} /></Field>
              <Field label={t('city')}><input value={form.city} onChange={(e) => set('city', e.target.value)} /></Field>
              <Field label={t('country')}><select value={form.country} onChange={(e) => set('country', e.target.value)}>{COUNTRIES.map((c) => <option key={c} value={c}>{c}</option>)}</select></Field>
              <Field label={t('currency')}><select value={form.currency} onChange={(e) => set('currency', e.target.value)}>{CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}</select></Field>
              <Field label={t('preferredLanguage')}><select value={form.language} onChange={(e) => set('language', e.target.value)}>
                <option value="ar">العربية</option><option value="en">English</option><option value="fr">Français</option></select></Field>
              <Field label={t('taxNumber')}><input value={form.tax_id} onChange={(e) => set('tax_id', e.target.value)} /></Field>
              <Field label={t('registrationNumber')}><input value={form.registration_number} onChange={(e) => set('registration_number', e.target.value)} /></Field>
              <Field label={t('invoicePrefix')}><input value={form.invoice_prefix} onChange={(e) => set('invoice_prefix', e.target.value)} /></Field>
              <Field label={t('vatRate')}><input type="number" min="0" max="100" step="0.001" value={form.default_tax_rate} onChange={(e) => set('default_tax_rate', e.target.value)} /></Field>
              <Field label={t('logoUrl')}><input value={form.logo_url} onChange={(e) => set('logo_url', e.target.value)} /></Field>
              <Field label={t('primaryColor')}>
                <div className="row"><input type="color" style={{ width: 64, padding: 4, height: 46 }} value={form.brand_color} onChange={(e) => set('brand_color', e.target.value)} />
                  <input value={form.brand_color} onChange={(e) => set('brand_color', e.target.value)} /></div>
              </Field>
            </div>
            {form.logo_url && <img src={form.logo_url} alt={t('branding')} style={{ maxHeight: 64, marginBlockEnd: 14 }} onError={(e) => { e.currentTarget.style.display = 'none'; }} />}
            <Field label={t('bankDetails')}><textarea rows={2} value={form.bank_details} onChange={(e) => set('bank_details', e.target.value)} /></Field>
            <Field label={t('footerText')}><textarea rows={2} value={form.footer_text} onChange={(e) => set('footer_text', e.target.value)} /></Field>
            <button className="btn" disabled={busy}>{busy ? t('loading') : t('save')}</button>
          </form>
        )}
      </div>
    </>
  );
}

/* ================= Audit ================= */
function Audit() {
  const { t, locale } = useApp();
  const { data, loading, error, reload } = useFetch('/api/audit-logs');
  const rows = asArray(data);
  return (
    <>
      <PageHead title={t('auditTitle')} sub={t('auditSub')} />
      <div className="card">
        {loading ? <Loading /> : error ? <ErrorState error={error} onRetry={reload} /> : rows.length === 0 ? <Empty /> : (
          <div className="table-wrap"><table>
            <thead><tr><th>{t('timestamp')}</th><th>{t('actor')}</th><th>{t('actionField')}</th><th>{t('entity')}</th><th>{t('details')}</th></tr></thead>
            <tbody>{rows.map((r, i) => (
              <tr key={r.id || i}>
                <td className="num">{fmtDateTime(locale, r.created_at || r.timestamp)}</td>
                <td>{r.actor_name || r.actor || r.user_email || r.user_id || '—'}</td>
                <td><span className="badge info">{String(r.action || '—').replace(/_/g, ' ')}</span></td>
                <td>{[r.entity_type || r.entity, r.entity_id].filter(Boolean).join(' #') || '—'}</td>
                <td className="small muted">{typeof r.details === 'string' ? r.details : r.details ? JSON.stringify(r.details).slice(0, 140) : (r.description || '—')}</td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </div>
    </>
  );
}

/* ================= Public invoice ================= */
function PublicInvoice({ token }) {
  const { t, locale } = useApp();
  const { data, loading, error, reload } = useFetch(`/api/public/invoices/${encodeURIComponent(token)}`);
  const doc = data?.document || data?.invoice || data;
  const company = data?.company || doc?.company || {};
  return (
    <div className="public">
      <div className="sheet">
        <div className="row no-print" style={{ marginBlockEnd: 22 }}>
          <Logo /><span className="badge brand">{t('securePortal')}</span>
          <span className="spacer" /><LangSelect />
          {doc && !error && <button className="btn soft sm" onClick={() => window.print()}>⬇ {t('printDownload')}</button>}
        </div>
        {loading ? <Loading /> : error ? (
          error.status === 404
            ? <div className="state"><div className="icon">🔍</div><h3>{t('invoiceNotFound')}</h3></div>
            : <ErrorState error={error} onRetry={reload} />
        ) : doc && (
          <>
            <div className="head">
              <div>
                <div className="muted small">{t('issuedBy')}</div>
                <div style={{ fontSize: 24, fontWeight: 900 }}>{company.name || doc.company_name || t('brand')}</div>
                {company.tax_id && <div className="small muted">{t('taxNumber')}: {company.tax_id}</div>}
                {company.address && <div className="small muted">{company.address}</div>}
              </div>
              <div style={{ textAlign: 'end' }}>
                <div style={{ fontSize: 24, fontWeight: 900 }}>{t(`doc_${doc.doc_type}`) === `doc_${doc.doc_type}` ? t('doc_invoice') : t(`doc_${doc.doc_type}`)}</div>
                <div className="muted">{doc.number || ''}</div>
                <div style={{ marginBlockStart: 8 }}><StatusBadge status={doc.status} /></div>
              </div>
            </div>
            <div className="row" style={{ alignItems: 'flex-start', gap: 44, marginBlockEnd: 24 }}>
              <div><div className="muted small">{t('billedTo')}</div><b style={{ fontSize: 17 }}>{doc.customer_name || '—'}</b></div>
              <div><div className="muted small">{t('issueDate')}</div><b className="num">{fmtDate(locale, doc.issue_date)}</b></div>
              <div><div className="muted small">{t('dueDate')}</div><b className="num">{fmtDate(locale, doc.due_date)}</b></div>
              <div><div className="muted small">{t('balance')}</div><b className="num" style={{ color: 'var(--brand)' }}>{fmtMoney(locale, doc.balance_due, doc.currency)}</b></div>
            </div>
            <div className="table-wrap"><table>
              <thead><tr><th>{t('description')}</th><th>{t('quantity')}</th><th>{t('unitPrice')}</th><th>{t('discount')}</th><th>{t('taxRate')}</th><th>{t('lineTotal')}</th></tr></thead>
              <tbody>{(doc.lines || []).map((l, i) => (
                <tr key={i}>
                  <td>{l.description}</td>
                  <td className="num">{fmtNumber(locale, l.quantity)}</td>
                  <td className="num">{fmtMoney(locale, l.unit_price, doc.currency)}</td>
                  <td className="num">{fmtNumber(locale, l.discount_percent)}%</td>
                  <td className="num">{fmtNumber(locale, l.tax_rate)}%</td>
                  <td className="num"><b>{fmtMoney(locale, l.line_total, doc.currency)}</b></td>
                </tr>
              ))}</tbody>
            </table></div>
            <div style={{ maxWidth: 340, marginInlineStart: 'auto', marginBlockStart: 20 }} className="totals-box">
              <div className="row"><span className="muted">{t('subtotal')}</span><span className="num">{fmtMoney(locale, doc.subtotal, doc.currency)}</span></div>
              <div className="row"><span className="muted">{t('taxTotal')}</span><span className="num">{fmtMoney(locale, doc.tax_total, doc.currency)}</span></div>
              <div className="row"><span className="muted">{t('paidAmount')}</span><span className="num">{fmtMoney(locale, doc.paid_amount, doc.currency)}</span></div>
              <div className="row grand"><span>{t('grandTotal')}</span><span className="num">{fmtMoney(locale, doc.total, doc.currency)}</span></div>
            </div>
            {doc.notes && <p className="muted" style={{ marginBlockStart: 26 }}>{doc.notes}</p>}
            <p className="muted small" style={{ marginBlockStart: 30, textAlign: 'center' }}>{t('thankYou')} · {t('brand')}</p>
          </>
        )}
      </div>
    </div>
  );
}

/* ================= Root ================= */
export default function App() {
  const route = useHashRoute();
  const [locale, setLocaleState] = useState(() => {
    try { return localStorage.getItem('nova_einv_locale') || DEFAULT_LOCALE; } catch { return DEFAULT_LOCALE; }
  });
  const [toast, setToast] = useState(null);
  const [me, setMe] = useState(null);
  const [meError, setMeError] = useState(null);
  const t = useCallback((key) => translate(locale, key), [locale]);
  const setLocale = useCallback((loc) => {
    setLocaleState(loc);
    try { localStorage.setItem('nova_einv_locale', loc); } catch { /* noop */ }
  }, []);
  useEffect(() => {
    document.documentElement.lang = locale;
    document.documentElement.dir = locale === 'ar' ? 'rtl' : 'ltr';
    document.title = translate(locale, 'brand');
  }, [locale]);
  const notify = useCallback((msg, isError) => {
    setToast({ msg, isError });
    setTimeout(() => setToast(null), 3800);
  }, []);
  const reloadMe = useCallback(async () => {
    if (!getToken()) return;
    try { setMe(await api.get('/api/auth/me')); setMeError(null); }
    catch (e) {
      if (e.status === 401) { setToken(null); setMe(null); go('login'); }
      else setMeError(e);
    }
  }, []);
  const page = route[0] || '';
  const isApp = NAV.some(([k]) => k === page);
  useEffect(() => { if (isApp) reloadMe(); }, [isApp, page, reloadMe]);
  useEffect(() => { if (isApp && !getToken()) go('login'); }, [isApp, page]);

  const ctx = useMemo(() => ({ locale, setLocale, t, notify, me, meError, reloadMe }),
    [locale, setLocale, t, notify, me, meError, reloadMe]);

  let view;
  if (page === 'login') view = <Login />;
  else if (page === 'register') view = <Register />;
  else if (page === 'public') view = <PublicInvoice token={route[1] || ''} />;
  else if (isApp) {
    let inner;
    switch (page) {
      case 'dashboard': inner = <Dashboard />; break;
      case 'documents': inner = route[1] ? <DocumentEditor id={route[1]} /> : <Documents />; break;
      case 'customers': inner = <Customers />; break;
      case 'suppliers': inner = <Suppliers />; break;
      case 'catalog': inner = <Catalog />; break;
      case 'purchases': inner = <Purchases />; break;
      case 'payments': inner = <Payments />; break;
      case 'reminders': inner = <Reminders />; break;
      case 'recurring': inner = <Recurring />; break;
      case 'reports': inner = <Reports />; break;
      case 'tax': inner = <Tax />; break;
      case 'team': inner = <Team />; break;
      case 'subscription': inner = <Subscription />; break;
      case 'company': inner = <Company />; break;
      case 'audit': inner = <Audit />; break;
      default: inner = <Dashboard />;
    }
    const brandColor = me?.company?.brand_color || '#5b5bd6';
    view = <div style={{ '--brand': brandColor, '--grad': `linear-gradient(120deg, ${brandColor}, ${brandColor} 45%, var(--brand2))` }}>
      <Shell route={page}>{inner}</Shell>
    </div>;
  } else view = <Landing />;

  return (
    <Ctx.Provider value={ctx}>
      {view}
      {toast && <div className="toast" style={toast.isError ? { background: 'var(--bad)' } : undefined}>{toast.msg}</div>}
    </Ctx.Provider>
  );
}
