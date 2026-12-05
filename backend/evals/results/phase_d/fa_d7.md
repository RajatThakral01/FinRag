# Fact audit (d7_consistency)

33 answers, 319 figures, 319 financial; ✅ 314 (98.43 %), ❌ 5, verified-but-wrong **4**, pending review 12

| verifier \ audit | ✅ exact | ✅ rounded correctly | ❌ wrong period | ❌ wrong scale | ❌ wrong value | ❌ not in any source | ⚪ not a financial figure | total |
|---|---|---|---|---|---|---|---|---|
| verified | 165 | 77 | 0 | 0 | 2 | 0 | 0 | 244 |
| computed | 27 | 11 | 0 | 0 | 2 | 0 | 0 | 40 |
| unverified | 34 | 0 | 0 | 0 | 1 | 0 | 0 | 35 |

## ❌ and review rows

| fid | figure | verifier | label | evidence | sentence |
|---|---|---|---|---|---|
| d7_consistency:compare-tsla-adbe-ni:r2:t1:1 | $5,560 million | unverified | ok_exact (review) | retrieved (uncited) passage 0000796343-25-000004-0254: 'Net income' 5.56e+09 | Tesla reported higher net income than Adobe for 2024: $7,091 million  for Tesla's FY2024 versus $5,560 million  for Adobe's FY2024, a difference of $1,531 milli |
| d7_consistency:compare-tsla-adbe-ni:r2:t1:9 | $270 million | verified | ok_exact (review) | retrieved (uncited) passage 0001628280-25-003063-0311: '' 2.7e+08 | Excluding that $270 million contribution, Tesla's FY2024 figure would be $6,821 million, and its gap over Adobe would be $1,261 million |
| d7_consistency:compare-tsla-adbe-ni:r2:t1:10 | $6,821 million | computed | bad_value (review) | SEC TSLA netinc FY2024 = 7.091e+09; answer 6.821e+09 | Excluding that $270 million contribution, Tesla's FY2024 figure would be $6,821 million, and its gap over Adobe would be $1,261 million |
| d7_consistency:compare-tsla-adbe-ni:r2:t1:11 | $1,261 million | computed | bad_value (review) | SEC ADBE netinc FY2024 = 5.56e+09; answer 1.261e+09 | Excluding that $270 million contribution, Tesla's FY2024 figure would be $6,821 million, and its gap over Adobe would be $1,261 million |
| d7_consistency:metric-nvda-operating_income:r3:t1:0 | $32,974 million | unverified | bad_value (review) | SEC NVDA opinc FY2024 = 3.2972e+10; answer 3.2974e+10 | NVIDIA's operating income for fiscal year 2024, which ended January 28, 2024, was $32,974 million |
| d7_consistency:metric-nvda-operating_income:r3:t1:8 | $32,016 | unverified | ok_exact (review) | retrieved (uncited) passage 0001045810-24-000029-0382: 'Operating income (loss)' 32,016 | / Compute & Networking / $32,016 / |
| d7_consistency:metric-nvda-operating_income:r3:t1:9 | $5,846 | unverified | ok_exact (review) | retrieved (uncited) passage 0001045810-24-000029-0382: 'Operating income (loss)' 5,846 | / Graphics / $5,846 / |
| d7_consistency:metric-nvda-operating_income:r3:t1:10 | 4,890 | unverified | ok_exact (review) | retrieved (uncited) passage 0001045810-24-000029-0382: 'Operating income (loss)' 4,890 | / All Other / $(4,890) / |
| d7_consistency:metric-nvda-operating_income:r3:t1:11 | $32,972 | unverified | ok_exact (review) | retrieved (uncited) passage 0001045810-24-000029-0382: 'Operating income (loss)' 32,972 | / Consolidated / $32,972 / |
| d7_consistency:compare-tsla-adbe-ni:r3:t1:8 | $1,593 million | computed | ok_rounded (review) | loose: ADBE liabilities FY2016−FY2012 = 1.59312e+09 (line item/year not confirmed) | On that basis the gap to Adobe is $1,593 million |
| d7_consistency:compare-tsla-adbe-ni:r3:t1:12 | $8,891 million | verified | bad_value (review) | SEC TSLA netinc FY2023 = 1.4997e+10; answer 8.891e+09 | It was $8,891 million  in FY2023 and $7,076 million  in FY2024 |
| d7_consistency:compare-tsla-adbe-ni:r3:t1:13 | $7,076 million | verified | bad_value (review) | SEC TSLA netinc FY2024 = 7.091e+09; answer 7.076e+09 | It was $8,891 million  in FY2023 and $7,076 million  in FY2024 |