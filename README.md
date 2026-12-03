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
