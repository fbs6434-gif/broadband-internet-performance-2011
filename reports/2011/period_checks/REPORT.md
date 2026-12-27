# 2011 gateway reproduction: period checks

These checks extend the SIGCOMM 2011 reproduction to the three periods requested:

1. **Whole first year:** every available 2011 month, February–June.
2. **Validated month:** March 2011, comparing the validated release against the raw February–June release.
3. **First available Dec 14–Jan 14 window:** 2012-12-14 00:00 UTC through 2013-01-15 00:00 UTC (32 calendar days, inclusive of Jan 14), pooling the December 2012 and January 2013 raw tarballs.

There is no 2010 FCC data, so the paper's actual 2010-12-14 to 2011-01-14 window cannot be reproduced. The 2012–2013 window is the earliest contiguous Dec 14–Jan 14 window available in the bulk release.

## Method

- Reused the streaming metric definitions in `src_trends.metrics` for throughput, ping, under-load latency, and jitter.
- Active-unit rules are period-level: **>100 M-Lab download tests** for download metrics and **>100 M-Lab upload tests** for upload metrics. This differs from the per-month active rule in the original 2011 tables when the whole 2011 period is pooled.
- Report the eight largest ISPs present in all periods: Comcast, AT&T, Time Warner, Verizon, Cox, Qwest, Charter, Cablevision.
- **Whole 2011** is combined from the existing exact monthly unit parquets `data/trends/units/2011-0{2..6}.parquet`: per-unit average and P95 are weighted by monthly M-Lab test counts, so P95 is a weighted approximation; other ratios are medians across months. This avoids a ~30-minute raw reprocessing of five months (~19 GB). Monthly results below are exact.
- **Validated March** was streamed from `curr_httpgetmt`, `curr_httppostmt`, `curr_ping`, `curr_dlping`, `curr_ulping`, and `curr_udpjitter`; web and UDP-latency files are not part of these checks.
- **Window** applied a UTC `dtime` filter while streaming the 2012-12 and 2013-01 raw tarballs. December uses the September 2012 profile and January uses the 2013 profile.
- Metrics:
  - P95 throughput: per-user 95th percentile M-Lab download/upload throughput.
  - Avg/P95: per-user mean divided by P95 (higher = flatter/more consistent throughput).
  - PowerBoost: median per-user median `last_interval / first_interval` M-Lab ratio; it is not identical to the paper's per-ISP progression curve.
  - Baseline p10: per-user 10th percentile idle ICMP RTT to M-Lab.
  - Under-load ratios: `src_trends` definition, loaded median / idle median. The original 2011 reproduction used idle p10 as the baseline, so these ratios are systematically lower and are comparable across these period checks, not directly to the earlier `src2011` under-load numbers.
  - Diurnal drop: median per-user evening (20–22) vs night (3–5) drop; this is a per-user median, not the aggregate hourly-median definition used in the original paper reproduction.
  - Idle loss: all-target ping loss during idle tests.

## Overall results

| Period | Units | Active dl | Active share | P95 down (Mbit/s) | Avg/P95 down | P95 up (Mbit/s) | PowerBoost down | Baseline p10 (ms) | UL down ratio | UL up ratio | Idle loss (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2011 full (Feb-Jun) | 6249 | 6067 | 0.971 | 14.53 | 0.960 | 1.37 | 1.00 | 22.23 | 3.30 | 22.52 | 0.395 |
| 2011 Mar raw | 6203 | 5474 | 0.882 | 14.56 | 0.969 | 1.15 | 1.00 | 22.26 | 3.15 | 21.89 | 0.521 |
| 2011 Mar validated | 6199 | 5448 | 0.879 | 14.55 | 0.971 | 1.14 | 1.00 | 22.27 | 3.17 | 22.05 | 0.518 |
| 2012-12-14..2013-01-14 | 5119 | 4368 | 0.853 | 18.09 | 0.951 | 2.78 | 1.00 | 21.66 | 3.79 | 19.11 | 0.228 |

Units and active counts above are restricted to the eight-ISP panel. Across all ISPs, raw March has 7,365 units and validated March has 7,360 units; paired comparison units in the eight-ISP panel are 6,199.

Key readings:

- **Validated vs raw March is close:** active downloads 5,474 → 5,448 (-0.5%), median P95 14.559 → 14.550 Mbit/s (-0.06%), consistency 0.969 → 0.971, baseline 22.255 → 22.275 ms, under-load down/up 3.15/21.89 → 3.17/22.05, idle loss 0.521% → 0.518%. Paired-unit P95 correlation is 0.986 and the median relative P95 change is 0.0%. Validated processing contains 33.3M rows across the six files versus 65.8M in raw, but M-Lab test counts are only ~1.2% lower (1.788M → 1.765M downloads), so the comparison is driven by nearly the same throughput tests.
- **Whole 2011 is stable across available months:** pooled median P95 is 14.53 Mbit/s and monthly medians range 14.56–14.98 Mbit/s; monthly Avg/P95 is 0.97 throughout and baseline is 22.05–22.81 ms. February has the lowest active share (0.699), reflecting the partial first month.
- **First Dec 14–Jan 14 window is faster but not like-for-like:** median P95 download rises to 18.09 Mbit/s and upload P95 to 2.78 Mbit/s; baseline p10 is similar (21.66 ms); active share is lower (0.853). The ISP mix and tiers changed substantially (for example Charter, Verizon, and Time Warner P95 download; Comcast/TWC upload and PowerBoost), and per-user evening drops differ sharply from 2011 (Cablevision median 52.8% in 2011 vs 0.98% in the window; Cox 13.9% vs 2.0%). The window therefore measures a different deployment/era, not just a seasonal shift.

## 2011 monthly trajectory

| Month | Units | Active dl | Active share | P95 down | Avg/P95 | P95 up | PB down | Base ms | UL down | UL up | Loss % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2011-02 | 4828 | 3373 | 0.699 | 14.98 | 0.97 | 1.81 | 1.00 | 22.81 | 3.57 | 21.68 | 0.366 |
| 2011-03 | 6203 | 5474 | 0.882 | 14.56 | 0.97 | 1.15 | 1.00 | 22.26 | 3.15 | 21.89 | 0.521 |
| 2011-04 | 5944 | 5355 | 0.901 | 14.56 | 0.97 | 1.18 | 1.00 | 22.18 | 3.18 | 22.49 | 0.376 |
| 2011-05 | 5838 | 5335 | 0.914 | 14.58 | 0.97 | 1.20 | 1.00 | 22.14 | 3.23 | 22.33 | 0.345 |
| 2011-06 | 5672 | 5227 | 0.922 | 14.65 | 0.97 | 1.49 | 1.00 | 22.05 | 3.23 | 21.98 | 0.363 |

![2011 monthly trajectory](fig_2011_monthly.png)

## Per-ISP: whole 2011 (Feb–Jun)

| ISP | Units | Active dl | P95 down | Avg/P95 down | P95 up | PB down | Diurnal drop % | Base ms | UL down | UL up | Loss % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Comcast | 1129 | 1114 | 15.10 | 0.960 | 3.07 | 0.75 | 0.20 | 18.63 | 4.34 | 21.19 | 0.325 |
| AT&T | 1150 | 1111 | 5.14 | 0.975 | 0.67 | 1.00 | 0.56 | 26.10 | 3.37 | 21.13 | 0.504 |
| TimeWarner | 1261 | 1233 | 12.12 | 0.952 | 0.99 | 1.00 | 0.21 | 22.15 | 3.53 | 33.55 | 0.449 |
| Verizon | 935 | 873 | 19.39 | 0.977 | 4.76 | 1.00 | 0.03 | 18.62 | 8.90 | 20.70 | 0.319 |
| Cox | 610 | 599 | 19.24 | 0.893 | 2.51 | 0.94 | 13.86 | 21.91 | 1.76 | 21.12 | 0.410 |
| Qwest | 358 | 351 | 5.91 | 0.972 | 0.78 | 1.00 | 0.21 | 58.04 | 3.61 | 14.26 | 0.587 |
| Charter | 637 | 624 | 14.56 | 0.960 | 1.14 | 0.99 | 0.20 | 24.40 | 1.31 | 20.19 | 0.230 |
| Cablevision | 169 | 162 | 15.76 | 0.726 | 2.14 | 1.00 | 52.80 | 10.53 | 4.21 | 29.57 | 0.272 |

## Per-ISP: 2012-12-14 to 2013-01-14

| ISP | Units | Active dl | P95 down | Avg/P95 down | P95 up | PB down | Diurnal drop % | Base ms | UL down | UL up | Loss % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Comcast | 1041 | 935 | 18.09 | 0.948 | 3.10 | 0.97 | 0.27 | 22.52 | 9.15 | 17.23 | 0.265 |
| AT&T | 603 | 483 | 5.79 | 0.975 | 0.96 | 1.01 | 0.30 | 28.27 | 2.46 | 20.92 | 0.338 |
| TimeWarner | 942 | 824 | 16.90 | 0.909 | 1.01 | 1.00 | 1.38 | 21.10 | 8.13 | 23.65 | 0.185 |
| Verizon | 810 | 620 | 30.74 | 0.986 | 25.39 | 1.00 | 0.05 | 11.60 | 10.58 | 9.85 | 0.163 |
| Cox | 622 | 556 | 19.60 | 0.939 | 2.45 | 0.92 | 1.98 | 21.57 | 2.19 | 20.51 | 0.305 |
| Qwest | 283 | 219 | 6.73 | 0.976 | 0.78 | 1.01 | 0.14 | 51.24 | 2.38 | 16.04 | 0.171 |
| Charter | 605 | 558 | 32.23 | 0.952 | 4.30 | 1.00 | 0.15 | 23.25 | 1.17 | 16.31 | 0.184 |
| Cablevision | 213 | 173 | 18.85 | 0.981 | 2.21 | 1.00 | 0.98 | 10.52 | 8.09 | 33.14 | 0.134 |

## Raw vs validated March 2011

| ISP | Raw units | Val units | Paired | Raw active | Val active | Raw P95 | Val P95 | Raw Avg/P95 | Val Avg/P95 | Raw base ms | Val base ms | Raw UL down | Val UL down | Raw loss % | Val loss % | P95 corr |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Comcast | 1125 | 1125 | 1125 | 1046 | 1044 | 15.08 | 15.08 | 0.97 | 0.98 | 18.78 | 18.77 | 4.20 | 4.24 | 0.433 | 0.423 | 0.99 |
| AT&T | 1138 | 1138 | 1138 | 998 | 987 | 5.13 | 5.13 | 0.98 | 0.98 | 25.93 | 26.19 | 3.27 | 3.28 | 0.523 | 0.522 | 0.98 |
| TimeWarner | 1251 | 1249 | 1249 | 1107 | 1100 | 12.11 | 12.11 | 0.96 | 0.96 | 22.15 | 22.08 | 3.35 | 3.35 | 0.582 | 0.584 | 0.97 |
| Verizon | 925 | 924 | 924 | 749 | 746 | 20.48 | 20.48 | 0.99 | 0.99 | 18.73 | 18.75 | 8.27 | 8.32 | 0.388 | 0.458 | 1.00 |
| Cox | 603 | 603 | 603 | 517 | 516 | 19.50 | 19.50 | 0.91 | 0.92 | 21.71 | 21.71 | 1.79 | 1.79 | 0.584 | 0.474 | 0.99 |
| Qwest | 358 | 358 | 358 | 310 | 309 | 5.88 | 5.86 | 0.98 | 0.98 | 59.74 | 59.99 | 3.63 | 3.69 | 0.970 | 1.051 | 0.92 |
| Charter | 635 | 634 | 634 | 599 | 598 | 14.57 | 14.56 | 0.96 | 0.96 | 24.40 | 24.39 | 1.31 | 1.31 | 0.493 | 0.488 | 0.90 |
| Cablevision | 168 | 168 | 168 | 148 | 148 | 15.76 | 15.76 | 0.72 | 0.72 | 10.70 | 10.68 | 4.17 | 4.19 | 0.293 | 0.149 | 1.00 |
| ALL8 | 6203 | 6199 | 6199 | 5474 | 5448 | 14.56 | 14.55 | 0.97 | 0.97 | 22.26 | 22.27 | 3.15 | 3.17 | 0.521 | 0.518 | 0.99 |

The TimeWarner upload P95 median shifts from 0.973 to 0.828 Mbit/s among active units because its upload distribution is bimodal near 0.75/1.0 Mbit/s and a handful of units cross the median gap; the paired median relative difference is 0.0%. Validated March is a cleaned subset rather than a wholly different measurement campaign, so differences in medians are generally small and metric-specific.

![Raw vs validated March](fig_validated_vs_raw.png)

## Figures

- `fig_consistency_cdf.png` — per-user download/upload Avg/P95 CDFs across the four periods.
- `fig_p95_cdf.png` — download P95 throughput CDF across periods.
- `fig_consistency_by_isp.png` — median download consistency by ISP and period.
- `fig_p95_by_isp.png` — median download P95 by ISP and period.
- `fig_underload_up_by_isp.png` — median upload under-load ratio by ISP and period.
- `fig_2011_monthly.png` — February–June 2011 trajectory.
- `fig_validated_vs_raw.png` — raw vs validated March comparison.

## Outputs

- `../../../output/2011/period_checks/period_summary.csv` — all periods × ISP + ALL8.
- `../../../output/2011/period_checks/period_summary_overall.csv`
- `../../../output/2011/period_checks/monthly_2011_summary.csv`
- `../../../output/2011/period_checks/validated_vs_raw_march.csv`
- `../../../output/2011/period_checks/window_summary.csv`
- `../../../output/2011/period_checks/window_stats.json`
- `../../../output/2011/period_checks/validated_mar_stats.json`
- `../../../output/2011/period_checks/unit_2011_mar_validated.parquet`
- `../../../output/2011/period_checks/unit_2012_12_14_2013_01_14.parquet`

## Reproduce

```bash
cd /home/jovyan/work/trends2011
python3 -m src_trends.period_check              # uses caches
python3 -m src_trends.period_check --force      # reprocess validated March + window
python3 -m src_trends.period_check --skip-window
```

Processed raw-window tarballs are deleted after streaming unless `--keep-raw` is passed. Validated March CSVs are not left extracted in `data/raw/2011/validated-march/`; the validated tar remains at `data/raw/2011/validated/validated-march-data-2011.tar.gz` and the processed cache is in `output/2011/period_checks/`.

## Limitations

- No 2010 FCC bulk data exists; the Dec 14–Jan 14 window uses 2012–2013.
- Whole-2011 P95 is a monthly weighted approximation; Feb–Jun monthly metrics are exact.
- The period checks exclude `curr_webget` and `curr_udplatency`; they cover M-Lab throughput, ping/dlping/ulping and jitter only.
- The `src_trends` under-load ratio uses idle median rather than the 2011 reproduction's idle p10 baseline.
- Diurnal drop is per-user median drop, not the paper's aggregate hourly-median drop.
- No traceroute is available for any of these periods; latency remains the ICMP edge/e2e proxy in the main 2011 report.
