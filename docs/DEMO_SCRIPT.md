# Demo video: 90 seconds

The goal: a prospective client should see in 90 seconds that the tool is real, fast enough, and
trustworthy. Show the **checking**, not just the answering.

## Record it

```bash
# 1. A server with the model key and the demo companies (AAPL, MSFT at least) indexed
make serve                                   # or a deployment
# 2. Record (1440×900, dark theme, captions on)
cd frontend
DEMO_BASE_URL=http://localhost:8000 npm run demo:record
# → frontend/demo/output/<test>/video.webm
```

| Variable | Default | |
|---|---|---|
| `DEMO_TICKER` | `SBUX` | company added in scene 2; must not be indexed yet (adding needs `SEC_USER_AGENT` and admin rights, or development mode) |
| `DEMO_QUESTION` | Apple vs Microsoft revenue growth, last three fiscal years | asked in scene 3 |
| `DEMO_THEME` | `dark` | or `light` |
| `DEMO_CAPTIONS` | on | `0` records without captions, if you add titles in the editor |

The script drives the real app at human pace. The answer is generated live, so ask a question
you've checked once beforehand. Run it twice and keep the better take. Cut the wait while the
answer streams down to about 3 seconds, and add music and the voice-over in the editor. Convert
for the web with `ffmpeg -i video.webm -c:v libx264 -crf 20 -pix_fmt yuv420p demo.mp4`.

## Shot list and voice-over

| # | Time | On screen | Voice-over |
|---|---|---|---|
| 1 | 0:00–0:08 | Landing page hero, scroll to "How it works" | "Annual reports hold the numbers that matter, but they're 100 pages long, and chatbots get the figures wrong. FinRAG answers from the filings themselves, and checks every number." |
| 2 | 0:08–0:20 | Library: type a ticker, click **Add**, progress bar starts | "Any US public company. One click pulls its annual reports and financial data straight from the SEC and indexes them in the background." |
| 3 | 0:20–0:40 | New thread: type the comparison question, stages stream (plan → search → answer → verify) | "Ask in plain English. You can watch it work: plan the question, search the right fiscal years, write the answer, then verify it." |
| 4 | 0:40–0:55 | Answer with the chart; hover the verification badge | "Growth rates are calculated in code, not by the model. The chart comes from the companies' own reported data. This badge lists every figure and where it was verified." |
| 5 | 0:55–1:10 | Click citation 1: the evidence panel opens with the passage highlighted | "Every sentence cites its source. One click shows the exact passage in the filing, with a link to the SEC original. If a number can't be verified, FinRAG says so instead of guessing." |
| 6 | 1:10–1:25 | Apple company page: KPIs, 15-year charts | "Company pages and comparisons come straight from the financial data, with no model call at all." |
| 7 | 1:25–1:30 | End card: agency logo, URL, "Built by …" | "FinRAG, built by [agency]. We build AI tools you can trust with real data." |

## Cut-downs

- **30-second social cut:** scenes 3, 5 and 7. Caption: "Ask a question about any public
  company. Every number checked against the SEC filing."
- **GIF for the README / case study:** scene 5 alone (~8 s, 960 px wide).

## Before recording

- Use a fresh browser profile (the recorder does this) so no other threads show in the sidebar.
- Check that the question gives a **verified** answer with a chart (run it once in the app).
- Disable OS notifications. The recorder's viewport is fixed, so screen size doesn't matter.
