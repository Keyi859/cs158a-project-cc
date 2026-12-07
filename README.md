# cs158a-project-cc
TCP Congestion Control Study: Reno vs CUBIC vs BBR

## Project Responsibilities

### Keyi Tan

- Run Experiments E1 and E2
- Create the required E1 and E2 plots
- Analyze and explain the E1 and E2 results
- Write the E1 and E2 sections of this README
- Set up the project folder and GitHub repository
- Decide the experimental setup for E6
- Complete Experiment E6
- Combine the code, data, plots, and README

### Alisha Pol

- Complete the TODOs in `dumbbell.py`
- Set up and test the Mininet environment
- Run the validation experiments
- Complete Experiments E3, E4, and E5

## Experimental Environment

The experiments were run inside an Ubuntu 22.04 Mininet virtual machine on an
Apple Silicon Mac using Multipass. The VM was allocated 2 virtual CPU cores
and used Linux kernel 5.15.0-203-generic. Because the experiments ran in a
virtualized environment, occasional scheduling and timer delays can affect
individual ping and `ss` timestamps.

## Validation

The main 10 ms one-way-delay configuration was validated with `tc`, `ping`,
and a 30-second CUBIC `iperf3` run. The validation files are stored in
`data/validation/`, and the summary can be regenerated with:

```bash
python3 analyze_validation.py
```

| Check | Result |
|---|---|
| `tc` on `s1-eth1` | HTB with a netem limit of 83 packets |
| Ping RTT, replies 2–10 | Minimum 25.00 ms, average 36.96 ms, maximum 61.40 ms, standard deviation 13.49 ms |
| First ping reply | 55.70 ms, likely affected by ARP address resolution |
| CUBIC receiver throughput | 46.9 Mbps |
| Lowest `ss` RTT over all 45 E1/E2 trials (not part of the validation run) | 20.02 ms |

**Buffer and throughput.** The `tc` output confirms the intended buffer: an HTB
rate limiter with a netem limit of 83 packets, which is 1 BDP at a 20 ms
RTT_min. The CUBIC receiver rate of 46.9 Mbps is slightly below the 47–48 Mbps
the handout expects (the header-overhead ceiling computed by
`analyze_validation.py` is 47.8 Mbps). This is a 30 s average that includes the
ramp-up out of slow start, and the run also suffered from the VM timing noise
described below. After discarding the first 5 s, the steady-state CUBIC rate in
E1 is 47.8 Mbps, at the ceiling.

**Ping.** The ping result is not clean. Replies 2–10 ranged from 25.0 to 61.4 ms
instead of staying at about RTT_min, which the handout identifies as a symptom
of late VM timers. This run therefore cannot serve as the RTT_min measurement
for the 10 ms setting, and we did not repeat it. The first reply (55.7 ms) is
also larger because it waits for ARP resolution.

**Where RTT_min comes from instead.** E1 and E2 use RTT_min = 20.1 ms. This is
not a ping measurement. It is based on the lowest `ss` RTT over all 45 E1/E2
trials, which is 20.02 ms, and 20.1 ms is 0.08 ms above it, so the choice
changes the p99 queueing delays in E2 by less than 0.1 ms. Two observations
suggest that the E1/E2 runs themselves did not suffer from the timer problem
seen in this ping: the lowest `ss` RTT is the same 20.02 ms in every E1/E2
buffer setting, and the p99 queueing delay of Reno and CUBIC matches the `B/C`
prediction to within about 1 ms (see E2). The validation pings for the E6
settings (5, 20, and 40 ms one-way delay) were clean: replies after the first
stayed within 0.1 ms of 10.0, 40.1, and 80.0 ms, which shows that the VM could
produce stable delays on those runs. The weakness that remains is that the E1/E2
configuration has no clean ping of its own.

## E1. Single Flow: cwnd(t)

For E1, we ran one TCP flow at a time using Reno, CUBIC, and BBR. Each algorithm was tested with five trials using a 50 Mbps bottleneck, an RTT_min of 20.1 ms (see Validation for how this value was obtained), and a buffer size of 1 BDP (83 packets). The raw data was collected from the `iperf3` JSON logs and the TCP state samples from `ss`.

To regenerate the E1 plots and statistics from the repository root:

```bash
python3 analyze_e1.py
```

For throughput, we discard the first 5 seconds and average the remaining per-interval `iperf3` rates, as required by the handout. The sampler keeps the recorded timestamps; samples arrive about every 20 ms rather than exactly every 10 ms, which is still far finer than the shortest cwnd cycle we observe (about 2.6 s). The separate validation ping was noisy (minimum 25.0 ms, see Validation), so the RTT_min used in E1 comes from the lowest `ss` RTT (20.02 ms; 20.1 ms is used in the analysis) rather than from that ping.

### Congestion Window Behavior

![cwnd comparison](plots/e1/cwnd_t1_comparison.png)

**Reno** shows the expected AIMD sawtooth. Its congestion window grows by about one packet per RTT and halves after a loss, oscillating between about 83 and 166 packets. The peak of 166 is BDP + B (83 + 83): the window can only grow until the pipe and the queue are both full, and halving it gives exactly one BDP, so the link stays busy. The model also predicts the period. Growing from 83 to 166 takes about 83 RTTs, and the RTT rises from 20 ms to about 40 ms as the queue fills, so the average is about 31 ms and the period is about 83 × 31 ms ≈ 2.6 s. The measured median period over all five trials is 2.60 s (mean 2.58 s, std 0.22 s). Reno also reaches about 334 packets during slow start; this is expected because slow start is exponential and is not part of the AIMD model after the first 5 seconds.

**CUBIC** has a smoother, concave-then-flat growth after each loss and backs off to about 70% of its peak (about 115 packets after a loss at 166), matching Linux's `beta = 0.7`. The model is `W(t) = C_c (t - K)^3 + W_max`, with `K = cube_root(W_max (1 - beta) / C_c)` and `C_c = 0.4`. With `W_max = 166` it predicts `K ≈ 5.0 s`, but the measured period is shorter: median 3.44 s (mean 3.34 s, std 0.40 s). A likely reason is Linux CUBIC's TCP-friendly region: at a 20 ms RTT, the Reno-equivalent window that CUBIC tracks grows by about `3(1 - beta)/(1 + beta) ≈ 0.53` packets per RTT, and recovering from about 116 to 166 packets at that rate takes about 94 RTTs × 35 ms ≈ 3.3 s, close to what we measure. So at this small BDP, CUBIC is limited by its Reno-friendly growth rather than by the cubic curve, which is why its trace is not an exact fit to `W(t)`. (This is a back-of-envelope estimate of the mechanism; we did not instrument the kernel to confirm it.)

**BBR** is model-based rather than loss-based, so its cwnd does not form a sawtooth. It stays near 180 packets for most of the experiment and periodically drops to about 4 packets. These drops are ProbeRTT: every 10.3 s BBR cuts its in-flight data for about 0.24 s to re-measure RTprop. The 180-packet level should not be read as one BDP (83 packets). Linux BBR caps cwnd at about `2 * BtlBw * RTprop` (≈ 167 packets) plus implementation and measurement overhead, so it can legitimately have more than one BDP allowed in flight even while it paces at the bottleneck rate.

### Throughput Results

![throughput comparison](plots/e1/throughput_mean_errorbars.png)

| Algorithm | Mean throughput (Mbps) | Standard deviation (Mbps) |
|---|---:|---:|
| Reno | 47.66 | 0.38 |
| CUBIC | 47.80 | 0.03 |
| BBR | 46.59 | 0.33 |

All three algorithms achieved throughput close to the 50 Mbps bottleneck capacity. Part of the gap to 50 Mbps is header overhead: each 1500-byte packet carries 1448 bytes of payload, so even a perfectly full link delivers about 48.3 Mbps of TCP payload. The remainder (about 0.5 Mbps for Reno and CUBIC) is plausibly time lost around loss recovery, which we did not isolate.

BBR is about 1.1–1.2 Mbps below Reno and CUBIC, and ProbeRTT accounts for most of it. The ProbeRTT dips occupy about 2.3% of the time (0.24 s every 10.3 s), and 2.3% of 47.7 Mbps is about 1.1 Mbps. Reno and CUBIC have no such periodic dip, so they do not pay this cost.

The throughput differences are small because all three algorithms keep the bottleneck mostly utilized at a 1 BDP buffer. The main difference between the algorithms is therefore visible in the shape of `cwnd(t)` rather than in the average throughput. The E2 1-BDP configuration reuses these E1 files.

## E2. Varying the Buffer Size

For E2, we tested buffer sizes of 0.1 BDP, 1 BDP, and 4 BDP (8, 83, and 333 packets). We used a 50 Mbps bottleneck and an RTT_min of 20.1 ms (see Validation). Reno, CUBIC, and BBR were tested with five trials for each buffer size. The five trials from E1 were reused for the 1 BDP configuration.

To regenerate the E2 plots, pass RTT_min (the Validation section explains where 20.1 ms comes from):

```bash
python3 analyze_e2.py --rtt-min-ms 20.1
```

All RTT statistics use the steady-state window: the first 5 s (slow start) and the last 1 s (connection teardown) are excluded.

The predicted peak queueing delay is `B / C = buf * RTT_min`, which is about 2.0 ms, 20.1 ms, and 80.4 ms for 0.1, 1, and 4 BDP. This is a prediction of the peak, not of the mean RTT. We compare it with the 99th percentile (p99) of the RTT samples rather than the single largest sample; the reason is explained in the Queueing Delay section.

### Throughput

![throughput versus buffer size](plots/e2/throughput_vs_buffer.png)

With a very small buffer of 0.1 BDP, the loss-based algorithms could not fully utilize the link. Reno achieved 38.02 Mbps and CUBIC achieved 42.09 Mbps. BBR achieved the highest throughput at 46.44 Mbps because it paces at its estimated bottleneck rate and does not need a queue to absorb a window oscillation.

When the buffer increased to 1 BDP, Reno and CUBIC reached 47.66 and 47.80 Mbps. With a 4 BDP buffer, their throughput increased only slightly (47.85 and 47.77 Mbps). Increasing the buffer beyond 1 BDP therefore provides almost no throughput benefit in this experiment.

| Buffer size | Algorithm | Mean throughput (Mbps) | Utilization |
|---|---|---:|---:|
| 0.1 BDP | Reno | 38.02 | 76.05% |
| 0.1 BDP | CUBIC | 42.09 | 84.19% |
| 0.1 BDP | BBR | 46.44 | 92.89% |
| 1 BDP | Reno | 47.66 | 95.32% |
| 1 BDP | CUBIC | 47.80 | 95.59% |
| 1 BDP | BBR | 46.59 | 93.18% |
| 4 BDP | Reno | 47.85 | 95.71% |
| 4 BDP | CUBIC | 47.77 | 95.54% |
| 4 BDP | BBR | 46.75 | 93.49% |

### Queueing Delay

![queueing delay versus buffer size](plots/e2/queueing_delay_vs_buffer.png)

The buffer size has a much stronger effect on queueing delay than on throughput. Reno's mean queueing delay increased from 0.38 ms with a 0.1 BDP buffer to 57.51 ms with a 4 BDP buffer. CUBIC showed an even larger increase, reaching 66.24 ms. This is bufferbloat: loss-based algorithms keep increasing their congestion windows until the queue is full, so the extra packets only add waiting time and no throughput. CUBIC's mean delay is higher than Reno's, plausibly because its window flattens near `W_max` and so spends more of each cycle close to its peak, while Reno spends more of the cycle in the lower part of its sawtooth.

BBR kept a much smaller average queueing delay: 2.76 ms with a 4 BDP buffer, because it estimates the bottleneck bandwidth and propagation RTT instead of filling the queue until loss.

| Buffer size | Reno queueing delay | CUBIC queueing delay | BBR queueing delay |
|---|---:|---:|---:|
| 0.1 BDP | 0.38 ms | 0.38 ms | 0.51 ms |
| 1 BDP | 10.67 ms | 15.04 ms | 3.16 ms |
| 4 BDP | 57.51 ms | 66.24 ms | 2.76 ms |

#### Peak delay versus the B/C prediction

![p99 queueing delay versus B/C prediction](plots/e2/peak_queueing_delay_vs_prediction.png)

| Buffer size | Predicted B/C | Reno p99 | CUBIC p99 | BBR p99 |
|---|---:|---:|---:|---:|
| 0.1 BDP | 2.01 ms | 2.00 ± 0.06 ms | 1.90 ± 0.05 ms | 1.99 ± 0.02 ms |
| 1 BDP | 20.10 ms | 20.31 ± 0.13 ms | 19.78 ± 0.08 ms | 11.05 ± 6.83 ms |
| 4 BDP | 80.40 ms | 79.93 ± 0.10 ms | 80.89 ± 0.07 ms | 8.65 ± 1.64 ms |

For Reno and CUBIC the p99 queueing delay matches `B / C` to within about 1 ms at every buffer size, which confirms the model: a loss-based flow fills the buffer before every loss, so the worst-case wait is exactly one full buffer drained at C. BBR stays well below `B / C` at 1 and 4 BDP because it does not fill the queue. At 0.1 BDP its p99 equals `B / C` because the 8-packet buffer is so small that BBR's own in-flight allowance is enough to fill it, which is also why it loses so many packets there (see below).

We use p99 instead of the maximum because a single sample is dominated by measurement artifacts. For example, the largest single RTT sample of one Reno trial at 1 BDP is 123 ms above RTT_min, six times the 20 ms prediction, while the p99 of the same trial is about 20.5 ms. Many of the largest 0.1 BDP samples fall in the last second of the run, when the connection is being closed. An earlier version of this analysis used the single-sample maximum, which gave peaks well above `B / C` and error bars that extended below zero; both were artifacts of a handful of stray samples, not of the queue. Note that `ss` reports a smoothed RTT, which would lower peaks rather than raise them, so smoothing cannot explain an overshoot.

### Link Utilization

![link utilization versus buffer size](plots/e2/utilization_vs_buffer.png)

The low utilization of Reno and CUBIC at 0.1 BDP follows directly from the window dynamics. The buffer holds only 8 packets, so the window peaks at about BDP + B ≈ 91 packets. Reno halves it to about 45, far below the 83 packets needed to fill the pipe, and the link idles until the window climbs back. A simple linear-ramp estimate gives roughly 81% utilization, or about 78% after scaling by the roughly 95.5% efficiency that a full link achieves here (47.7 of 50 Mbps); we measured 76%. CUBIC backs off to only 70% (about 64 packets), so its window spends less time below the BDP; the same estimate gives about 88%, and we measured 84%. This is why CUBIC does better than Reno at shallow buffers. Both estimates are slightly optimistic because they assume a perfectly linear ramp and ignore the time spent in loss recovery.

Increasing the buffer to 1 BDP raised utilization to about 93–96% for all algorithms: with B = BDP, halving the window leaves it at exactly one BDP, so the link never idles. Going from 1 BDP to 4 BDP gave no further improvement. The larger buffer mainly increased queueing delay, from about 11 ms to 58 ms for Reno.

BBR's shallow-buffer result also has a cost. At 0.1 BDP it averaged about 9,123 retransmissions, while Reno and CUBIC averaged about 121 and 163. At 4 BDP, BBR averaged zero retransmissions. BBR's high shallow-buffer utilization is therefore achieved by sending more than the tiny queue can absorb and tolerating the resulting loss, not for free. This is a consequence of BBR not treating loss as a congestion signal, and it foreshadows E4, where BBR competes against loss-based flows.

Overall, E2 demonstrates the trade-off between utilization and delay. A larger buffer can help loss-based algorithms maintain high utilization, but an excessively large buffer creates significant queueing delay. BBR provides a better delay-throughput trade-off at 1 and 4 BDP, at the price of heavy retransmissions when the buffer is very shallow.

## Running E3–E5

`run_experiments.py` builds the dumbbell from `dumbbell.py` for each configuration, measures RTT_min with an empty-queue ping, and runs `iperf3` (0.5 s intervals, JSON) together with the same `ss` sampler used for E1/E2. Run it on the Mininet VM:

```bash
sudo python3 run_experiments.py --dry-run   # print the plan and time estimate
sudo python3 run_experiments.py             # all of E3, E4, E5 (5 trials, 60 s each)
python3 analyze_e3.py && python3 analyze_e4.py && python3 analyze_e5.py
```

Default configurations (all at C = 50 Mbps, snd0 one-way delay 10 ms):

| Experiment | Flows | Varied parameter | Output |
|---|---|---|---|
| E3 | snd0 and snd1, same algorithm (Reno, CUBIC, BBR) | snd1 one-way delay `--delay1` 20, 40 ms; B = 1 BDP | `data/e3/e3_d{delay1}_{algo}_t{t}_snd{0,1}.*` |
| E4 | snd0 = BBR, snd1 = CUBIC, same RTT | `--buf` 0.1, 1, 4 BDP | `data/e4/e4_b{buf}_{algo}_t{t}_snd{0,1}.*` |
| E5 | snd0 only (Reno, CUBIC, BBR) | `--loss` 0.01, 0.1, 1 % on s1→s2; B = 1 BDP | `data/e5/e5_l{loss}_{algo}_t{t}.*` |

Each configuration also saves `*_ping_snd*.txt` and `*_tc_qdisc.txt` next to its data. Finished trials are skipped, so an interrupted run can be restarted with the same command.

The raw `*_ss.txt` logs for E3–E5 are kept locally because they are too large for GitHub. The analysis scripts read them for RTT, MSS, and retransmission statistics. The committed tables (`plots/e3/e3.md`, `plots/e4/e4.md`, and `plots/e5/e5.md`) and plots were generated from the complete local dataset. A fresh clone can reproduce the throughput numbers from the committed `iperf3` JSON files, but it cannot reproduce the full E3–E5 analysis or the RTT/MSS columns unless the local raw `*_ss.txt` logs are also available.

Therefore, run the three analysis commands above from the original experiment directory containing the raw E3–E5 `*_ss.txt` files. The GitHub repository contains the final JSON data, analysis tables, plots, and code, while the large raw sampler logs are retained locally.

The RTT_min values used below (20 ms for snd0, and 40 or 80 ms for snd1 in E3) are the configured values. They agree with the lowest `ss` RTT in E1/E2 (20.02 ms); the 10 ms validation ping was too noisy to confirm them (see Validation). The empty-queue pings saved for E3–E5 show higher and more variable RTTs (minimums of 22–31 ms for snd0), so those pings probably did not run on a fully idle path. The steady-state `ss` RTTs agree with the configured values: for example, a single BBR flow, which keeps almost no queue, averaged 22.6–23.7 ms in E5.

## E3. Two Flows with Different RTTs

For E3, two flows with the same algorithm shared the bottleneck: snd0 had a 10 ms one-way delay (RTT_min = 20 ms) and snd1 had a one-way delay of 20 or 40 ms (RTT_min = 40 or 80 ms). The bottleneck was 50 Mbps with a 1-BDP buffer (83 packets, sized for snd0's RTT). Both flows started at the same time and ran for 60 s, with five trials per configuration. Throughput is the steady-state average after the first 5 s. RTT0 and RTT1 are the average `ss` RTTs after 5 s, so they include queueing delay.

![E3 throughput ratio versus RTT ratio](plots/e3/e3_ratio.png)

| Algorithm | --delay1 | x0 (Mbps) | x1 (Mbps) | RTT0 (ms) | RTT1 (ms) | x0/x1 | RTT1/RTT0 | (RTT1/RTT0)² | Jain J |
|---|---|---|---|---|---|---|---|---|---|
| Reno | 20 ms | 27.0 ± 1.3 | 20.2 ± 1.5 | 31.2 ± 0.2 | 51.3 ± 0.1 | 1.35 ± 0.16 | 1.64 ± 0.01 | 2.70 ± 0.02 | 0.977 ± 0.014 |
| CUBIC | 20 ms | 23.6 ± 2.2 | 23.9 ± 2.4 | 37.0 ± 1.2 | 57.6 ± 0.7 | 1.01 ± 0.19 | 1.56 ± 0.05 | 2.43 ± 0.16 | 0.993 ± 0.005 |
| BBR | 20 ms | 24.8 ± 0.3 | 22.1 ± 0.4 | 39.1 ± 0.0 | 59.2 ± 0.0 | 1.12 ± 0.03 | 1.52 ± 0.00 | 2.30 ± 0.01 | 0.997 ± 0.002 |
| Reno | 40 ms | 33.8 ± 1.9 | 14.1 ± 1.7 | 33.5 ± 2.3 | 93.6 ± 2.3 | 2.45 ± 0.43 | 2.80 ± 0.13 | 7.84 ± 0.72 | 0.853 ± 0.044 |
| CUBIC | 40 ms | 27.7 ± 1.2 | 20.3 ± 1.3 | 36.8 ± 1.3 | 97.2 ± 0.7 | 1.37 ± 0.16 | 2.64 ± 0.08 | 6.99 ± 0.45 | 0.975 ± 0.018 |
| BBR | 40 ms | 24.3 ± 0.8 | 22.7 ± 0.8 | 39.0 ± 0.1 | 99.0 ± 0.0 | 1.07 ± 0.08 | 2.54 ± 0.01 | 6.45 ± 0.03 | 0.998 ± 0.003 |

_Mean ± sample standard deviation over five trials._

The measured RTT ratios (about 1.5–1.6 and 2.5–2.8) are smaller than the propagation ratios (2 and 4) because both flows wait in the same queue. The shared queueing delay is added to both RTTs. For example, Reno's RTT0 of 31.2 ms is about 20 ms of propagation plus about 11 ms of queueing, which matches Reno's mean queueing delay at 1 BDP in E2 (10.7 ms). RTT1 = 51.3 ms is about 40 + 11 ms. We compare the throughput ratio with the measured RTT ratio because that is the RTT each flow actually experiences.

![E3 per-flow throughput](plots/e3/e3_throughput.png)

**Reno** shows clear RTT unfairness: the short-RTT flow received 1.35× and 2.45× the throughput of the long-RTT flow. Reno adds one packet per RTT, so the flow with the shorter RTT grows its window faster and recovers sooner after each loss. Its ratios fall close to, and slightly below, the simple `x0/x1 = RTT1/RTT0` line (1.64 and 2.80), and far below the `(RTT1/RTT0)²` prediction (2.70 and 7.84). The squared model assumes that both flows always lose packets in the same drop-tail overflow event. Our data suggest that losses were not fully synchronized, so the result is closer to the linear model, where both flows see about the same loss rate and `x ∝ 1/(RTT·√p)`. Fairness drops from J = 0.977 to 0.853 as the RTT gap grows.

**CUBIC** is much fairer. The ratio was 1.01 at `--delay1 20ms` and 1.37 at 40 ms, both well below Reno. This is expected because CUBIC's window growth `W(t) = C(t − K)³ + W_max` depends on the time since the last loss rather than on the number of RTTs, so a long-RTT flow is not penalized as much. CUBIC still favors the short flow somewhat at the larger RTT gap. One likely reason is the TCP-friendly (Reno-like) region seen in E1, which is RTT-dependent. Slow start and loss recovery are also driven by ACKs, so they still depend on RTT.

**BBR** was the fairest: x0/x1 was 1.12 and 1.07, and J ≈ 0.997–0.998 at both settings. BBR paces at its bottleneck-bandwidth estimate rather than growing a window once per RTT, so RTT has little effect on its share. Two BBR flows did build a standing queue, though: RTT0 was about 39 ms, or roughly 19 ms of queueing, compared with about 3 ms for a single BBR flow in E1. Each flow is allowed about 2 × its estimated BDP in flight, and together the two flows hold more than the pipe can carry. BBR has been reported to favor long-RTT flows in some deep-buffer settings because of this in-flight cap. With a 1-BDP buffer we did not see that effect; the short flow kept a small advantage.

![E3 Jain's index over time](plots/e3/e3_jain_time.png)

The sliding 5 s Jain's index shows the same ordering over time. BBR converges to J ≈ 1 within about 10–15 s at both settings. CUBIC converges more slowly, taking about 30 s at `--delay1 40ms`. Reno at 40 ms never converges: its index stays around 0.8–0.9 and varies widely between trials.

## E4. BBR vs CUBIC

For E4, one BBR flow (snd0) and one CUBIC flow (snd1) with the same RTT_min (20 ms) shared the 50 Mbps bottleneck. We varied the buffer over 0.1, 1, and 4 BDP (8, 83, and 333 packets), with five 60 s trials each.

![E4 throughput share](plots/e4/e4_share.png)

| --buf | BBR x (Mbps) | CUBIC x (Mbps) | BBR share | CUBIC share | Jain J | BBR avg RTT (ms) | BBR retx | CUBIC retx |
|---|---|---|---|---|---|---|---|---|
| 0.1 | 44.8 ± 0.1 | 1.4 ± 0.0 | 0.97 ± 0.00 | 0.03 ± 0.00 | 0.532 ± 0.001 | 21.3 ± 0.1 | 8348 ± 185 | 668 ± 14 |
| 1 | 42.3 ± 0.1 | 4.4 ± 0.3 | 0.91 ± 0.01 | 0.09 ± 0.01 | 0.602 ± 0.007 | 35.7 ± 0.2 | 1754 ± 179 | 305 ± 36 |
| 4 | 18.4 ± 0.5 | 29.8 ± 0.5 | 0.38 ± 0.01 | 0.62 ± 0.01 | 0.947 ± 0.009 | 74.8 ± 0.7 | 150 ± 21 | 173 ± 34 |

_Mean ± sample standard deviation over five trials._

The buffer size reverses which flow wins. With shallow buffers, BBR takes almost all the bandwidth: 97% of the throughput at 0.1 BDP and 91% at 1 BDP. With a 4-BDP buffer, CUBIC gets 62% and BBR drops to 38%.

**Shallow buffers (0.1 and 1 BDP).** BBR does not treat packet loss as a congestion signal. It keeps pacing at its bandwidth estimate even while the small queue overflows, which is why it retransmitted about 8,300 packets per run at 0.1 BDP (the same behavior as the single-flow BBR runs in E2). CUBIC does treat every loss as congestion. The overflows that BBR causes keep forcing CUBIC to back off, so CUBIC never builds a window large enough to claim its share: it got only 1.4 Mbps at 0.1 BDP and 4.4 Mbps at 1 BDP. Jain's index of 0.53 at 0.1 BDP is close to the worst possible value for two flows (0.5).

**Deep buffer (4 BDP).** CUBIC now has room to grow its window into the large queue before it sees a loss, so it fills the buffer. BBR cannot match this because its in-flight data is capped at about 2 × its estimated BDP, and that estimate uses RTprop, the *minimum* RTT (about 20 ms). The queue that CUBIC builds therefore does not raise BBR's cap, but it does hold CUBIC's packets. BBR's average RTT of 74.8 ms shows that BBR is also stuck behind about 55 ms of queueing created by CUBIC, which is the E2 bufferbloat result again. With fewer losses, retransmissions for both flows drop to about 150–170 per run.

![E4 Jain's index](plots/e4/e4_jain.png)

![E4 Jain's index over time](plots/e4/e4_jain_time.png)

Over time, the 0.1- and 1-BDP runs stay flat at J ≈ 0.53 and 0.60, so BBR's dominance is steady rather than a startup transient. The 4-BDP runs swing between about 0.75 and 1.0. The share moves back and forth between the two flows instead of settling, which fits BBR's periodic probing (ProbeBW gain cycles and ProbeRTT) interacting with CUBIC's fill-and-drain cycle. We did not instrument BBR's state machine, so we have not confirmed which phase causes each swing.

In short, neither algorithm is fair to the other across buffer sizes. BBR is overly aggressive when buffers are at or below 1 BDP, and CUBIC wins when buffers are deep.

## E5. Random Loss

For E5, a single flow ran over the 50 Mbps bottleneck (RTT_min = 20 ms, B = 1 BDP), with random loss of 0.01%, 0.1%, and 1% added to the data direction (s1 → s2). Each algorithm ran five 60 s trials per loss rate.

Alisha's Mininet VM could not boot reliably on her Apple Silicon M2 Mac.
Because the E3–E5 experiments had to be completed on the shared VM and the
project deadline limited the available runtime, only three E5 loss rates were
completed: 0.01%, 0.1%, and 1%. The required 0.5% and 2% loss-rate experiments
are documented as limitations.

We compare against the Mathis model for Reno, `x = (MSS / RTT) · √(3 / (2p))`, capped at C = 50 Mbps. Each trial's prediction uses that trial's own MSS (1448 B) and average `ss` RTT.

![E5 throughput versus random loss](plots/e5/e5_throughput_vs_loss.png)

| --loss (%) | p | Algorithm | Throughput (Mbps) | Avg RTT (ms) | Mathis (Mbps, capped) | Measured / Mathis | Retransmits |
|---|---|---|---|---|---|---|---|
| 0.01 | 0.0001 | Reno | 45.5 ± 0.9 | 27.5 ± 0.9 | 49.8 ± 0.5 | 0.91 | 212 ± 2 |
| 0.01 | 0.0001 | CUBIC | 47.0 ± 0.2 | 27.4 ± 1.8 | 49.3 ± 1.0 | 0.95 | 47 ± 16 |
| 0.01 | 0.0001 | BBR | 46.7 ± 0.1 | 23.7 ± 0.0 | 50.0 ± 0.0 | 0.93 | 246 ± 10 |
| 0.1 | 0.001 | Reno | 17.5 ± 1.5 | 28.0 ± 0.6 | 16.0 ± 0.3 | 1.09 | 187 ± 89 |
| 0.1 | 0.001 | CUBIC | 12.1 ± 1.3 | 30.6 ± 5.9 | 15.1 ± 2.8 | 0.80 | 69 ± 5 |
| 0.1 | 0.001 | BBR | 46.9 ± 0.1 | 23.6 ± 0.0 | 19.0 ± 0.0 | 2.47 | 472 ± 59 |
| 1 | 0.01 | Reno | 3.5 ± 0.5 | 31.0 ± 7.5 | 4.7 ± 0.9 | 0.74 | 229 ± 71 |
| 1 | 0.01 | CUBIC | 3.8 ± 0.2 | 26.9 ± 4.2 | 5.4 ± 0.7 | 0.70 | 197 ± 10 |
| 1 | 0.01 | BBR | 46.6 ± 0.1 | 22.6 ± 0.1 | 6.3 ± 0.0 | 7.42 | 2657 ± 109 |

_Mean ± sample standard deviation over five trials. Mathis is a model of Reno, so the Reno rows are the main comparison._

**Reno vs the Mathis model.** Reno follows the `1/√p` trend: throughput falls from 45.5 to 17.5 to 3.5 Mbps as p increases 100×. Measured/Mathis is 0.91, 1.09, and 0.74.

- At p = 0.0001, the uncapped model predicts more than the link can carry, so Reno is link-limited and the comparison mostly reflects the cap.
- At p = 0.001, the model is within about 10% of the measurement.
- At p = 0.01, Reno falls 26% below the model. Mathis assumes every loss is repaired by fast retransmit. At 1% loss the window is only a handful of packets, so a lost packet is more likely to leave too few duplicate ACKs and trigger a retransmission timeout, which the model ignores. This is a likely explanation, but we did not count timeouts separately.

**CUBIC** is close to Reno at the lowest and highest loss rates. Unexpectedly, it is noticeably lower at p = 0.001 (12.1 vs 17.5 Mbps). In theory, CUBIC's TCP-friendly mode is designed to give at least Reno's throughput in this regime, so the simple model does not explain the gap. The large RTT variation in those runs (± 5.9 ms) suggests that the trials were not uniform. We would need more trials or kernel-level instrumentation to explain this result.

**BBR** was essentially unaffected by random loss: 46.6–46.9 Mbps at every loss rate, which is 2.5× the Mathis value at p = 0.001 and 7.4× at p = 0.01. BBR sets its sending rate from measured delivery rate and minimum RTT, not from loss events. Random loss of p reduces the delivery rate by only about a fraction p, so BBR's bandwidth estimate stays near C. Loss-based algorithms instead cut the window on every loss, even when the loss has nothing to do with congestion.

The retransmission counts confirm this. Over a 60 s run at about 46.7 Mbps, BBR sends about 240,000 packets, so random loss alone accounts for about 24, 240, and 2,400 retransmissions at the three loss rates. The measured counts (246, 472, and 2,657) are each about 220–250 above these values. That constant excess is consistent with the queue overflow during BBR's startup phase, which happens regardless of p. Reno shows a similar baseline at p = 0.0001: about 212 retransmissions against about 24 expected from random loss, most likely from slow-start overshoot (E1 shows Reno's slow start reaching about 334 packets, against BDP + B = 166).

E5 shows the main practical advantage of a model-based algorithm. On a path with non-congestion loss (for example, wireless links), BBR keeps the link nearly full, while Reno and CUBIC lose most of their throughput once p reaches 0.1%.

## E6. Effect of Propagation RTT on Congestion-Control Dynamics

### Question and hypothesis

At fixed capacity `C = 50 Mbps` and buffer size `B = 1 BDP`, how does increasing the propagation RTT change the recovery dynamics of Reno, CUBIC, and BBR? We tested five claims:

1. **Reno's sawtooth period grows like `BDP × average RTT`**, i.e. roughly quadratically in `RTT_min`. Reno adds one packet per RTT and has to climb back about one BDP after every halving, and both the BDP and the time per step grow with the RTT.
2. **CUBIC's period grows more slowly**, because its window growth is a function of elapsed time rather than of the RTT. Linux CUBIC uses the faster of its cubic curve and its Reno-like (TCP-friendly) curve. At small RTT the TCP-friendly curve should dominate, so CUBIC should behave like Reno (slightly slower); at large RTT the cubic curve should dominate, so CUBIC's period should fall below Reno's. The two curves should therefore cross.
3. **Utilization of Reno and CUBIC stays roughly constant**, because with `B = 1 BDP` halving the window leaves about one BDP in flight at every RTT.
4. **Peak (p99) queueing delay of Reno and CUBIC tracks `B/C = RTT_min`**, while BBR stays below it.
5. **BBR's ProbeRTT cycle (about every 10 s) does not depend on the RTT.**

### Experimental setup

We kept the bottleneck at 50 Mbps and used a 1-BDP buffer. We varied the configured one-way `netem` delay over 5, 10, 20, and 40 ms, giving measured minimum RTTs of 10.029, 20.023, 40.078, and 80.021 ms, i.e. BDPs of about 42, 83, 167, and 333 packets. The 10-ms-delay condition reuses the five 1-BDP E1 trials. For the other three delays, Reno, CUBIC, and BBR were each run for five trials. At 40 ms one-way delay Reno ran for 120 s because a 60 s run contains too few sawtooth cycles at an 80 ms RTT; every other trial ran for 60 s. Four trials were excluded because the virtual machine was paused during them (see *Limitations*), so some rows use fewer than five trials; the `Trials` column of `e6_summary.md` gives the number used.

Throughput and RTT statistics exclude the first 5 seconds and the final 1 second. A sawtooth event is a cwnd drop of more than 20% within three samples. One loss event spans several samples, so events closer than `10 × RTT_min` (0.1, 0.2, 0.4, and 0.8 s) are merged, and the last second of each trial is ignored because the kernel resets cwnd when the flow ends. The merge gap has to scale with the RTT: at `RTT_min = 10 ms` the period is only about 0.65 s, so a fixed gap of 1 s would swallow every second cycle and report twice the true period.

The validation ping files and queue configuration are in `data/validation/`. For the 5, 20, and 40 ms delay settings, RTT_min is the minimum of the saved validation ping (10.029, 40.078, and 80.021 ms); the replies after the first stayed within 0.1 ms of that minimum, so these pings are clean. The 10 ms setting reuses E1, which has no clean ping (see Validation), so its RTT_min (20.023 ms) is the lowest `ss` RTT in the E1 files. The first reply of each ping is larger (for example 81.7 ms at the 40-ms RTT setting) because it also waits for ARP resolution. The `tc` output confirms that the buffer scales with the BDP (for example `limit 166` at the 40-ms RTT setting).

To reproduce the analysis and plots:

```bash
python3 analyze_e6.py
```

### Model predictions

With `B = 1 BDP` the window peaks at `W_max = BDP + B ≈ 2 BDP`.

* **Reno:** the climb from BDP back to 2 BDP takes BDP RTTs. The RTT rises during the climb as the queue fills, and in E1 the mean RTT was about `1.5 × RTT_min`, so `period ≈ BDP × 1.5 × RTT_min`.
* **CUBIC:** the period is the shorter of the cubic return time `K = cbrt(W_max (1 − β) / C_c)` (β = 0.7, C_c = 0.4, independent of the RTT) and the TCP-friendly recovery time, which adds `3(1 − β)/(1 + β) ≈ 0.53` packets per RTT and has to recover `(1 − β) W_max` packets at the measured mean RTT.

### Sawtooth period

![Reno and CUBIC sawtooth period versus RTT](plots/e6/sawtooth_period_vs_rtt.png)

| RTT_min | Reno measured | Reno model | CUBIC measured | CUBIC model (dominant law) |
|---:|---:|---:|---:|---:|
| 10.0 ms | 0.66 ± 0.00 s | 0.63 s | 0.84 ± 0.00 s | 0.79 s (TCP-friendly) |
| 20.0 ms | 2.60 ± 0.00 s | 2.51 s | 3.44 ± 0.01 s | 3.31 s (TCP-friendly) |
| 40.1 ms | 9.75 ± 0.92 s | 10.04 s | 7.37 ± 0.00 s (3 trials) | 6.30 s (cubic) |
| 80.0 ms | 40.24 ± 1.97 s | 40.02 s | no complete cycle in 60 s | 7.94 s (cubic) |

Values are means ± standard deviations of the per-trial median period.

**Reno** follows the model closely. Each doubling of the RTT multiplies the period by about 4 (0.66 → 2.60 → 9.75 → 40.2 s), which is the quadratic growth predicted by `BDP × RTT`, and the measured values are within 5% of the model at every RTT. The 80-ms point is based on only one or two complete cycles per trial even with the 120 s runs, so it shows the trend more reliably than it fixes the exact value.

**CUBIC** shows the predicted change of regime. At 10 and 20 ms RTT its period is slightly longer than Reno's (0.84 vs 0.66 s and 3.44 vs 2.60 s), and the TCP-friendly estimate explains it: Linux CUBIC's Reno-like curve adds only 0.53 packets per RTT compared with Reno's 1, and the cubic curve itself would be much slower (K = 4.0 and 5.0 s). At 40 ms RTT CUBIC's period (7.37 s) is shorter than Reno's (9.75 s), because there the cubic curve is faster than the TCP-friendly one. The crossover therefore lies between 20 and 40 ms RTT, as predicted. The measured CUBIC period at 40 ms RTT is about 17% longer than the 6.3 s model value, and we did not isolate why; the model ignores effects such as slow-start exit and fast convergence in Linux CUBIC. The prediction that CUBIC stays near 8 s at 80 ms RTT, while Reno needs 40 s, could not be tested (see *Limitations*).

![Reno cwnd at different RTTs](plots/e6/reno_cwnd_by_rtt.png)

### Throughput, utilization, and queueing delay

![Throughput versus RTT](plots/e6/throughput_vs_rtt.png)

![Utilization versus RTT](plots/e6/utilization_vs_rtt.png)

Throughput stayed close to the 50 Mbps bottleneck for Reno and CUBIC: 47.55–47.82 Mbps, or 95.1–95.6% utilization, at every RTT setting. BBR was slightly lower at 46.48–46.92 Mbps, or 93.0–93.8% utilization; the roughly 2% gap is consistent with the ProbeRTT dips analysed in E1. With a 1-BDP buffer, changing the propagation RTT therefore changed the recovery time much more than the long-run utilization, which supports claim 3: halving cwnd leaves the pipe full at every RTT, so the link does not idle.

![p99 queueing delay versus RTT](plots/e6/queueing_delay_vs_rtt.png)

For Reno and CUBIC, p99 queueing delay tracked the prediction `B/C = RTT_min` to within about 1 ms: 9.9 and 9.8 ms at 10 ms RTT, 20.4 and 19.9 ms at 20 ms, 39.5 and 39.8 ms at 40 ms, and 79.7 and 81.1 ms at 80 ms. BBR stayed below this line because it does not fill the buffer: its p99 queueing delay was 5.6, 11.1, 12.1, and 21.7 ms. This reproduces the E2 observation at another operating point.

### BBR ProbeRTT behavior

![BBR ProbeRTT period versus RTT](plots/e6/bbr_probe_rtt_period_vs_rtt.png)

BBR did not produce a Reno-style sawtooth. Its measured ProbeRTT period was 10.2, 10.3, 10.5, and 11.7 s as the RTT increased from 10 to 80 ms, while Reno's period grew by a factor of 60 over the same range. This supports claim 5: BBR's periodic behavior is controlled by its ProbeRTT timer (about 10 s) rather than by the propagation RTT. The small increase at 80 ms RTT is based on 60 s runs that contain only about five dips per trial, so we cannot tell whether it is a real effect or noise.

### Limitations

* **Four trials were excluded because the VM was apparently suspended during the run.** The `ss` sampler files show timestamp jumps although iperf3 reports a 60 s flow, which we interpret as the VM being paused (we did not record why): BBR at 10 ms RTT, trial 3 (435.6 s jump at t = 40 s); BBR at 40 ms RTT, trial 1 (58.1 s at t = 16 s); CUBIC at 40 ms RTT, trial 3 (15.3 s at t = 59 s) and trial 5 (86.6 s at t = 38 s). A paused VM also pauses the emulated delays and queues, so we do not trust these runs as measurements of the algorithm. We did not re-run them. They are excluded from every E6 statistic (the list is `EXCLUDED_TRIALS` in `analyze_e6.py`, and the raw files stay in `data/e6/`), so BBR at 10 and 40 ms RTT uses four trials and CUBIC at 40 ms RTT uses only three. The CUBIC period at 40 ms RTT is therefore the least precise measured value (the three trials agree closely, but three trials is below the five we used elsewhere).
* **CUBIC at 80 ms RTT was not characterized.** Those runs lasted 60 s, and in that time CUBIC never completed a cycle: its window was still climbing (about 565 packets at 30 s and 560–610 at 55 s, against a peak of about 700 packets when the buffer fills), and only one trial shows a real back-off, at 49 s. The first cycle starts from the slow-start exit rather than from a halving, so it says nothing about the steady-state period either. The crossover claim is therefore tested only up to 40 ms RTT, and the 80-ms CUBIC period is missing from the table. Re-running CUBIC at 80 ms RTT for 120 s would close this gap.
* **Few cycles at long RTT.** Reno at 80 ms RTT has one or two complete cycles per trial, and BBR at 80 ms RTT has about five ProbeRTT dips, so the standard deviations there describe the trial-to-trial spread of very few events.
* **One outlier trial.** Reno at 40 ms RTT, trial 1, has a median period of 8.1 s against about 10.2 s in the other four trials, and it also had more retransmissions (612 vs about 350) and lower throughput (46.33 vs 47.85 Mbps). We kept it in the statistics, which explains the larger standard deviations in that row (9.75 ± 0.92 s; 47.55 ± 0.68 Mbps), and we did not find the cause. The example cwnd figure uses trial 2 for this reason.
* **The 10 ms RTT point is E1.** It reuses the E1 files, which have no separate ping record; its RTT_min (20.023 ms) is the lowest `ss` RTT in those files.
* **Single emulated environment.** All data comes from one VM, and the VM-suspension problem above shows that emulation artifacts can corrupt individual trials; the checks we ran (timestamp gaps, per-trial agreement) cannot rule out smaller timing effects.

### E6 conclusion

The experiment supports the main claim. Reno's sawtooth period grew by a factor of about 4 for every doubling of the RTT, from 0.66 s to 40.2 s, and matched `BDP × 1.5 × RTT_min` within 5%, while utilization stayed near 95% because the buffer scaled with the BDP. CUBIC changed regime as predicted: slightly slower than Reno at 10–20 ms RTT, where its TCP-friendly curve dominates, and faster than Reno at 40 ms RTT, where the cubic curve dominates; the 80-ms CUBIC point could not be measured with 60 s runs. Peak queueing delay of the loss-based algorithms followed `B/C = RTT_min`, BBR stayed below it, and BBR's ProbeRTT cycle stayed near 10 s at every RTT. The full per-trial summary is in `e6_summary.md`.
