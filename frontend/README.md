# NOVA E-Invoicing — Frontend

React + Vite (JavaScript), hash routing, Arabic (default, RTL) / English / French.

## Run
```bash
npm install
npm run dev      # http://localhost:5173
npm test         # node --test: i18n parity + totals helper
npm run build    # production build into dist/
```

## Configuration
- `VITE_API_BASE_URL` — API base URL (default `http://localhost:8000`), see `.env.example`.
- Auth token is stored in `localStorage` under `nova_einv_token`.
- UI language persists in `localStorage` under `nova_einv_locale` (default `ar`, RTL).

## Routes (hash)
`#/` landing · `#/login` · `#/register` · `#/dashboard` · `#/documents` · `#/documents/new` ·
`#/documents/{id}` editor · `#/customers` · `#/suppliers` · `#/catalog` · `#/purchases` ·
`#/payments` · `#/reminders` · `#/recurring` · `#/reports` · `#/tax` · `#/team` ·
`#/subscription` · `#/company` · `#/audit` · `#/public/{token}` public invoice portal.
