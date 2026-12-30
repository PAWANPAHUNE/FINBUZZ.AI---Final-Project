# Finbuzz regulatory gates (India first, US in brief)

Sources read 2026-12-14. Owner: regulatory research (FB-001, Phase 0).

> **This is research, not legal advice.** It records what primary sources say and where they are silent. Every "Yes / No / Unclear" below is a research reading for planning. It is not a legal conclusion. Securities counsel must confirm each gate before public launch (see [lawyer briefing](../../founder-track/lawyer-briefing.md)).

## How to read this file

| Mark | Meaning |
| --- | --- |
| VERIFIED | Read at the primary source (regulator, exchange, statute, official broker terms) on 2026-12-14. Quoted text is copied from it. |
| CHECKED PARAPHRASE | The provision was read at the primary source on 2026-12-14 and the cell restates it in other words, without a copied quotation. The source files are not committed to this repository, so a reader cannot check the figure offline. Counsel confirms each against the operative text before anything relies on it (Codex review of 2026-12-15, finding 16). |
| SECONDARY | From a secondary source (law firm, news, mirror) or a search summary. Treat it as unconfirmed. |
| UNKNOWN | Not found or not opened. Do not rely on it. |

"Circular" means a SEBI or exchange circular. A "press release" (PR) is not a circular. The two are kept separate below.

## 1. Research Analyst (RA) Regulations

### 1.1 Which text is current

| Item | Finding | Mark |
| --- | --- | --- |
| Current consolidated text | SEBI (Research Analysts) Regulations, 2014, "Amended upto October 10, 2026". https://www.sebi.gov.in/sebi_data/attachdocs/oct-2026/1792127227860.pdf | VERIFIED |
| Version cited in Plan §3 | https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1785912002778.pdf is the text "Amended upto November 25, 2025". It is superseded. | VERIFIED |
| What changed | A text diff found one material change: reg 2(1)(ia) "institutional investor" and a proviso to reg 25(1)(vii) that drops mandatory call recording for institutional clients, w.e.f. 09-11-2026. The definitions quoted below did not change. | VERIFIED (own diff of the two PDFs) |
| Master circular | SEBI Master Circular for Research Analysts, HO/38/12/11(1)2026-MIRSD-POD/I/4360/2026, 6 Feb 2026. https://www.sebi.gov.in/sebi_data/attachdocs/feb-2026/1770375507051.pdf | CHECKED PARAPHRASE |
| Later RA circulars seen | Call-recording circular HO/38/11/(9)2026-MIRSD-POD/I/24272/2026, 23 Oct 2026, https://www.sebi.gov.in/sebi_data/attachdocs/oct-2026/1792753022042.pdf. Social-media registration disclosure circular, 26 Feb 2026, https://www.sebi.gov.in/sebi_data/attachdocs/feb-2026/1772103201432.pdf. Not analysed in depth. | VERIFIED (existence); content UNKNOWN |

### 1.2 Definitions (quoted from the Oct 2026 text)

| Term | Wording | Mark |
| --- | --- | --- |
| Research analyst, reg 2(1)(u) | "“research analyst” means a person who, for consideration, is engaged in the business of providing research services and includes a part-time research analyst" | VERIFIED |
| Consideration, reg 2(1)(fa) | "any form of economic benefit including non-cash benefit, received or receivable, directly or indirectly, in any form whether from client or otherwise for providing research services". A free tier is not automatically outside this. Master circular 1.8(b) gives the example of a broker that charges no research fee but earns from other services. | VERIFIED |
| Research report, reg 2(1)(w) | "any written or electronic communication that includes research analysis or research recommendation or an opinion concerning securities or public offer, providing a basis for investment decision". | VERIFIED |
| Report exclusions, reg 2(1)(w) | "(i) comments on general trends in the securities market; (ii) discussions on the broad-based indices; (iii) commentaries on economic, political or market conditions; (iv) periodic reports … for unit holders of mutual fund or AIF or clients of portfolio managers and investment advisers; (v) internal communications that are not given to current or prospective clients; (vi) … offer documents or prospectus…; (vii) statistical summaries of financial data of the companies; (viii) technical analysis relating to the demand and supply in a sector or the index; (ix) any other communication which the Board may specify" | VERIFIED |
| Research services, reg 2(1)(wa) | i. preparation or publication of research report or content; ii. providing or issuing research report or analysis; iii. "making 'buy/sell/hold' recommendation"; iv. "giving price target or stop loss target"; v. "offering an opinion concerning public offer"; vi. "recommending model portfolio"; vii. "providing trading calls"; viii. "any other service of similar nature or character, with respect to securities that are listed or proposed to be listed in a stock exchange, whether or not any such person has the job title… to the clients or other persons or group of persons or general public". | VERIFIED |
| Trading calls, reg 2(1)(zc) | "intraday, ultra-short duration, non-delivery based (other than hedging) recommendation or any recommendation related to securities that are not personalized or investor specific." | VERIFIED |
| Price target, reg 2(1)(o) | "expectations of research analyst on the future performance of specific securities". | VERIFIED |
| Model portfolio, master circular Annexure A | "a basket of securities for which a research report is issued by a RA recommending the relevant weightages for one or more securities". A list without weightages is not a model portfolio. A model portfolio needs a factsheet, methodology, labelling, horizon, rationale, and launch and update dates. | VERIFIED |
| Technical analysis, master circular FAQ 5 | A buy/sell/hold call on a security "based on any methodology (including the technical analysis) is not exempted". Sector or index technical analysis is exempt. FAQ 36: a timestamped chart alone is not enough rationale. | VERIFIED |

**Planning consequence (research reading).** Screens on user-set rules, raw facts and "statistical summaries of financial data" sit near the exclusions. A rating, price target, stop-loss level, buy/sell/hold label, weighted basket or trading call on a listed security sits inside "research services". The method (AI, rules, technicals) does not change this.

### 1.3 Registration, qualifications, deposits, fees, AI duties

| Topic | Finding | Mark |
| --- | --- | --- |
| Duty to register, reg 3(1) | "no person shall act as a research analyst or research entity or hold itself out as a research analyst unless he has obtained a certificate of registration". | VERIFIED |
| Persons outside India, reg 4 | A person outside India issuing research on Indian-listed securities needs an agreement with a SEBI-registered RA. | CHECKED PARAPHRASE |
| Qualification, reg 7 | A graduate degree from a recognised university or institution, or a CFA Charter, plus the relevant NISM certification. Alternatively the NISM PG Program in Securities Market (Research Analysis). Certification must be renewed before it expires. | CHECKED PARAPHRASE |
| Deposit, master circular 1.2 | Up to 150 clients ₹1 lakh. 151–300 ₹2 lakh. 301–1,000 ₹5 lakh. 1,001+ ₹10 lakh. Held in liquid or overnight MF units or a bank deposit, with a lien to the RA Administration and Supervisory Body (RAASB, BSE). FAQ 15: no capital-adequacy requirement. | CHECKED PARAPHRASE |
| Part-time RA, reg 13(iv) | At most 75 clients. | CHECKED PARAPHRASE |
| Personal trading, reg 16(2) | No dealing in a recommended security 30 days before or 5 days after a report. | CHECKED PARAPHRASE |
| Fees charged to clients, master circular 1.9 | At most ₹1,51,000 a year per family for individual and HUF clients (not for non-individuals or accredited investors). Advance of up to one year. Pro-rata refund on exit. No breakage fee. | CHECKED PARAPHRASE |
| SEBI registration fees, Second Schedule | Individual or partnership: ₹2,000 application, ₹3,000 registration, ₹1,000 every five years. Body corporate or LLP: ₹20,000, ₹30,000, ₹5,000. | CHECKED PARAPHRASE |
| RAASB fees | Not checked. | UNKNOWN |
| AI disclosure, reg 19(vii) | An RA "shall disclose to the client the extent of use of Artificial Intelligence tools in providing research services". Master circular 1.7: disclose at the time of sharing terms and whenever else required. | VERIFIED |
| AI responsibility, reg 24(7) | An RA using AI "irrespective of the scale and scenario of adoption… shall be solely responsible for the security, confidentiality and integrity of the client data… research services based on output of AI tools". | VERIFIED |
| Other duties | Reg 19A website disclosures; reg 20(4) recommendations backed by data; reg 24(8) model-portfolio rules; reg 25(2) five-year records and annual audit; reg 26 compliance officer (non-individual); 26A online dispute resolution; 26B grievances within 21 days; 26C segregation of activities. | CHECKED PARAPHRASE |
| Journalists, master circular FAQ 20 | Journalists on payroll are exempt, but any recommendation must rest on an RA report. | CHECKED PARAPHRASE |

## 2. Investment Adviser and Portfolio Manager boundaries

| Topic | Finding | Mark |
| --- | --- | --- |
| IA Regulations text | SEBI (Investment Advisers) Regulations, 2013, "Amended upto November 25, 2025". https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1785912187595.pdf | VERIFIED |
| Investment advice, reg 2(1)(l) | "advice relating to investing in, purchasing, selling or otherwise dealing in securities and advice on investment portfolio containing securities whether written, oral or through any other means of communication for the benefit of the client and shall include financial planning: Provided that investment advice given through newspaper, magazines, any electronic or broadcasting or telecommunications medium, which is widely available to the public shall not be considered as investment advice for the purpose of these regulations; Provided further that trading calls shall not be considered as investment advice…" | VERIFIED |
| Investment adviser, reg 2(1)(m) | "any person, who for consideration, is engaged in the business of providing investment advice to clients or other persons or group of persons and includes… any person who holds out himself as an investment adviser". | VERIFIED |
| Exemptions, reg 4 | 4(a): general comments in good faith on trends "where such comments do not specify any particular securities or investment product". 4(i): advice only to clients outside India (NRIs and PIOs remain covered). | VERIFIED |
| AI duties | Regs 15(14) and 18(9) mirror the RA AI responsibility and disclosure duties. IA master circular, 6 Feb 2026, https://www.sebi.gov.in/sebi_data/attachdocs/feb-2026/1770375291405.pdf, §(xii) AI disclosure. Circular number HO/38/12/11(2)2026-MIRSD-POD/I/4300/2026. | VERIFIED (PDF); circular number SECONDARY |
| Automated rebalancing | Searched the IA master circular for "automat", "algorithm", "model portfolio" and "rebalanc". No hits. No safe harbour for automated or robo rebalancing was found. | VERIFIED (absence in that document only) |
| Implementation services, IA reg 22A | Implementation services are allowed without consideration and at arm's length. | VERIFIED |
| Portfolio manager, 2020 Regs (to 3 Sep 2025) | "a body corporate, which pursuant to a contract with a client, advises or directs or undertakes on behalf of the client (whether as a discretionary portfolio manager or otherwise) the management or administration of a portfolio of securities or goods or funds of the client". A discretionary PM "exercises or may exercise, any degree of discretion". https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1786956716890.pdf | VERIFIED |
| PM Regulations, 2026 | New regulations effective 1 Apr 2027. Same PM definition. Discretionary now means "complete discretion". Net worth "at least five crore rupees". Repeals the 2020 regulations. https://www.sebi.gov.in/sebi_data/attachdocs/oct-2026/1791802492923.pdf. Notification number SEBI/LAD-DOP/2026/322, 7 Oct 2026. | VERIFIED (PDF); notification number SECONDARY |

**Planning consequence (research reading).** Advice built on a user's own holdings or goals points toward the IA regime. The public-medium proviso removes widely available content from IA, but RA reg 2(1)(wa)(viii) covers content to the "general public". Software that "directs or undertakes" changes to a client's portfolio points toward the PM regime, which needs a body corporate and ₹5 crore net worth from 1 Apr 2027. Counsel question: where do user-configured, user-approved rebalancing rules fall?

## 3. Retail algorithmic trading

### 3.1 SEBI circulars

| Source | Key wording | Mark |
| --- | --- | --- |
| SEBI/HO/MIRSD/MIRSD-PoD/P/CIR/2025/0000013, 4 Feb 2025. https://www.sebi.gov.in/sebi_data/attachdocs/feb-2025/1738665456458.pdf | Broker is principal; "any algo provider or fintech/vendor… shall act as its agent". All API algo orders "tagged with a unique identifier provided by Stock Exchange". Self-developed algos of tech-savvy retail investors are registered "only if they cross the specified order per second threshold" and may be used for family "(but not for other investors)". Brokers: no open APIs; "unique vendor client specific API key and static IP whitelisted by the broker"; OAuth only; 2FA; "deal with empaneled algo providers only". "While algo providers shall not be regulated by SEBI… any algo provider, providing the facility to place algo orders with Brokers through API, shall require to be empaneled with Exchanges". White box: "logic is disclosed and replicable". Black box: logic "not known to the user and is not replicable"; provider shall "Register as a Research Analyst and maintain a detailed research report for each such algo". A logic change is a fresh algo. | VERIFIED |
| SEBI/HO/MIRSD/MIRSD-PoD/P/CIR/2025/132, 30 Sep 2025. https://www.sebi.gov.in/sebi_data/attachdocs/sep-2025/1759232056254.pdf | Glide path with milestones 31 Oct 2025, 30 Nov 2025, 3 Jan 2026. From 5 Jan 2026 non-compliant brokers cannot onboard new API algo clients. "W.e.f. April 01, 2026, algo framework… will be applicable for all stock brokers". An earlier extension (29 Jul 2025) moved the date to 1 Oct 2025. | VERIFIED (29 Jul 2025 extension SECONDARY) |
| SEBI/HO/MIRSD/DOP/P/CIR/2022/117, 2 Sep 2022 (annexed to NSE circular https://archives.nseindia.com/content/circulars/COMP53555.pdf) | Brokers offering algo services shall not "directly or indirectly make any reference to the past or expected future return/performance of the algorithm; and/or… directly or indirectly associate with any platform providing any reference to the past or expected future return/performance of the algorithm". | VERIFIED; whether it is superseded by the PaRRVA route or later broker rules is UNKNOWN |

### 3.2 NSE implementation

| Source | Key wording | Mark |
| --- | --- | --- |
| NSE/INVG/67858, 5 May 2025. https://nsearchives.nseindia.com/content/circulars/INVG67858.pdf | Static IP mandatory for API access (primary and optional secondary; change at most once a calendar week; one client per IP except family). Daily forced logout. Orders-per-second threshold (TOPS) "not exceeding 10 orders per second" per exchange segment; below it a generic algo ID; orders above it rejected unless registered. Five-year audit trail. "All Retail Algorithms, including those provided by empanelled Algo providers should be hosted [on the broker's] servers". Exchange kill switch. | VERIFIED |
| NSE/INVG/69255, 22 Jul 2025 (zip: https://nsearchives.nseindia.com/content/circulars/INVG69255.zip; the .pdf link returns 404) | "all orders received via API from clients / Algo Provider’s platform shall be considered as Algo". "‘Algo Provider’ can be any fintech / vendor providing algo facility through the usage of API". "In all cases where there is a Black Box Algo, the ALGO provider needs to be registered as RA with SEBI". White box categories: Execution, TWAP, VWAP. Black box: Arbitrage, Alpha seeking, High frequency, Scalping, Others. Client direct API code 444444444444; sub-threshold algo ID 99999. Para 14: "all the strategies shall be run on the brokers servers. The order messages shall be originated from brokers server". API market data: clients use it "strictly for their trading purposes and shall not be permitted to or redistribute the data". Servers in India. | VERIFIED |
| NSE/INVG/70309, 19 Sep 2025 (zip INVG70309.zip) | ISO 27001 within 3 months of provisional empanelment; half-yearly VAPT; algo providers work only through trading members' APIs. | VERIFIED |
| NSE/INVG/73992, 30 Apr 2026, consolidated circular. Zip: https://nsearchives.nseindia.com//web/mediaattachment/2026-05/INVG73992_20260526172546.zip | Section 15 and Annexure 7, empanelment: "2 years of Securities Market experience for the Proprietor/Directors (Any 1)/Partners (Any 1)"; "Minimum Networth requirement is Rs. 1 Crore"; ISO 27001:2022; half-yearly VAPT by a CERT-In empanelled auditor; cyber incident declaration; turnaround T+30 working days. Applicant may be an individual, partnership, LLP or company. Black box needs "Registration certificate as a Research Analyst in name of the Algo Provider"; if the RA registration lapses the empanelment is "Deemed Surrendered". §8.3–8.4 repeat 10 OPS, static IP and categories; §8.9 broker-server hosting. Algo market orders not allowed. Undertaking on ₹1,000 stamp paper. | VERIFIED |
| NSE retail algo FAQ, 3 Nov 2025. https://nsearchives.nseindia.com/web/sites/default/files/inline-files/FAQ_Retail_Algo_03112025_NSE.pdf | Client static IP only for a tech-savvy investor. An RA wanting a black box must itself become an algo provider. "Algo Provider hosting black box algos of multiple third-party RAs is not possible". Broker-server hosting. Market orders not allowed. | VERIFIED |
| NSE/INSP/77559, 20 Nov 2026 (not in Plan). https://nsearchives.nseindia.com/content/circulars/INSP77559.pdf | "The Static IP is intended only for ‘Tech-savvy Retail Investors’ who develop their own algos using programming knowledge". "Trading Members and Algo Providers must not, under any circumstances, provide Static IP access to retail clients who do not fall under the category". An undertaking is needed, including no recourse to the investor grievance mechanism for algo-logic losses. Penalty ₹5,000 per client, capped at ₹1 lakh for the first instance, rising 50% and 100% on repeats. Algo provider empanelment may be suspended or revoked. Immediate effect. | VERIFIED |
| Empanelled providers | NSE page https://www.nseindia.com/static/trade/empanelled-algo-providers-exchange. NSE/INVG/76481 (22 Sep 2026) final empanelment of seven providers, several approved for black box. The provider spreadsheet (19 Nov 2026) was downloaded but not read. | VERIFIED (circular); list contents UNKNOWN |

### 3.3 What this means for Finbuzz (research reading, for counsel)

1. A hosted Finbuzz that sends orders for many users through their broker APIs looks like an "Algo Provider" under NSE/INVG/69255. That route needs empanelment (₹1 crore net worth, 2 years' experience, ISO 27001:2022, VAPT) and strategies hosted on the broker's servers.
2. The tech-savvy route covers only a person running algos they coded themselves, from their own static IP. NSE/INSP/77559 forbids giving static IP to other retail clients.
3. Alpha-seeking strategies are black box. They need RA registration in the provider's own name and a research report for each algo.
4. A marketplace of third-party black-box strategies on one provider is "not possible" per the NSE FAQ.
5. Counsel question: does an order that a user approves one by one, built from a user-written rule, count as an "algo order" if it reaches the broker by API? NSE/INVG/69255 says all API orders are algo orders.

## 4. Price data, paper trading and virtual trading

### 4.1 What the circulars say

| Source | Addressed to | What it says | Mark |
| --- | --- | --- | --- |
| SEBI/HO/MRD/MRD-PoD-3/P/CIR/2024/56, 24 May 2024. https://www.sebi.gov.in/sebi_data/attachdocs/may-2024/1716559553659.pdf | Exchanges, clearing corporations, depositories, registered intermediaries | They "shall ensure that no real time price data is shared with any third party including various platforms, except where… required for orderly functioning of the securities market or for fulfilling regulatory requirements". Agreements needed. Education use: one-day lag, no monetary incentive. The background mentions platforms providing "virtual trading services or fantasy games which are based on movement of real time share prices". | VERIFIED |
| SEBI/HO/MIRSD/MIRSD-PoD-1/P/CIR/2025/11, 29 Jan 2025, "Updated on May 8, 2026". https://www.sebi.gov.in/sebi_data/attachdocs/jul-2026/1784884437684.pdf | Regulated persons | FAQs on association with unregistered persons (reg 16A). "Association" means "transaction involving money or money’s worth or referral of a client or interaction of information technology systems or any other association of similar nature". FAQ 8 defines education (30-day data). FAQ 10: brokers cannot use such persons' services. FAQ 13: no sharing of client information. | VERIFIED |
| HO/47/17/12(11)2025-MRD-POD3/I/11107/2026, 8 May 2026. https://www.sebi.gov.in/sebi_data/attachdocs/may-2026/1778242522289.pdf | MIIs, intermediaries, IA and RA supervisory bodies | 30-day lag "for both sharing and usage of price data for educational purposes"; no monetary incentive; legal agreement and audit trail; NISM simulation lab may use a one-day lag. Effective 1 July 2026. | VERIFIED |

The circulars bind **regulated entities** that share or use data. They do not directly address an unregistered software firm. They do not create a rule that "30-day data makes paper trading lawful".

### 4.2 What the press releases say

| Source | Wording | Mark |
| --- | --- | --- |
| PR No. 27/2024, 4 Nov 2024, "Advisory on unauthorized virtual trading / gaming platforms". https://www.sebi.gov.in/sebi_data/attachdocs/nov-2024/1730717924773.pdf | "some apps / web applications / platforms are offering virtual trading services or paper trading or fantasy games to the public based on stock price data of listed companies. Such activities are in violation of Securities Contract (Regulation) Act, 1956 and SEBI Act, 1992". It names no section and no data-age exception. It refers to an Aug 2016 release on leagues and competitions with prize money (that release was not opened). | VERIFIED |
| PR No. 48/2026, 17 Aug 2026, "Caution to Investors regarding display of Live trading strategies on Social Media Platforms". https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1786977152255.pdf | "live data of the market is not permitted to be shared by any entity except for orderly functioning of the securities market or for fulfilling regulatory requirements". Wider than the circular ("any entity"). Plan §3 calls it a "notice"; it is a press release. | VERIFIED |
| PR No. 80/2026, 4 Dec 2026. https://www.sebi.gov.in/sebi_data/attachdocs/dec-2026/1796382862222.pdf | Prosecution in a trading-academy matter where "education" was found to be unregistered advice; large impounding upheld after appeal. | VERIFIED |
| PR No. 79/2026, 2 Dec 2026. https://www.sebi.gov.in/sebi_data/attachdocs/dec-2026/1796222224123.pdf | Advisory on unregulated products including foreign securities; no SEBI, SCORES or ODR recourse for foreign platforms. Relevant to any US-broker feature offered to Indian users. | VERIFIED |

### 4.3 Exchange and broker data terms

| Source | Wording | Mark |
| --- | --- | --- |
| NSE Data Usage and Data Sharing Policy. https://nsearchives.nseindia.com/web/sites/default/files/inline-files/NSE_Data_Sharing%26Usage_Policy.pdf | 7.3: no redistribution "except as agreed in the Relevant Agreement". 7.4: "The Market Data shall not be provided to individuals/entities/platforms/apps/websites etc., engaging in online gaming, virtual trading or simulation, fantasy games, an activity of similar nature…". Market Data includes "delayed data, end of day data, historical data". 7.1: no index creation; no reverse engineering. | VERIFIED |
| Upstox API Usage Policy. https://upstox.com/developer/api-documentation/api-usage-policy/ | Allowed for "your own private use": storage, backtesting, ML research, "Paper trade with virtual capital". Not allowed: "Show market data to other users of your website, app or platform", "whether the platform is free or paid". "Educational and paper trading platforms cannot show Upstox market data to their users." "New Business API onboarding is on hold… while regulators clarify the rules for third-party platforms connecting to broker APIs." Order APIs need a registered static IP. | VERIFIED |
| Zerodha Kite Connect terms. https://kite.trade/terms/ | "live market data obtained via Kite Connect cannot be displayed to the public at large". Not permitted "for virtual/mock trading apps, trading related games". No sublicensing. No building databases or public display of API content. "The APIs are not meant for placing fully automated trades (without manual intervention)." Platforms for other Zerodha clients need exchange approvals. Five-year logs and audit rights. | VERIFIED |
| DhanHQ terms. https://dhan.co/download-centre-pdf/DhanHQ_terms_and_conditions.pdf | 6.1–6.4: static IP only for tech-savvy retail investors with an undertaking. 7.1(b): no use of the APIs "to execute transactions on behalf of any other person or entity". 7.1(c): no sharing the access token. Algo marketplace terms are separate (Part III). | VERIFIED |

### 4.4 Commentators vs text

- Several commentators say a 30-day lag makes a paper-trading product safe. SECONDARY. This is an inference. It is not in the circulars.
- The text supports only these points. Regulated entities must not share real-time data except as stated. Education may use 30-day data. SEBI's press release calls public virtual or paper trading on listed prices a violation, without a data-age exception. NSE and broker terms bar supplying data to virtual trading or simulation platforms.
- Counsel question: is a **private**, single-user paper portfolio inside a research tool "virtual trading… to the public"?

## 5. Performance claims, advertising, association

| Topic | Finding | Mark |
| --- | --- | --- |
| Reg 16A, Intermediaries Regulations (to 10 Oct 2026). https://www.sebi.gov.in/sebi_data/attachdocs/oct-2026/1792753250139.pdf | No regulated person or agent "shall have any direct or indirect association, with another person who- (i) provides advice or any recommendation, directly or indirectly, in respect of or related to a security… unless… registered…; or (ii) makes any claim, of returns or performance expressly or impliedly, in respect of or related to a security… unless… permitted". Exception for a "specified digital platform". "Association" includes "interaction of information technology systems". Explanation 4 excludes persons engaged in investor education who do not do (i) or (ii). | VERIFIED |
| Consequence for brokers' APIs | If Finbuzz gives unregistered opinions or performance claims, a broker connecting its systems to Finbuzz may breach 16A. Brokers may then refuse or end API access. Research reading. | Inference |
| Performance claims by unregistered persons | RA master circular §23: "a person found to have made claim(s) of return or performance in respect of or related to a security… unless otherwise permitted by the Board… liable for summary proceedings". The current text of the underlying reg 30A provision was not extracted. | VERIFIED (circular); reg 30A text UNKNOWN |
| PaRRVA | Only IAs, RAs, "Algo Providers empaneled with a recognised stock exchange" and permitted intermediaries may make verified risk-return claims (regs 16D–16E). Operational circular HO/38/14/(4)2026-MIRSD-POD/I/10557/2026, 29 Apr 2026, https://www.sebi.gov.in/sebi_data/attachdocs/apr-2026/1777473564120.pdf. An unregistered Finbuzz cannot use it. | VERIFIED |
| RA advertisement code, master circular §11 | An ad includes any communication "that may influence investment decisions". Bars assured returns, "percentage accuracy", "Reference to past performance or risk-return metrics in respect of the services of Research Analyst unless… verified by… PaRRVA", superlatives. 11.1.d.iii: "The RA shall not engage in games, leagues, schemes, competitions etc. which may involve distribution of prize monies, medals, gifts". | VERIFIED |
| Common advertisement code | New Chapter IIID of the Intermediaries Regulations, w.e.f. 08.04.2027, for brokers, IAs, RAs, MFs, PMs and others. | VERIFIED |

## 6. Data protection: DPDP Act 2023 and Rules 2025

| Topic | Finding | Mark |
| --- | --- | --- |
| Act | Digital Personal Data Protection Act, 2023 (Act 22 of 2023). https://www.meity.gov.in/static/uploads/2024/06/2bf1f0e9f04e6fb4f8fef35e82c42aa5.pdf | CHECKED PARAPHRASE |
| Rules | DPDP Rules, 2025, G.S.R. 846(E), 13 Nov 2025. https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf | CHECKED PARAPHRASE |
| Commencement, rule 1 | Rules 1, 2 and 17–21 on publication. Rule 4 (consent managers) one year after. "Rules 3, 5 to 16, 22 and 23 shall come into force eighteen months after the date of publication", about mid-May 2027. | VERIFIED (exact day SECONDARY) |
| Notice and consent, rule 3 | Standalone notice; itemised data and purposes; withdrawal as easy as giving consent. | CHECKED PARAPHRASE |
| Safeguards, rule 6 | Encryption or equivalent, access control, logs, backups, one-year log retention, processor contracts. | CHECKED PARAPHRASE |
| Breach, rule 7 | Tell each affected person without delay. Tell the Board without delay, with a detailed report within 72 hours. | CHECKED PARAPHRASE |
| Retention, rule 8(3) | Keep personal data, traffic data and logs at least one year from processing, then erase. The three-year erasure rule (Third Schedule) applies only to large e-commerce, gaming and social media platforms. | CHECKED PARAPHRASE |
| Contact and children | Rule 9: publish a contact for questions. Rule 10: verifiable parental consent for a child (under 18, Act s.2(f)). | CHECKED PARAPHRASE |
| Cross-border, rule 15 | Allowed, subject to government orders. | CHECKED PARAPHRASE |
| Penalties, Act Schedule | Security safeguards failure up to ₹250 crore; breach notice failure up to ₹200 crore; children's duties up to ₹200 crore; significant data fiduciary duties up to ₹150 crore; data principal duties up to ₹10,000; other breaches up to ₹50 crore. | CHECKED PARAPHRASE |
| Startup exemption, Act s.17(3) | Government may exempt notified startups from some duties. No notification found. | VERIFIED (power); notification UNKNOWN |
| Later changes | A Removal of Difficulties Order (Oct 2026) fixing two clauses, and a proposal to shorten timelines for large fiduciaries. | SECONDARY / UNKNOWN |

**Small-platform duties (research reading):** consent notice, safeguards, breach plan with 72-hour Board report, one-year log retention, contact point, age gating or parental consent, processor contracts. Plan to be ready before about May 2027.

## 7. SEBI AI/ML guidance and unregistered vendors

| Source | Finding | Mark |
| --- | --- | --- |
| Intermediaries reg 16C (w.e.f. 10.02.2025) | "Any person regulated by the Board who uses artificial intelligence and machine learning tools… either designed by it or procured from third-party technology service providers… shall be solely responsible" for data, output and compliance. The duty sits on the regulated user. | VERIFIED |
| Consultation paper, 20 Jun 2025. https://www.sebi.gov.in/sebi_data/attachdocs/jun-2025/1750415065695.pdf | "AI and ML services provided by third-party vendors are deemed to be provided by the market participants, who shall be responsible…". Proposes disclosure of features, risks, accuracy and data quality to clients; reporting of AI vendor names for concentration monitoring; possible designation of dominant providers as critical. Comments were due 11 Jul 2025. | VERIFIED |
| Final AI/ML guidelines | Not found. News reports say SEBI plans to issue them. | SECONDARY / UNKNOWN |
| Cyber advisory, 5 May 2026. https://www.sebi.gov.in/sebi_data/attachdocs/may-2026/1777992004516.pdf | Addressed to regulated entities about AI vulnerability tools, vendor patching and API allow-listing. | VERIFIED |
| Informal guidance | SEBI Informal Guidance Scheme page https://www.sebi.gov.in/informal_guidance.html. Eligibility of an unregistered startup is unclear. | SECONDARY |

**Research reading:** no AI rule found that binds an unregistered software vendor directly. Duties reach Finbuzz by contract if a regulated firm (broker, RA, IA) uses it. Finbuzz should be ready to supply accuracy, data-quality and incident information.

## 8. United States (brief)

| Topic | Finding | Mark |
| --- | --- | --- |
| Publisher exclusion | Investment Advisers Act s.202(a)(11)(D), 15 U.S.C. 80b-2(a)(11)(D), excludes "the publisher of any bona fide newspaper, news magazine or business or financial publication of general and regular circulation". https://www.law.cornell.edu/uscode/text/15/80b-2 | VERIFIED |
| Supreme Court reading | 472 U.S. 181 (1985): publications fall within the exclusion where content is "completely disinterested" and "offered to the general public on a regular schedule"; protection holds "As long as the communications… remain entirely impersonal and do not develop into the kind of fiduciary, person-to-person relationships". https://www.law.cornell.edu/supremecourt/text/472/181 | VERIFIED |
| Software and personalisation | How the exclusion applies to interactive, personalised AI outputs is not settled by the text. State-level adviser rules not checked. | UNKNOWN |
| Alpaca Connect (OAuth). https://docs.alpaca.markets/us/docs/about-connect-api.md | "Alpaca Connect allows non-registered firms, developers and fintech companies to build trading apps". "If you are building a commercial application that makes money… you must disclose it in the registration form and receive written approval." "To allow live trading for other users, the app needs to be approved by Alpaca." International users can use OAuth apps. Broker API is for firms that want to "own your users". | VERIFIED |
| Alpaca terms. https://files.alpaca.markets/disclosures/library/TermsAndConditions.pdf | Pro market data requires exchange subscriber agreements. Redistribution rights for third-party apps not found. | VERIFIED (doc); redistribution UNKNOWN |
| Indian residents trading US stocks via a foreign broker | FEMA and LRS rules not checked. SEBI PR 79/2026 warns of no Indian recourse. | UNKNOWN |

## 9. Gate table

Columns: **Private build** = what can be tested technically by the founder on own accounts and own data rights. It is **not** a finding that private use is exempt from regulation (founder decision, [ADR-006](../decisions/ADR-006-engineering-scope-vs-activation.md)). **Public launch without registration** = research reading only; "No" means the sources point against it, "Unclear - counsel" means a counsel answer is needed first.

| # | Feature | Private build? | Public launch without registration? | Gate | Evidence | Default software control |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Fact display (prices, filings, fundamentals) | Yes, within data licence | Unclear - counsel (data rights, not SEBI registration) | Exchange/vendor licence; display rights; regulatory disclosures free per SEBI 25 Feb 2022 circular (SEBI/HO/DEPA-III/DEPA-III_SSU/P/CIR/2022/25) | §4.3; RA reg 2(1)(w)(vii) | Show source and time on every figure; block any feed lacking a display licence flag |
| 2 | Screener on user-set rules | Yes | Unclear - counsel (likely nearer "data/calculation" if no ranking advice) | RA "research services" if output becomes a recommendation | §1.2 | User writes rules; output labelled "matches your rules"; no "top picks" or buy wording |
| 3 | AI company research (summaries of filings) | Yes | Unclear - counsel | RA report definition; AI disclosure if ever registered | §1.2, §1.3 | Output policy gate (§10); no opinion, target or call; cite sources |
| 4 | Rating or price target | Yes (own use) | No | RA reg 2(1)(wa)(iii)–(iv) | §1.2 | Disabled for others; gate blocks "buy/sell/hold", targets, stop-loss levels |
| 5 | Portfolio optimiser on user holdings | Yes | No / Unclear - counsel | IA advice "on investment portfolio" for the client; RA model portfolio if weights published | §2, §1.2 | Show mechanics and constraints only; no "you should hold X%" for named securities without registration |
| 6 | Model portfolio | Yes | No | RA reg 2(1)(wa)(vi); Annexure A | §1.2 | Disabled publicly |
| 7 | Trade plan (entry, stop, target) | Yes | No | Stop-loss targets, price targets and trading calls are research services | §1.2 | Only user-entered levels; no generated levels for named securities |
| 8 | Alerts | Yes | Unclear - counsel (user-defined price alerts likely lower risk) | RA if alerts carry a call; data licence for real-time | §1.2, §4 | Alerts only on user-defined conditions; neutral wording |
| 9 | Backtest | Yes | Unclear - counsel | Performance-claim rules (16A, §23 summary proceedings, 2022 algo circular) | §5, §3.1 | Private by default; never shareable or marketed; banner "hypothetical"; no return figures in public pages |
| 10 | Private paper trading | Yes if data source permits (Upstox: private use allowed; Kite bars mock trading apps) | Unclear - counsel | NSE policy 7.4; broker terms; PR 27/2024 | §4 | Single user; no leaderboards, prizes or sharing; data source flag must allow it |
| 11 | Public paper trading | No (not a private feature) | No | PR 27/2024; NSE policy 7.4; Kite and Upstox terms | §4.2, §4.3 | Built and tested on synthetic data only (ADR-006); disabled until a gate record exists |
| 12 | User-approved live order | Yes on own account, own code, own static IP, under 10 OPS | No / Unclear - counsel | API orders are algo orders; empanelment; broker-server hosting; broker terms | §3 | Off by default; for others only via an empanelled or broker-hosted route after approval |
| 13 | Automated live order | Yes for own self-coded algo (tech-savvy route), subject to broker approval | No | Empanelment; black box needs RA; Kite bars full automation without exchange approval | §3, §4.3 | Built, disabled (ADR-006); for others only through an empanelled or broker-hosted route; kill switch |
| 14 | Marketplace of third-party strategies | No | No | The NSE FAQ says an algo provider hosting black-box algos of multiple third-party **RAs** is "not possible"; it does not address every kind of third-party strategy (for example non-black-box, user-owned or open strategies). Counsel to say how far it extends. Conservative reading until then: RA and empanelment needed | §3.2 | Skill and workflow packages built; strategy distribution built and disabled (ADR-006) |
| 15 | MCP access | Yes | Unclear - counsel | Same as the underlying output; redistribution of licensed data through MCP | §4.3, §1.2 | Same output policy gate and data-licence flags on every MCP tool response |
| 16 | BYO broker key | Yes (founder's own key) | No for orders / Unclear - counsel for read-only | Dhan 7.1(b)–(c), Kite sublicensing ban, Upstox display ban and Business API pause; NSE static IP rules | §3, §4.3 | Read-only by default; no key storage for order scopes; keys encrypted, never logged |

## 10. Proposed output policy gate

A software check that runs on every agent, web and MCP output before it is shown. It applies two independent tests. Both must pass.

### Test A: output class

| Class | Definition | Examples | Rule |
| --- | --- | --- | --- |
| A1 Data | Facts from a source, unchanged | Last close, filed revenue, shareholding | Allow if the data-licence flag permits display; show source and timestamp |
| A2 Calculation | Deterministic result of a formula the user can see | P/E, CAGR, screen matches, position size from user inputs | Allow; show formula and inputs; no ranking language beyond the user's sort order |
| A3 General commentary | Market, sector, index or macro discussion that names no security as a basis for decision | "Bank index volatility rose this month" | Allow; must not name a listed security as attractive or unattractive |
| A4 Security-specific opinion | Any view on whether to buy, sell or hold a listed or to-be-listed security, a price or stop-loss target, a rating, a weighted basket, or a call | "X looks undervalued", "target ₹500", "exit below ₹420" | Block for any user other than the founder until counsel approves a registered route; log the block |

Classification hints: named listed security plus an evaluative or directional word (buy, sell, hold, undervalued, target, stop, accumulate, avoid, outperform) gives A4. A weighting over named securities gives A4. Sector or index technical analysis stays A3 (RA reg 2(1)(w)(viii)). When unsure, classify as A4.

### Test B: performance claim

Block, for all users except the founder, any statement of past or expected return, accuracy, win rate or risk-return metric tied to a security, strategy, algo or Finbuzz itself. Backtest numbers stay in the user's private workspace, labelled hypothetical, and cannot be exported to public pages or marketing.

### Other gate rules

1. No prizes, leagues, rankings or competitions on trading results (PR 27/2024; RA ad code 11.1.d.iii).
2. Every output carries a data-source licence flag; refuse to render data whose flag forbids display or simulation use.
3. Log every block with class, reason and rule version for audit.
4. AI disclosure text ready on all research surfaces (needed if a registered route is used: RA reg 19(vii)).
5. The gate is configuration, not code forks, so counsel's answers can change rules without redeploying.

## 11. Contradictions with Plan §3 and open items

- Plan §3 cites the Aug 2026 RA PDF. It is superseded by the 10 Oct 2026 text (no change to the definitions used).
- Plan §3 calls the 17 Aug 2026 item a "notice". It is SEBI PR 48/2026, a press release.
- Plan items "static IP, 10 OPS, algo-ID tagging, RA deposit and fees" are now VERIFIED (§§1.3, 3.2).
- New since the Plan: NSE/INSP/77559 (20 Nov 2026) on static IP; NSE Data Usage Policy 7.4 bars data supply to virtual trading or simulation; Upstox paused Business API onboarding.
- UNKNOWN: RAASB fees; current reg 30A text; status of the 2022 algo-performance circular; final SEBI AI guidelines; DPDP startup exemption; FEMA/LRS for US trading; Alpaca redistribution terms; Aug 2016 SEBI release; contents of the empanelled-provider spreadsheet.
