# Cost registry

Date 2026-12-15. Owner: Claude Code (FB-001). Marks: **V** read at the primary source, **S** secondary source, **A** assumption, **U** unknown. Detail and sources are in [providers.md](providers.md), [india-providers.md](../research/india-providers.md), [pricing-and-unit-economics.md](../../founder-track/pricing-and-unit-economics.md), [company-and-ip-checklist.md](../../founder-track/company-and-ip-checklist.md) and [regulatory-gates.md](../research/regulatory-gates.md). Nothing here has been bought.

## Spending rules in force

| Rule | Source |
|---|---|
| Default extra spend is ₹0; ceiling ₹5,000 a month; every paid service needs the founder's approval first | Founder answers, Plan §2 |
| The cost meter refuses calls at the monthly cap; paid providers are off by default | Plan §9 |
| Spent so far on Finbuzz: ₹0. Free tools only (open-source software, a private GitHub repository, free tiers) | This session |

## One-off and yearly items

| Item | Amount | Mark | Needed by |
|---|---|---|---|
| NSE end-of-day prices, one segment, one site or medium | ₹1,00,000 a year (₹8,333 a month) before tax (V). A second display medium is priced as a second licence, ₹2,00,000 in total; an extra delivery *channel* adds 50% of the fixed fee instead, ₹1,50,000 in total (V, per the tariff and [india-providers.md](../research/india-providers.md) §4.1). **Which of the two applies to an MCP server is unknown** pending written confirmation from NSE Data & Analytics | V; MCP classification UNKNOWN | Public display or India-verified status |
| NSE end-of-day corporate data | ₹5,00,000 a year per site | V | Filings and results features |
| NSE real-time vendor data (software) | ₹25,50,000 a year plus ₹875 per user a month | V | Not planned |
| BSE end-of-day file, individual use | ₹35,000 a year (₹2,917 a month); redistribution ₹1,50,000 | V (Feb 2025 sheet) | Private India-verified checks. No display to others |
| NSE Indices data | Unknown | U | Index members and weights |
| Trademark filing, per class | ₹4,500 individual or startup; ₹9,000 others | V | Before launch, after attorney check |
| SEBI research analyst fees (body corporate or LLP) | ₹20,000 application + ₹30,000 registration, then ₹5,000 every five years; deposit ₹1 lakh to ₹10 lakh by client count | V | Only if registering |
| NSE algo-provider empanelment | ₹1 crore minimum net worth; ISO 27001:2022 audit and half-yearly security tests: cost unknown | V (requirement), U (cost) | Only for the live-trading-for-others route |
| Company incorporation | No government fee up to ₹15 lakh authorised capital; stamp duty and signatures extra | V (private company), S (others) | Before signing any licence |
| Lawyer, accountant, trademark attorney fees | Unknown | U | Before any filing or launch |

## Monthly running costs

| Item | Amount | Mark | When |
|---|---|---|---|
| Local development (containers, PostgreSQL, Temporal or DBOS) | ₹0 | V | Now |
| Mumbai cloud: 8 GB server plus 4 GB database | About ₹9,641 a month ($104) | Unit prices V, size and region A | Phase 8 rehearsal |
| Agent inference, medium run (60,000 tokens in, 5,000 out) | Haiku ₹0.79; Sonnet ₹15.76; Opus ₹31.52 per run | V (prices), A (token counts) | Once an API key is approved |
| Anthropic API key for development tests | Pay as used; not approved | V | Phase 2 request |
| Payment fee | 2.36% of the amount charged | V | Phase 8 |
| GST on sales | 18% | A | Phase 8 |
| Upstox API | Free for personal use; own private use only | V | Private data now |
| Zerodha Kite Connect | ₹500 a month | V | Only for the founder's own execution tests |
| Dhan data API | ₹499 plus GST a month | V | Optional second private source |
| FMP (US data) | About $139 a month, $99 billed yearly | S (site blocked) | Only for US verification against upstream's default |
| Alpaca market data | $99 a month | V | Optional |
| FINVIZ Elite | $39.50 a month or $299.50 a year | V | Only for the skills that call it |
| Fundamentals vendors (India) | ₹499 to ₹3,999 a month for the cheap ones; rights unknown | S | Before any India fundamentals skill is verified |

## What the ceiling allows

| Option | Monthly | Within ₹5,000? |
|---|---|---|
| Everything on the free list (Upstox private, local run) | ₹0 | Yes |
| Plus BSE end-of-day file for private checks | ₹2,917 | Yes, if approved |
| Plus Dhan data (₹499) and Kite Connect (₹500), before GST | ₹3,916 with the BSE file | Yes, but only if all three are approved |
| NSE end-of-day for any display | ₹8,333 before tax | No |
| Mumbai server for a private rehearsal | ₹9,641 | No |

India-verified status needs rights to the data, not only access. At today's prices no combination within the ceiling gives a product that can display Indian prices to users.

## Break-even from the pricing work (assumptions, not findings)

At ₹999 a month with web AI runs: **36 to 152 paying users** to cover an end-of-day licence, depending on data scope. A real-time launch does not break even at ₹999 or below. Rates a user would pay elsewhere cluster at roughly ₹150 to ₹900 a month for research tools and ₹1,000 and above for strategy tools ([pricing document](../../founder-track/pricing-and-unit-economics.md) §2).

## Approvals the founder may be asked for

| Request | When | Why |
|---|---|---|
| Anthropic API key and a monthly cap | Phase 2 | Live checks of agent quality and the optional Claude SDK adapter |
| BSE end-of-day file, ₹35,000 a year | After Phase 0 approval | Private India-verified checks of price-based skills |
| Trademark attorney and securities counsel | Before any filing or launch | Name conflict with finbuzz.app; regulatory gates |
| Hosting | Phase 8 | Mumbai rehearsal |
