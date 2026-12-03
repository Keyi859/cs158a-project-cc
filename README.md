# cs158a-project-cc
TCP Congestion Control Study: Reno vs CUBIC vs BBR
## E1. Single Flow: cwnd(t)

For E1, we ran one TCP flow at a time using Reno, CUBIC, and BBR. Each algorithm was tested with five trials using a 50 Mbps bottleneck, a 20 ms minimum RTT, and a buffer size of 1 BDP. The raw data was collected from the `iperf3` JSON logs and the TCP state samples from `ss`.

### Congestion Window Behavior

![cwnd comparison](plots/e1/cwnd_t1_comparison.png)

Reno shows the expected AIMD sawtooth pattern. Its congestion window increases approximately linearly and then drops sharply after a loss event. In our sample, Reno's congestion window repeatedly grows from roughly 80 packets to about 165 packets before dropping again.

CUBIC shows a smoother and more curved growth pattern than Reno. Its congestion window also increases and decreases after loss events, but the increase is not purely linear.

BBR behaves differently because it is model-based rather than loss-based. Its congestion window stays near approximately 180 packets for most of the experiment. The periodic drops are consistent with BBR's ProbeRTT behavior, where BBR temporarily reduces the amount of data in flight to measure the minimum RTT.

### Throughput Results

![throughput comparison](plots/e1/throughput_mean_errorbars.png)

| Algorithm | Mean throughput (Mbps) | Standard deviation (Mbps) |
|---|---:|---:|
| Reno | 47.88 | 0.34 |
| CUBIC | 47.90 | 0.03 |
| BBR | 47.02 | 0.37 |

All three algorithms achieved throughput close to the 50 Mbps bottleneck capacity. Reno and CUBIC had almost identical average throughput. BBR had a slightly lower average throughput, approximately 47.02 Mbps, because its model-based pacing and periodic ProbeRTT cycles sometimes leave part of the link temporarily unused.

The throughput differences are small because all three algorithms were able to keep the bottleneck mostly utilized. The main difference between the algorithms is therefore more visible in the shape of `cwnd(t)` than in the average throughput.
## E2. Varying the Buffer Size

For E2, we tested buffer sizes of 0.1 BDP, 1 BDP, and 4 BDP. We used a 50 Mbps bottleneck and a minimum RTT of 20 ms. Reno, CUBIC, and BBR were tested with five trials for each buffer size. The five trials from E1 were reused for the 1 BDP configuration.

### Throughput

![throughput versus buffer size](plots/e2/throughput_vs_buffer.png)

With a very small buffer of 0.1 BDP, the loss-based algorithms could not fully utilize the link. Reno achieved 37.77 Mbps and CUBIC achieved 41.42 Mbps. BBR achieved the highest throughput at 46.74 Mbps because its model-based pacing kept enough data in flight without depending on a large queue.

When the buffer increased to 1 BDP, Reno and CUBIC reached approximately 47.9 Mbps. With a 4 BDP buffer, their throughput increased only slightly. This shows that increasing the buffer beyond 1 BDP provides little throughput benefit in this experiment.

| Buffer size | Algorithm | Mean throughput (Mbps) | Utilization |
|---|---|---:|---:|
| 0.1 BDP | Reno | 37.77 | 75.54% |
| 0.1 BDP | CUBIC | 41.42 | 82.83% |
| 0.1 BDP | BBR | 46.74 | 93.47% |
| 1 BDP | Reno | 47.88 | 95.75% |
| 1 BDP | CUBIC | 47.90 | 95.79% |
| 1 BDP | BBR | 47.02 | 94.03% |
| 4 BDP | Reno | 48.46 | 96.93% |
| 4 BDP | CUBIC | 48.09 | 96.18% |
| 4 BDP | BBR | 47.17 | 94.34% |

### Queueing Delay

![queueing delay versus buffer size](plots/e2/queueing_delay_vs_buffer.png)

The buffer size has a much stronger effect on queueing delay than on throughput. Reno's queueing delay increased from approximately 0.50 ms with a 0.1 BDP buffer to 57.74 ms with a 4 BDP buffer. CUBIC showed an even larger increase, reaching 66.30 ms with a 4 BDP buffer.

This is bufferbloat: loss-based algorithms continue increasing their congestion windows until the queue becomes full. The additional packets wait in the bottleneck queue, increasing RTT without providing much additional throughput.

BBR maintained a much smaller queueing delay. Its delay was approximately 2.87 ms with a 4 BDP buffer. This is consistent with BBR's model-based design, which estimates the bottleneck bandwidth and propagation RTT instead of filling the queue until packet loss occurs.

| Buffer size | Reno queueing delay | CUBIC queueing delay | BBR queueing delay |
|---|---:|---:|---:|
| 0.1 BDP | 0.50 ms | 0.49 ms | 0.63 ms |
| 1 BDP | 10.76 ms | 15.13 ms | 3.26 ms |
| 4 BDP | 57.74 ms | 66.30 ms | 2.87 ms |

### Link Utilization

![link utilization versus buffer size](plots/e2/utilization_vs_buffer.png)

The 0.1 BDP buffer caused lower utilization for Reno and CUBIC because their congestion windows were reduced after losses and the small buffer could not absorb the traffic pattern. Increasing the buffer to 1 BDP raised utilization to approximately 94–96% for all algorithms.

Increasing the buffer from 1 BDP to 4 BDP produced only a small utilization improvement. Therefore, the larger buffer mainly increased queueing delay rather than significantly improving throughput.

Overall, E2 demonstrates the trade-off between utilization and delay. A larger buffer can help loss-based algorithms maintain high utilization, but an excessively large buffer creates significant queueing delay. BBR provides a better delay-throughput trade-off in the larger-buffer experiments.
