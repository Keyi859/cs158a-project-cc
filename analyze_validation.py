#!/usr/bin/env python3
# Summary of the validation run (files in data/validation/).
# Checks the 3 things from the handout:
#   - tc on s1-eth1 has htb and netem limit 83
#   - ping RTTs are all about the same (~20ms) after the first one
#   - iperf3 receiver is around 47-48 Mbps
# run: python3 analyze_validation.py

import re

import numpy as np

from ccparse import data_path, write_markdown

C_MBPS = 50
MSS, MTU, ETH_OVERHEAD = 1448, 1500, 14   # tcp payload, ip packet, ethernet header


def read(name):
    with open(data_path('validation', name)) as f:
        return f.read()


def main():
    tc = read('tc_s1-eth1.txt')
    has_htb = 'qdisc htb' in tc
    limit = re.search(r'netem.*?limit (\d+)', tc, re.S)
    limit = int(limit.group(1)) if limit else None

    ping = read('ping_snd0.txt')
    rtts = [float(x) for x in re.findall(r'time=([\d.]+) ms', ping)]
    steady = np.array(rtts[1:])   # skip the first one, it includes ARP

    iperf = read('iperf3_cubic_30s.txt')
    rcv = re.search(r'([\d.]+) Mbits/sec\s+receiver', iperf)
    rcv_mbps = float(rcv.group(1)) if rcv else float('nan')

    # max goodput we can expect: 1448 bytes of data per 1500 byte packet
    # (20 ip + 32 tcp header w/ timestamps), and htb counts the 14 byte
    # ethernet header too
    ceiling = C_MBPS * MSS / (MTU + ETH_OVERHEAD)

    md = ['| Check | Expected | Measured |', '|---|---|---|',
          f'| tc qdisc on s1-eth1 | htb + netem limit 83 | '
          f'{"htb" if has_htb else "no htb"} + netem limit {limit} |',
          f'| ping RTT (replies 2-10) | ~20 ms, tight | '
          f'min {steady.min():.2f} / avg {steady.mean():.2f} / '
          f'max {steady.max():.2f} / std {steady.std():.2f} ms |',
          f'| ping RTT (reply 1, incl. ARP) | slightly higher | {rtts[0]:.2f} ms |',
          f'| iperf3 CUBIC receiver throughput | 47-48 Mbps '
          f'(header-overhead ceiling {ceiling:.1f}) | {rcv_mbps:.1f} Mbps |', '']
    write_markdown('validation', '\n'.join(md))


if __name__ == '__main__':
    main()
