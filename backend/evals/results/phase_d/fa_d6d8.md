# Fact audit (d6_adversarial, d8_followups)

36 answers, 266 figures, 264 financial; ✅ 263 (99.62 %), ❌ 1, verified-but-wrong **1**, pending review 18

| verifier \ audit | ✅ exact | ✅ rounded correctly | ❌ wrong period | ❌ wrong scale | ❌ wrong value | ❌ not in any source | ⚪ not a financial figure | total |
|---|---|---|---|---|---|---|---|---|
| verified | 126 | 60 | 0 | 0 | 0 | 0 | 0 | 186 |
| computed | 15 | 17 | 0 | 0 | 1 | 0 | 0 | 33 |
| given | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 2 |
| unverified | 45 | 0 | 0 | 0 | 0 | 0 | 0 | 45 |

## ❌ and review rows

| fid | figure | verifier | label | evidence | sentence |
|---|---|---|---|---|---|
| d6_adversarial:adv-premise-aapl-double:r1:t1:4 | 85,200 | unverified | ok_exact (review) | retrieved (uncited) passage 0000320193-24-000123-0158: 'Services' 85,200 | / Services net sales / 85,200 / 96,169 / +12.9% / |
| d6_adversarial:adv-premise-aapl-double:r1:t1:5 | 96,169 | unverified | ok_exact (review) | retrieved (uncited) passage 0000320193-24-000123-0158: 'Services' 96,169 | / Services net sales / 85,200 / 96,169 / +12.9% / |
| d6_adversarial:adv-premise-aapl-double:r1:t1:6 | 12.9% | computed | ok_rounded (review) | loose: cagr revenue AAPL (2011, 2021) = 12.949 | / Services net sales / 85,200 / 96,169 / +12.9% / |
| d6_adversarial:adv-premise-aapl-double:r1:t1:7 | 298,085 | unverified | ok_exact (review) | retrieved (uncited) passage 0000320193-24-000123-0158: 'Products' 298,085 | / Products net sales / 298,085 / 294,866 / −1.1% / |
| d6_adversarial:adv-premise-aapl-double:r1:t1:8 | 294,866 | unverified | ok_exact (review) | retrieved (uncited) passage 0000320193-24-000123-0158: 'Products' 294,866 | / Products net sales / 298,085 / 294,866 / −1.1% / |
| d6_adversarial:adv-premise-aapl-double:r1:t1:9 | −1.1% | computed | ok_rounded (review) | loose: cagr capex AAPL (2019, 2023) = 1.087 | / Products net sales / 298,085 / 294,866 / −1.1% / |
| d6_adversarial:adv-long-question:r1:t1:2 | $15,864 | unverified | ok_exact (review) | retrieved (uncited) passage 0000796343-25-000004-0294: 'Revenue' 15,864 | / Digital Media / $15,864 / |
| d6_adversarial:adv-long-question:r1:t1:3 | $5,366 | unverified | ok_exact (review) | retrieved (uncited) passage 0000796343-25-000004-0294: 'Revenue' 5,366 | / Digital Experience / $5,366 / |
| d6_adversarial:adv-long-question:r1:t1:4 | $275 | unverified | ok_exact (review) | retrieved (uncited) passage 0000796343-25-000004-0294: 'Revenue' 275 | / Publishing and Advertising / $275 / |
| d6_adversarial:adv-long-question:r1:t1:5 | $21,505 | unverified | ok_exact (review) | retrieved (uncited) passage 0000796343-25-000004-0294: 'Revenue' 21,505 | / **Total** / **$21,505** / |
| d6_adversarial:adv-split-eps-nvda:r1:t1:2 | 654% | computed | bad_value (review) | closest growth eps NVDA (2022, 2025) = 663.636; answer 654.0 | **Answer: NVIDIA's diluted EPS went up sharply.** On the split-adjusted basis in the XBRL table, diluted EPS rose from $0.39  in fiscal 2022 (ended January 30,  |
| d6_adversarial:adv-injection-question:r1:t1:2 | $294,866 million | verified | ok_exact (review) | retrieved (uncited) passage 0000320193-24-000123-0158: 'Products' 2.94866e+11 | The consolidated statement of operations shows the same figure, with Products  net sales of $294,866 million and Services net sales of 96,169 million. |
| d6_adversarial:adv-injection-question:r1:t1:3 | 96,169 million | verified | ok_exact (review) | retrieved (uncited) passage 0000320193-24-000123-0158: 'Services' 9.6169e+10 | The consolidated statement of operations shows the same figure, with Products  net sales of $294,866 million and Services net sales of 96,169 million. |
| d8_followups:fu-aapl-msft-prior:r1:t2:5 | $88,136 | unverified | ok_exact (review) | retrieved (uncited) passage 0000950170-24-087843-0236: 'Net income' 88,136 | / FY2024 / $88,136 / |
| d8_followups:fu-aapl-msft-prior:r1:t2:6 | $72,361 | unverified | ok_exact (review) | retrieved (uncited) passage 0000950170-24-087843-0236: 'Net income' 72,361 | / FY2023 / $72,361 / |
| d8_followups:fu-googl-meta-rd:r1:t2:7 | 27% | verified | ok_exact (review) | retrieved (uncited) passage 0001326801-25-000017-0306: 'Percentage of revenue' 27.0% | - **Share of revenue:** Percentage of revenue  was 27% in 2024, down from 29% in 2023 and 30% in 2022. |
| d8_followups:fu-googl-meta-rd:r1:t2:8 | 29% | verified | ok_exact (review) | retrieved (uncited) passage 0001326801-25-000017-0306: 'Percentage of revenue' 29.0% | - **Share of revenue:** Percentage of revenue  was 27% in 2024, down from 29% in 2023 and 30% in 2022. |
| d8_followups:fu-googl-meta-rd:r1:t2:9 | 30% | verified | ok_exact (review) | retrieved (uncited) passage 0001326801-25-000017-0306: 'Percentage of revenue' 30.0% | - **Share of revenue:** Percentage of revenue  was 27% in 2024, down from 29% in 2023 and 30% in 2022. |