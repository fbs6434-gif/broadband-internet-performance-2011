# Multi-year FCC MBA gateway trends (2011-2023)

This report extends the 2011 SIGCOMM gateway reproduction to all available FCC Measuring Broadband America raw months. The unit of analysis is the gateway measurement: active throughput, idle and under-load latency, loss, jitter, and diurnal throughput. All available raw tarballs are streamed directly from the `mba-data` object store; no raw data are stored in the repository.

## Data and method

- Collection years: 2011-2023; 140 processed year-month files.

- Per-unit monthly metrics are computed from `curr_httpgetmt`, `curr_httppostmt`, `curr_ping`, `curr_dlping`, `curr_ulping`, and `curr_udpjitter`.

- Throughput is final `bytes_sec`; PowerBoost is the last over the first 5-second interval for 2011-2015. From 2016 each test is single-shot, so a warmup burst ratio (final / warmup throughput) is reported instead.

- Under-load latency ratios use median RTT from `curr_dlping`/`curr_ulping` divided by median idle `curr_ping` RTT for each unit. Provider and overall under-load series are medians across units per month; provider values require at least 10 units.

- Baseline latency distributions use each unit's p10 idle ping RTT. The FCC MBA archive does not include a separate last-mile baseline ping, so this is an end-to-end proxy for the paper's last-mile metric.

- Local time uses the FCC profile timezone offsets, with US DST applied; diurnal swing compares 20:00-22:00 with 03:00-05:00 local time.

- Target classes are M-Lab, Level3, SamKnows, ISP-hosted, and other. The mix changes sharply across years, so absolute throughput is not a clean cross-era comparison; normalized and within-unit metrics are the main trend evidence.


## Key results

- Median unit-month average download grew from 11.7 Mbit/s in 2011 to 120.7 Mbit/s in 2023.

- Median unit-month average upload grew from 1.0 to 20.0 Mbit/s over the same period.

- Median unit-month diurnal download drop fell from 0.3% to 0.0%.

- Median per-unit p10 baseline idle RTT moved from 19.8 ms to 15.1 ms; median download under-load ratio from 3.9x to 1.8x and upload under-load ratio from 22.4x to 3.2x.

- Median UDP jitter (sparse in 2011, broadly available from 2012) is 277 microseconds downstream in 2023.


## Latency under load

Paper Fig. 13 plots the factor by which latency rises when the access link is saturated. In FCC MBA this is computed from `curr_dlping` and `curr_ulping` relative to idle `curr_ping`, per unit. The 2011 per-unit median ratios (all available 2011 months) are:

| Provider | Download saturated | Upload saturated |
|---|---:|---:|
| AT&T | 3.53x | 20.90x |
| Cablevision | 4.18x | 28.21x |
| Charter | 1.39x | 19.78x |
| Comcast | 5.96x | 22.54x |
| Cox | 1.58x | 14.91x |
| Qwest | 4.17x | 15.90x |
| TimeWarner | 4.96x | 33.89x |
| Verizon | 11.52x | 22.32x |

The 2011 values reproduce the paper's key qualitative result: upload saturation causes much larger latency inflation than download saturation for every provider, with a wide spread across ISPs and the lowest download ratios at Charter and Cox. Across the full archive, the overall median download ratio fell from 4.0x to 1.8x and the upload ratio from 22.5x to 3.1x between 2011 and 2023 (monthly medians).


## Figures

![National throughput trend.](figures/fig01_national_throughput.png)

![ISP throughput trajectories.](figures/fig02_isp_throughput.png)

![PowerBoost and warmup burst ratios.](figures/fig03_powerboost_burst.png)

![Diurnal congestion by ISP.](figures/fig04_diurnal.png)

![Baseline latency and latency under load.](figures/fig05_latency.png)

![Loss and jitter.](figures/fig06_loss_jitter.png)

![Target mix and profile coverage.](figures/fig07_targets_coverage.png)

![Units and technology mix.](figures/fig08_units_technology.png)

![UDP latency by provider, monthly, 2011-2023.](figures/fig09_udp_latency_2011_2023.png)

![Traceroute first-public-hop latency by provider, monthly, 2011-2023.](figures/fig10_traceroute_latency_2011_2023.png)

![Baseline latency distribution by provider, 2011 vs 2023 (paper Fig. 12 analog).](figures/fig12_baseline_latency_distribution.png)

![Latency under load by provider, 2011 (paper Fig. 13 analog).](figures/fig13_underload_reproduction_2011.png)

![Latency under load during download saturation, monthly by provider and overall, 2011-2023.](figures/fig13_underload_download_2011_2023.png)

![Latency under load during upload saturation, monthly by provider and overall, 2011-2023.](figures/fig13_underload_upload_2011_2023.png)

![Overall latency under load, monthly median and IQR, 2011-2023.](figures/fig14_underload_overall_2011_2023.png)


## Caveats

- Data availability: 2023-03 contains no gateway test members; 2016-07 lacks upload under-load probes; 2020-01 lacks download and upload under-load probes. A small number of malformed multi-target rows in 2021-03 were skipped.

- The 2011 paper's exact Dec 2010-Jan 2011 window is not in the archive; the trend uses available collection months.

- The 2016 test redesign removes the six-snapshot PowerBoost; the warmup burst ratio is not identical.

- ISP/technology labels come from each year's FCC profile. Units absent from the profile are kept in national totals but excluded from ISP/technology splits; coverage is shown in Figure 7.

- Target hostnames change by year and hosting network. Absolute throughput levels and absolute latency partly reflect target changes; under-load ratios are normalized within each unit but still share this target-mix caveat.

- The 2011 trend year contains only February-June. Qwest ends in 2015, TimeWarner in 2016, and AT&T in 2021; later panels show only providers still profiled with at least 10 units.

- Baseline latency here is idle gateway-to-target ping, not the paper's last-mile latency; under-load latency is also gateway-to-target.


## Files

- `output/trends/annual_national.csv`, `annual_isp.csv`, `annual_technology.csv`, `monthly_national.csv`, `target_mix.csv`, `coverage.csv`

- `output/trends/unit_month_metrics.parquet` (per-unit monthly metrics)

- `output/trends/baseline_latency_distribution.csv`, `underload_provider_month.csv`, `underload_overall_month.csv`, `underload_provider_year.csv`, `underload_2011_provider_summary.csv`
