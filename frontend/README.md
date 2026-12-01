# Liquidity Intelligence: web interface

Next.js (App Router) + React + TypeScript + Tailwind CSS + GSAP. Pages are React Server
Components that read the platform's API; only interactive parts (charts, tables, the
analyst chat, the mobile menu) are client components. The analyst calls the API through
a Server Action, so the browser never talks to the API or the database.

| Route | Page |
|---|---|
| `/tresorerie` | cash position and 13-week forecast by scenario |
| `/bfr` | operating cycle, working capital ratios, revenue, EBITDA, margin |
| `/risque` | receivables aging, customers by risk level |
| `/analyste` | questions to the SQL analyst agent |
| `/note` | latest treasury note |
| `/operations` | evaluation gate, ingestion runs, data quality, agent activity |

```bash
uv run liquidity api            # from the repository root: read-only API on :8030
npm install
npm run dev                     # http://localhost:3020
npm run typecheck && npm run lint && npm run build
docker build -t liquidity-web .   # standalone server on :3000
```

`LIQUIDITY_API_URL` (server-side only) points to the API; see `.env.example`.

## Design system

Tokens live in `src/app/globals.css` (light theme): an off-white canvas, white floating
cards, deep navy (`ledger`) for the brand and the base scenario, a navy-to-sunrise range
for everything else (`steel`, `sky`, `mist`, `sunrise`), and a light dawn gradient for each
page's key card. Type is Manrope with tabular numerals, plus Instrument Serif italic for a
few words in titles. Every text color meets WCAG AA contrast. Agent output is rendered by
a small Markdown component that builds React elements (no raw HTML).

Motion (GSAP, `useGSAP`): one orchestrated entrance per page (on the treasury page the
cash figure counts up from last month and the base forecast line is drawn; elsewhere
lines draw and bars grow), then motion only in answer to an action (week selection,
operating cycle bars, new chat answers, mobile menu).
`prefers-reduced-motion` shows final states immediately.
