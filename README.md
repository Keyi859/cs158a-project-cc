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

### Joint Responsibilities

- Test the complete project and review it before submission

## E1. Single Flow: cwnd(t)

For E1, we ran one TCP flow at a time using Reno, CUBIC, and BBR. Each algorithm was tested with five trials using a 50 Mbps bottleneck, a measured minimum RTT of 20.1 ms, and a buffer size of 1 BDP (83 packets). The raw data was collected from the `iperf3` JSON logs and the TCP state samples from `ss`.

To regenerate the E1 plots and statistics from the repository root:

```bash
python3 analyze_e1.py
```

The minimum RTT was measured with the empty-queue ping validation rather than assumed from the configured delay (see `data/validation/`). For throughput, we discard the first 5 seconds and average the remaining per-interval `iperf3` rates, as required by the handout. The sampler keeps the recorded timestamps; samples arrive about every 20 ms rather than exactly every 10 ms, which is still far finer than the shortest cwnd cycle we observe (about 2.6 s).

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

For E2, we tested buffer sizes of 0.1 BDP, 1 BDP, and 4 BDP (8, 83, and 333 packets). We used a 50 Mbps bottleneck and a measured minimum RTT of 20.1 ms. Reno, CUBIC, and BBR were tested with five trials for each buffer size. The five trials from E1 were reused for the 1 BDP configuration.

To regenerate the E2 plots, pass the RTT measured by the validation ping (not a guessed value):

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

## E3. Two Flows with Different RTTs

_TODO (Alisha): results pending. Insert `plots/e3/e3_ratio.png`, `e3_throughput.png`, `e3_jain_time.png` and the table from `plots/e3/e3.md`, then compare x0/x1 with RTT1/RTT0 and (RTT1/RTT0)²._

## E4. BBR vs CUBIC

_TODO (Alisha): results pending. Insert `plots/e4/e4_share.png`, `e4_jain.png`, `e4_jain_time.png` and the table from `plots/e4/e4.md`, then explain how the BBR share changes with buffer size._

## E5. Random Loss

_TODO (Alisha): results pending. Insert `plots/e5/e5_throughput_vs_loss.png` and the table from `plots/e5/e5.md`, then compare Reno with the Mathis prediction and explain why BBR is less sensitive to random loss._

## E6. Effect of Propagation RTT on Congestion-Control Dynamics

### Question and hypothesis

At fixed capacity `C = 50 Mbps` and buffer size `B = 1 BDP`, how does increasing the propagation RTT change the recovery dynamics of Reno, CUBIC, and BBR? Our main hypothesis was that Reno's sawtooth period grows approximately as `BDP × RTT`: increasing RTT increases both the number of packets in the BDP and the time required to add them back one packet per RTT. Therefore, Reno's recovery time should increase rapidly, approximately quadratically in `RTT_min`. CUBIC should be less directly tied to RTT because its window growth is based mainly on elapsed time. BBR should not show a Reno-style sawtooth; its ProbeRTT cycle should remain roughly independent of propagation RTT.

### Experimental setup

We kept the bottleneck at 50 Mbps and used a 1-BDP buffer. We varied the configured one-way `netem` delay over 5, 10, 20, and 40 ms, giving measured minimum RTTs of approximately 10.029, 20.1, 40.078, and 80.021 ms. The 10-ms-delay condition reuses the five 1-BDP E1 trials. For the other three delays, Reno, CUBIC, and BBR each used five trials. Reno at 40-ms one-way delay ran for 120 seconds because a 60-second run contains too few sawtooth cycles; the other trials ran for 60 seconds. Throughput and RTT statistics exclude the first 5 seconds and the final 1 second. Sawtooth events were detected as cwnd drops of more than 20% separated by at least 1 second.

The validation ping files and queue configuration are in `data/validation/`. The minimum RTTs were taken from the ping results rather than from the configured delay. The first ping at the 20-ms and 40-ms settings was a transient queueing outlier, but the minimum and subsequent steady-state pings were approximately 40.1 and 80.0 ms, respectively.

To reproduce the analysis and plots:

```bash
python3 analyze_e6.py
```

### Sawtooth period

![Reno and CUBIC sawtooth period versus RTT](plots/e6/sawtooth_period_vs_rtt.png)

Reno's measured median sawtooth period increased from 1.33 s at about 10 ms RTT to 2.60 s at 20 ms, 9.75 s at 40 ms, and 38.09 s at 80 ms. This is consistent with the predicted rapid growth: the approximate period is `BDP × average RTT`, and both factors increase with RTT. The 80-ms result has only a small number of cycles even with the longer Reno run, so it should be interpreted as evidence of the trend rather than as a precise estimate.

CUBIC measured 1.69, 3.44, and 6.81 s at approximately 10, 20, and 40 ms RTT. At approximately 80 ms RTT, four of five CUBIC trials did not contain enough detected drops for a reliable period estimate. Thus, the data support a weaker RTT dependence than Reno over the lower RTT settings, but do not justify a strong conclusion for the highest setting. In particular, the CUBIC result is not a clean test of the pure `W(t) = C(t-K)^3 + W_max` formula because Linux CUBIC can also enter its TCP-friendly region and because the run length limits the number of observable cycles.

![Reno cwnd at different RTTs](plots/e6/reno_cwnd_by_rtt.png)

### Throughput, utilization, and queueing delay

![Throughput versus RTT](plots/e6/throughput_vs_rtt.png)

![Utilization versus RTT](plots/e6/utilization_vs_rtt.png)

Throughput stayed close to the 50-Mbps bottleneck for Reno and CUBIC: approximately 47.55–47.82 Mbps, or 95.1–95.6% utilization, across the RTT settings. BBR was slightly lower at 46.48–46.92 Mbps, or 93.0–93.8% utilization. Thus, with a 1-BDP buffer, changing propagation RTT affected the recovery time much more than the long-run link utilization.

![p99 queueing delay versus RTT](plots/e6/queueing_delay_vs_rtt.png)

For Reno and CUBIC, p99 queueing delay tracked the prediction `B/C = RTT_min`: it was about 9.9 ms at 10 ms RTT, 20 ms at 20 ms RTT, 40 ms at 40 ms RTT, and 80–81 ms at 80 ms RTT. BBR stayed below this line because it did not fill the buffer: its p99 queueing delay ranged from 5.7 to 21.7 ms. This reproduces the E2 observation that BBR can maintain high utilization without creating the same standing queue as loss-based algorithms.

### BBR ProbeRTT behavior

![BBR ProbeRTT period versus RTT](plots/e6/bbr_probe_rtt_period_vs_rtt.png)

BBR did not produce a Reno-style sawtooth in the cwnd detector. Its measured ProbeRTT period was approximately 10.2, 10.3, 10.4, and 11.7 s as RTT increased. The small increase at the highest RTT is within the variation of the finite traces; overall, the period is much less sensitive to RTT than Reno's recovery cycle. This supports the hypothesis that BBR's periodic behavior is controlled primarily by its ProbeRTT mechanism rather than by the propagation RTT.

### E6 conclusion

The experiment supports the main claim: increasing RTT makes Reno's loss-recovery sawtooth much slower, while utilization remains near the bottleneck rate when the buffer is 1 BDP. CUBIC also changes with RTT, but its lower-RTT periods grow less sharply and its 80-ms runs do not provide enough cycles for a reliable estimate. BBR avoids the loss-based sawtooth and maintains an approximately 10–12-second ProbeRTT cycle. The full per-trial summary is in `e6_summary.md`.
