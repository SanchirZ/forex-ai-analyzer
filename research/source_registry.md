# Source registry: Elite Trading Council research (Phase 1)

Every principle in `research/*.md` cites an ID from this file. This registry records what was
actually accessed in this research session and how. It does not record what we would like to
have read.

## How sources were accessed (read this first)

The research ran in a sandbox whose network policy blocked direct page downloads. Every attempt
to open a source page failed at DNS resolution, including the attempts by the fetch helper.
Blocked hosts included georgesoros.com, core.ac.uk, inet.ox.ac.uk, theideafarm.com,
goldmansachs.com, cnbc.com, ted.com, 25iq.com, brookstradingcourse.com, wiley.com,
oreilly.com, lindaraschke.net and en.wikipedia.org. A request to allow these hosts was declined.

The only research channel that worked was a web search tool. It returns result titles, URLs
and a short machine-written summary of the matching passages. Therefore:

| Code | Meaning |
|------|---------|
| **SR** | Seen through a search-result summary in this session. The page itself was **not opened**. The wording shown is a search-engine excerpt or paraphrase and may be incomplete. |
| **SR-t** | Search result showed only the title or description. No content about the principle was seen. |
| **BIB** | Bibliographic reference only. **Not accessed** in this session, not even through search. |

**No book was read, in full or in part.** Where a principle is attributed to a book, the
attribution comes from secondary summaries (SR) or from the book's widely published table of
contents. Phase 2 must re-verify every high-impact rule against the primary text (see "Open
verification tasks").

Each source is also typed:

- **P**: primary (the trader's own words: speech, letter, interview transcript, book).
- **P\***: primary content seen only through a third-party copy or transcription.
- **S**: secondary (journalism, academic commentary, summaries).
- **C**: community (forums, quote sites, flashcards, user scripts). Weakest.

## Evidence levels used in the research files

| Level | Rule |
|-------|------|
| **High** | A primary source (P or P\*) was located with a precise citation, **and** at least two independent results agree on the substance. |
| **Medium** | Widely and consistently attributed, with a known primary source (often a book) that was **not** seen. Or a primary source seen only once. |
| **Low** | Quote collections or community sources only, wording disputed, or attribution uncertain. |

Evidence levels rate the attribution (did this trader document this principle?). They do
**not** rate whether the principle makes money on XAUUSD. That is a separate, empirical
question for Phase 3 backtests.

---

## George Soros (SOR)

| ID | Source | Type | Access | Notes |
|----|--------|------|--------|-------|
| SOR-01 | Soros, G., "The Theory of Reflexivity", speech at MIT Department of Economics, World Economy Laboratory Conference, Washington D.C., 26 Apr 1994. Transcript: https://ritholtz.com/2004/04/the-theory-of-reflexivity-by-george-soros/ (repost: https://www.valuewalk.com/george-soros-mit-speech/) | P\* | SR | Excerpts seen: cognitive vs participating function; two-way feedback; "participant's bias" as the clue to the course of events; markets far from equilibrium. |
| SOR-02 | Soros, G. (2013). "Fallibility, reflexivity, and the human uncertainty principle." *Journal of Economic Methodology* 20(4): 309–329. doi:10.1080/1350178X.2013.859415. Index: https://econpapers.repec.org/RePEc:taf:jecmet:v:20:y:2013:i:4:p:309-329 | P | SR-t | Bibliographic data and special-issue context only (paywalled). |
| SOR-03 | Soros, G., "General Theory of Reflexivity" transcript (Central European University lectures, 2009), Open Society Foundations PDF: https://www.opensocietyfoundations.org/uploads/9ae17912-2262-4646-8ffc-d01afc934c36/george-soros-general-theory-of-reflexivity-transcript.pdf | P | SR-t | Title and URL only. |
| SOR-04 | Soros, G. (1987). *The Alchemy of Finance*. Simon & Schuster; later Wiley editions. | P | BIB | Main book source for the boom-bust model. Not accessed. |
| SOR-05 | U.S. House Committee on Banking, Finance and Urban Affairs, hearing of April 1994, Soros testimony. https://commdocs.house.gov/committees/bank/hba51202.000/hba51202_1.HTM | P | SR | Excerpt seen: financial markets, far from tending toward equilibrium, are inherently unstable (quoting his WSJ piece of that week). |
| SOR-06 | Kwong, C.P. (2009). "Mathematical analysis of Soros's theory of reflexivity." arXiv:0901.4447. https://arxiv.org/pdf/0901.4447 | S | SR | Boom-bust has two parts: a trend in fundamentals and a misconception about it; "far-from-equilibrium" vs "near-equilibrium" conditions. |
| SOR-07 | "Reflexivity as Prompt…" (2026). arXiv:2606.00061. https://arxiv.org/pdf/2606.00061 | S | SR | Operationalizes seven stage labels. **The labels are the paper's own, not Soros's terms.** |
| SOR-08 | NPR (4 Dec 2024), on the 1992 sterling trade (Soros, Druckenmiller, Bessent). https://www.npr.org/2024/12/04/1216966368/george-soros-british-pound-bessent-johnson-druckenmiller | S | SR | The idea was Druckenmiller's; Soros pushed for a much larger position (account attributed to Scott Bessent). |
| SOR-09 | Morningstar India, "Discount the obvious, bet on the unexpected." https://www.morningstar.in/posts/48402/discount-obvious-bet-unexpected.aspx | S | SR | Attributes "I'm only rich because I know when I'm wrong" to Soros. No primary citation found. |
| SOR-10 | Notturno (pp. 420–428), Davis (pp. 368–376) and Rosenberg (pp. 429–438), responses in *J. Econ. Methodology* 20(4), 2013 | S | SR-t | Academic critiques. Abstract-level only. |
| SOR-11 | "Reflexivity unpacked: performativity, uncertainty and analytical monocultures", LSE Research Online. https://researchonline.lse.ac.uk/id/eprint/55330 | S | SR | Critique: Soros largely ignores shared narratives and mental models in bubble formation. |

## Paul Tudor Jones (PTJ)

| ID | Source | Type | Access | Notes |
|----|--------|------|--------|-------|
| PTJ-01 | Robbins, T. (2014). *Money: Master the Game*, interview with P. T. Jones (Simon & Schuster). Excerpt reproduced at https://trendfollowing.com/paul-tudor-jones | P\* | SR | Excerpt seen: the 200-day moving average of closing prices as his "metric for everything"; below it, play defense and get out; 5:1 reward/risk lets a 20% hit rate work; flat at the 1987 top after prices fell under the average. |
| PTJ-02 | Schwager, J. (1989). *Market Wizards*, chapter on Paul Tudor Jones. New York Institute of Finance. | P | BIB | Content seen only through secondary quote lists (PTJ-05, PTJ-07, SR): defense first, assume every position is wrong, never average losers, cut size when trading badly, exit when uncomfortable. |
| PTJ-03 | Jones, P. T. & Giorgianni, L. (May 2020). "The Great Monetary Inflation", Tudor Investment Corp. investor letter. Reported by The Block (7 May 2020) https://www.theblock.co/post/64398/paul-tudor-jones-says-he-is-buying-bitcoin-as-a-hedge-against-central-bank-money-printing ; Bloomberg (7 May 2020); CoinDesk (11 May 2020) | P via S | SR | Money-supply expansion thesis; gold a very attractive hedge in a low-carry world; bitcoin compared to gold in 1976. |
| PTJ-04 | *Trader* (1987), PBS documentary | P | BIB | Mentioned in results; not viewed. |
| PTJ-05 | 25iq, "A dozen things I've learned from Paul Tudor Jones…" (25 Jul 2015). https://25iq.com/2015/07/25/a-dozen-things-ive-learned-from-paul-tudor-jones-about-investing-and-trading/ | S | SR-t | Quote compilation. Its original citations could not be inspected. |
| PTJ-06 | trendfollowing.com, "Losers average losers." https://www.trendfollowing.com/losers_average_losers/ | S | SR | Never add to a losing position. Described as a note on his wall (photo description, not a speech). |
| PTJ-07 | Benzinga (Mar 2025), "Paul Tudor Jones' Trading Rules: Never trade in situations where you don't have control." https://benzinga.com/markets/25/03/44210928/ ; Morningstar India, "Don't focus on making money, but protecting what you have." https://www.morningstar.in/posts/38127/ | S | SR | Defense over offense; time stops as well as price stops; reduce size while losing. |

## Stanley Druckenmiller (DRU)

| ID | Source | Type | Access | Notes |
|----|--------|------|--------|-------|
| DRU-01 | Druckenmiller, S., speech and Q&A at the Lost Tree Club, North Palm Beach FL, 18 Jan 2015. Transcriptions: https://gist.github.com/timhwang21/e6a2b24e064182dd9099ad00e4f4f9a6 (converted from an image PDF; the converter warns of errors); Scribd 408239829; https://theideafarm.com/miscellaneous/speech-at-lost-tree-club/ | P\* | SR | Excerpts seen (via Business Insider and others): "never, ever invest in the present"; earnings don't move the overall market, the Fed does (wording varies between copies); long-term returns come from preservation of capital plus home runs (method learned from Soros). |
| DRU-02 | Business Insider India, "Put all your eggs in one basket and watch the basket very carefully: 13 quotes…" https://www.businessinsider.in/miscellaneous/slidelist/68189821.cms | S | SR | Quote compilation. |
| DRU-03 | *Barron's* interview (1988), "It's liquidity that moves markets", as cited by GuruFocus https://www.gurufocus.com/news/535379 | P via S | SR | Date and attribution come from the secondary source. |
| DRU-04 | "Talks at GS", Stanley Druckenmiller transcript (Goldman Sachs). https://www2.goldmansachs.com/intelligence/talks-at-gs/stanley-druckenmiller-f/transcript.pdf | P | SR-t | Title only. |
| DRU-05 | Norges Bank Investment Management, *In Good Company* podcast with Nicolai Tangen, "Stan Druckenmiller: Inside the mind of a legendary investor", 6 Nov 2024. https://shows.acast.com/in-good-company-with-nicolai-tangen/episodes/highlights-stan-druckenmiller | P | SR-t | Description only: the Fed's role and lessons from Soros. No transcript seen. |
| DRU-06 | Sohn 2022 interview summary, Hedge Fund Alpha https://hedgefundalpha.com/strategies/on-my-radar-stanley-druckenmiller/ ; CNBC transcripts of 28 Sep 2022 and 1 Nov 2023 (SR-t) | S / P | SR | Expected to be short the dollar within six months, citing Fed tightening (second-hand). |
| DRU-07 | Benzinga (May 2025), "eggs in one basket… watch the basket closely" https://www.benzinga.com/25/05/45487510/ ; Acquirer's Multiple (May 2021), "Make big concentrated bets when you have a lot of conviction" | S | SR | Concentration and conviction sizing; Soros's gift was sizing by risk/reward and conviction. |
| DRU-08 | Tunguz, T., on the 1992 sterling trade https://www.tomtunguz.com/druckenmiller-soros-british-pound/ ; "Go Big or Go Home" https://jimmysjournal.substack.com/p/go-big-or-go-home-lessons-from-soros | S | SR | Soros: if the story is this good, why nibble (wording unverified). Reported position sizes differ. |
| DRU-09 | Schwager, J. (1992). *The New Market Wizards*, chapter on Druckenmiller. HarperBusiness. | P | BIB | Not accessed. |

## Al Brooks (BRO)

| ID | Source | Type | Access | Notes |
|----|--------|------|--------|-------|
| BRO-01 | MoneyShow video interview transcript with Al Brooks. https://www.moneyshow.com/articles/videotranstr-28230 | P\* | SR | Trader's equation as the core math; at an assumed 50% probability, need about 2× risk as reward; a signal-bar entry example: risk = one tick beyond the bar to one tick beyond the stop. |
| BRO-02 | MoneyShow video transcript. https://moneyshow.com/articles/videotranstr-26221 | P\* | SR-t | Title only. |
| BRO-03 | Brooks, A. (2009). *Reading Price Charts Bar by Bar*. Wiley. | P | BIB | Not accessed. |
| BRO-04 | Brooks, A. (2012). *Trading Price Action: Trends* / *Trading Ranges* / *Reversals*. Wiley. Chapter listing seen in a search snippet: a "Trader's Equation / Directional Probability" part with "Need Two Reasons to Take a Trade". | P | BIB (+ TOC via SR) | The snippet came from an unauthorized copy, so we cite only the chapter title, which is also on O'Reilly's TOC page (https://www.oreilly.com/library/view/trading-price-action/9781118066515/). |
| BRO-05 | Brooks Trading Course support-forum threads: "breakout fail", "breakout probability", "breakout mode", "trading range breakout mode", "measured move". https://www.brookstradingcourse.com/support-forum/ | C | SR | Answers by course members and moderators; sometimes quote course slides. |
| BRO-06 | Brainscape user flashcards of Brooks course videos 15 (breakouts) and 30 (trader's equation) | C | SR | User-made notes. Weak. |
| BRO-07 | tradescope-six.vercel.app quote site ("always in") | C | SR | Unverifiable. |
| BRO-08 | Wikipedia, "Price action trading" | S | SR | Strength in the trade's direction plus at least two reasons to enter. |

## Linda Bradford Raschke (RAS)

| ID | Source | Type | Access | Notes |
|----|--------|------|--------|-------|
| RAS-01 | Connors, L. & Raschke, L. B. *Street Smarts: High Probability Short-Term Trading Strategies*. M. Gordon Publishing. Sources disagree on the year (1995 vs 1996). | P | BIB | Rules seen only through secondary descriptions (RAS-08, RAS-09, RAS-10). |
| RAS-02 | Etzkorn, M., interview follow-up with L. B. Raschke, *Active Trader* magazine, March 2004. Third-party copy: https://c.mql5.com/forextsd/forum/113/macd_grail_-_linda_rascke.pdf | P\* | SR | 3-10 oscillator = 3-SMA minus 10-SMA with a 16-SMA signal line; used since 1981; focus on consistency, with smaller trades and high probabilities; ADX used alongside. |
| RAS-03 | Interview, *Technical Analysis of Stocks & Commodities*, Feb 2009. https://www.traders.com/Documentation/FEEDbk_docs/2009/02/Interview.html | P | SR-t | Title only. |
| RAS-04 | *Chat With Traders*, ep. 048, 26 Nov 2015, "Trading a framework of your own, and using models to study price behavior." https://chatwithtraders.com/episode/048-linda-raschke-trading-a-framework-of-your-own-and-using-models-to-study-price-behavior-w-a-market-wizard | P | SR-t | Show notes only: adapting to changing environments; models of price behavior. |
| RAS-05 | lindaraschke.net: "Discerning trader" PDF (https://lindaraschke.net/wp-content/uploads/2026/01/Discerning-trader.pdf) and Interviews page | P | SR-t | Titles only. |
| RAS-06 | Raschke, L. B. (2019). *Trading Sardines*. | P | BIB | Not accessed. |
| RAS-07 | Schwager, J. (1992). *The New Market Wizards*, chapter on Raschke. | P | BIB | Not accessed. |
| RAS-08 | EBC Financial, "Holy Grail Trading Setup: What ADX Can and Cannot Tell You." https://www.ebc.com/forex/holy-grail-trading-setup | S | SR | Rules: ADX(14) > 30 and rising, pullback to the 20-EMA, buy stop above the prior bar. ADX shows strength, not direction. No reliable published win rate. |
| RAS-09 | therighttrader.com, "Turtle Soup" and "Eighty-Twenty Setup." https://therighttrader.com/learn/trading-strategies/turtle-soup | S | SR | Turtle Soup: new 20-day low, prior 20-day low at least 4 sessions old, entry back through the prior low, stop beyond the signal day. 80-20 rules given. Success-rate claims conflict. |
| RAS-10 | futures.io thread "Anti Strategy – Linda Bradford Raschke." https://futures.io/thinkorswim/23724-anti-strategy-linda-bradford-rasche-2.html | C | SR | Book stochastic settings 7/4/10; take profits quickly. |
| RAS-11 | TradingView open-source script "Raschke 3-10 Oscillator + ADX." https://www.tradingview.com/script/E9UaNuvr-Raschke-3-10-Oscillator-ADX/ | C | SR | Community implementation. |

## Repository sources (read in full)

| ID | Source | Notes |
|----|--------|-------|
| REPO-01 | `engine.py` | Live signal engine: trend / pullback / lit / vlb strategies, ADX, ATR, `PART = 1/3`, costs (`COST`, `COST_PCT`). |
| REPO-02 | `main.py` `analyze_timeframe()` and `/analyze` | The current BUY/SELL/WAIT rule: EMA20 vs EMA50, MACD vs signal, RSI band; 2 of 5m/15m/1h. Freshness via `check_fresh`. |
| REPO-03 | `warroom/__init__.py`, `warroom/analysis.py`, `warroom/llm.py` | Existing seven-role "AI War Room": deterministic agents, Chief rules, and an LLM that may only turn BUY/SELL into WAIT and is checked for unverified numbers. |
| REPO-04 | `research/backtest_costs.py`, `research/fetch_long.py`, branch `bt-data` | Historical candles and the cost model (spread 0.35, slippage 0.10 per side, commission 0.07 per oz round trip); 60% in-sample / 40% out-of-sample split. |
| REPO-05 | `history.py` | XAU history: XAUS futures shifted to spot, PAXG fallback, Yahoo GC=F daily from 2000. |

## Open verification tasks (needed before Phase 2 rules are frozen)

1. Allow (or have a person download) primary texts:
   - SOR-01: full transcript.
   - DRU-01: original Lost Tree Club PDF.
   - BRO-01: full transcript.
   - RAS-02: full *Active Trader* article.
   - Street Smarts chapters: Holy Grail, Turtle Soup, 80-20, Anti.
   - PTJ-01: the exact Robbins interview pages.
2. For each rule marked "operational" in the trader files, record the page or timestamp. Until
   then the rule's parameters are **our interpretation** and are labelled as such.
3. Get legal review of the naming of the agents (see `trading_council_architecture.md` §9).
