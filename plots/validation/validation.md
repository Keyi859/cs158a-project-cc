| Check | Expected | Measured |
|---|---|---|
| tc qdisc on s1-eth1 | htb + netem limit 83 | htb + netem limit 83 |
| ping RTT (replies 2-10) | ~20 ms, tight | min 25.00 / avg 36.96 / max 61.40 / std 13.49 ms |
| ping RTT (reply 1, incl. ARP) | slightly higher | 55.70 ms |
| iperf3 CUBIC receiver throughput | 47-48 Mbps (header-overhead ceiling 47.8) | 46.9 Mbps |
