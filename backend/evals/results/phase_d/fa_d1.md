# Fact audit (d1_golden)

65 answers, 437 figures, 431 financial; ✅ 429 (99.54 %), ❌ 2, verified-but-wrong **2**, pending review 17

| verifier \ audit | ✅ exact | ✅ rounded correctly | ❌ wrong period | ❌ wrong scale | ❌ wrong value | ❌ not in any source | ⚪ not a financial figure | total |
|---|---|---|---|---|---|---|---|---|
| verified | 201 | 117 | 2 | 0 | 0 | 0 | 0 | 320 |
| computed | 24 | 12 | 0 | 0 | 0 | 0 | 0 | 36 |
| unverified | 73 | 2 | 0 | 0 | 0 | 0 | 0 | 75 |
| n/a | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 6 |

## ❌ and review rows

| fid | figure | verifier | label | evidence | sentence |
|---|---|---|---|---|---|
| d1_golden:metric-aapl-operating_income:r1:t1:4 | $114,301 | unverified | ok_exact (review) | retrieved (uncited) passage 0000320193-24-000123-0249: 'Total operating income' 114,301 (col 2023) | The segment note reconciles to the same total: total operating income of $123,216  for 2024, against $114,301 for 2023. |
| d1_golden:metric-msft-rd:r1:t1:3 | $29,510 million | unverified | ok_exact (review) | retrieved (uncited) passage 0000950170-24-087843-0235: 'Research and development' 2.951e+10 | - **Year-over-year change:** R&D rose from $27,195 million in FY2023  to $29,510 million, a 9% increase . |
| d1_golden:metric-nvda-revenue:r1:t1:3 | $47,405 million | verified | ok_exact (review) | retrieved (uncited) passage 0001045810-24-000029-0382: 'Revenue' 4.7405e+10 | By segment, Compute & Networking  contributed $47,405 million and Graphics contributed $13,517 million, for the consolidated $60,922 million. |
| d1_golden:metric-nvda-revenue:r1:t1:4 | $13,517 million | verified | ok_exact (review) | retrieved (uncited) passage 0001045810-24-000029-0382: 'Revenue' 1.3517e+10 | By segment, Compute & Networking  contributed $47,405 million and Graphics contributed $13,517 million, for the consolidated $60,922 million. |
| d1_golden:metric-tsla-rd:r1:t1:3 | $4,540 million | verified | ok_exact (review) | retrieved (uncited) passage 0001628280-25-003063-0177: 'Research and development' 4.54e+09 | Research and development / $3,969 million / $4,540 million  for FY2023 and FY2024, respectively. |
| d1_golden:calc-nvda-rev-growth:r1:t1:4 | $26,974M | verified | bad_period (review) | SEC Revenues = 2.6974e+10 is FY2023, sentence says [2024] | - **Calculated change:** ($60,922M − $26,974M) ÷ $26,974M = 125.85%, which matches the 10-K's own statement that revenue for fiscal year 2024 was $60.9 billion, |
| d1_golden:calc-nvda-rev-growth:r1:t1:5 | $26,974M | verified | bad_period (review) | SEC Revenues = 2.6974e+10 is FY2023, sentence says [2024] | - **Calculated change:** ($60,922M − $26,974M) ÷ $26,974M = 125.85%, which matches the 10-K's own statement that revenue for fiscal year 2024 was $60.9 billion, |
| d1_golden:calc-tsla-rev-growth:r1:t1:7 | $6,035 million | verified | ok_exact (review) | retrieved (uncited) passage 0001628280-25-003063-0166: 'Energy generation and storage segment revenue' 6.035e+09 | Automotive sales  fell from $78,509 million to $72,480 million, while Energy generation and storage segment revenue  rose from $6,035 million to $10,086 million |
| d1_golden:calc-tsla-rev-growth:r1:t1:8 | $10,086 million | verified | ok_exact (review) | retrieved (uncited) passage 0001628280-25-003063-0166: 'Energy generation and storage segment revenue' 1.0086e+10 | Automotive sales  fell from $78,509 million to $72,480 million, while Energy generation and storage segment revenue  rose from $6,035 million to $10,086 million |
| d1_golden:calc-tsla-rev-growth:r1:t1:9 | 67% | verified | ok_exact (review) | retrieved (uncited) passage 0001628280-25-003063-0166: 'Energy generation and storage segment revenue' 67.0% | Automotive sales  fell from $78,509 million to $72,480 million, while Energy generation and storage segment revenue  rose from $6,035 million to $10,086 million |
| d1_golden:calc-tsla-rev-growth:r1:t1:10 | $8,319 million | verified | ok_exact (review) | retrieved (uncited) passage 0001628280-25-003063-0166: 'Services and other' 8.319e+09 | Services and other revenue also grew, from $8,319 million to $10,534 million, per the same table. |
| d1_golden:calc-tsla-rev-growth:r1:t1:11 | $10,534 million | verified | ok_exact (review) | retrieved (uncited) passage 0001628280-25-003063-0166: 'Services and other' 1.0534e+10 | Services and other revenue also grew, from $8,319 million to $10,534 million, per the same table. |
| d1_golden:calc-aapl-net-margin:r1:t1:6 | 25.31% | computed | ok_exact (review) | loose: cagr revenue AAPL (2007, 2017) = 25.313 | - Net margin: 25.31% |
| d1_golden:calc-googl-ni-growth:r1:t1:3 | $100.1 billion | verified | ok_rounded (review) | retrieved (uncited) passage 0001652044-26-000018-0237: 'Net income' 1.00118e+11 | Net income was $100,118 million in FY2024 (ended 2024-12-31) and $132,170 million in FY2025 (ended 2025-12-31) , or roughly $100.1 billion and $132.2 billion |
| d1_golden:compare-aapl-msft-rd:r1:t1:4 | $31,370 | unverified | ok_exact (review) | retrieved (uncited) passage 0000320193-24-000123-0158: 'Research and development' 31,370 | - Apple: Research and development $31,370, change 5%, 2023 $29,915 |
| d1_golden:compare-tsla-adbe-ni:r1:t1:4 | $14,997 million | verified | ok_exact (review) | retrieved (uncited) passage 0001628280-25-003063-0262: 'Net income attributable to common stockholders' 1.4997e+10 | / Tesla / Dec 31, 2024 / $7,091 million / $14,997 million / −52.7% / |
| d1_golden:compare-tsla-adbe-ni:r1:t1:7 | $5,428 million | unverified | ok_exact (review) | retrieved (uncited) passage 0000796343-25-000004-0254: 'Net income' 5.428e+09 | / Adobe / Nov 29, 2024 / $5,560 million / $5,428 million / +2.4% / |