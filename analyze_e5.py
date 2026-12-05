#!/usr/bin/env python3
# E5 analysis - random loss
# For each loss rate and algorithm: throughput, avg rtt and mss from the ss
# file, and the Mathis prediction x = (MSS/RTT) * sqrt(3/(2p)) using each
# trial's own RTT, capped at C.
# makes plots/e5/e5_throughput_vs_loss.png and e5.md
# run: python3 analysis/analyze_e5.py  (add --bw if C isn't 50)

import argparse
import glob
import os
import re

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ccparse import (ALGO_COLOR, ALGO_LABEL, ALGO_MARKER, DATA_DIR, NEUTRAL,
                     data_path, fmt_pm, load_iperf, mean_rtt_ms, mean_std,
                     parse_ss, save, steady_state, trials, write_markdown)

ALGOS = ['reno', 'cubic', 'bbr']


def mathis_bps(mss_bytes, rtt_ms, p, cap_bps):
    # mathis model, capped at the link rate
    x = (mss_bytes * 8 / (rtt_ms / 1e3)) * np.sqrt(3 / (2 * p))
    return np.minimum(x, cap_bps)


def discover_losses():
    losses = set()
    for p in glob.glob(os.path.join(DATA_DIR, 'e5', 'e5_l*_t*.json')):
        m = re.match(r'e5_l([\d.]+)_\w+_t\d+\.json$', os.path.basename(p))
        if m:
            losses.add(m.group(1))
    return sorted(losses, key=float)


def analyze_trial(loss, algo, t, cap_bps):
    stem = f'e5_l{loss}_{algo}_t{t}'
    ip = load_iperf(data_path('e5', f'{stem}.json'))
    ss = parse_ss(data_path('e5', f'{stem}_ss.txt'))
    p = float(loss) / 100
    rtt = mean_rtt_ms(ss)
    mss = float(ss['mss'].median()) if 'mss' in ss else 1448.0
    return {'loss': loss, 'p': p, 'algo': algo, 't': t,
            'x_mbps': steady_state(ip) / 1e6, 'rtt_ms': rtt, 'mss': mss,
            'mathis_mbps': mathis_bps(mss, rtt, p, cap_bps) / 1e6,
            'mathis_uncapped_mbps': mathis_bps(mss, rtt, p, np.inf) / 1e6,
            'retx': ip['retransmits']}


def summarize(df):
    rows = []
    for (loss, algo), g in df.groupby(['loss', 'algo'], sort=False):
        row = {'loss': loss, 'p': g['p'].iloc[0], 'algo': algo, 'n': len(g)}
        for c in ['x_mbps', 'rtt_ms', 'mss', 'mathis_mbps',
                  'mathis_uncapped_mbps', 'retx']:
            row[c], row[c + '_sd'] = mean_std(g[c])
        rows.append(row)
    s = pd.DataFrame(rows)
    s['ratio_to_mathis'] = s['x_mbps'] / s['mathis_mbps']
    return s.sort_values(['p', 'algo'], key=lambda c: c.map(
        lambda v: ALGOS.index(v) if v in ALGOS else v))


def plot(s, df, cap_mbps):
    fig, ax = plt.subplots(figsize=(6.8, 4.8))
    # dashed mathis line uses reno's average rtt over all the loss rates
    reno = df[df['algo'] == 'reno']
    ref = reno if len(reno) else df
    rtt_ref, mss_ref = ref['rtt_ms'].mean(), ref['mss'].median()
    pg = np.logspace(np.log10(s['p'].min() / 1.5), np.log10(s['p'].max() * 1.5))
    ax.plot(pg, mathis_bps(mss_ref, rtt_ref, pg, cap_mbps * 1e6) / 1e6,
            color=NEUTRAL, ls='--', lw=1.5,
            label=f'Mathis, capped at C (RTT = {rtt_ref:.1f} ms, '
                  f'MSS = {mss_ref:.0f} B)')
    ax.axhline(cap_mbps, color=NEUTRAL, ls=':', lw=1, label=f'C = {cap_mbps:g} Mbps')

    # x markers = mathis using reno's actual rtt at each p
    rs = s[s['algo'] == 'reno']
    if len(rs):
        ax.errorbar(rs['p'], rs['mathis_mbps'], yerr=rs['mathis_mbps_sd'],
                    fmt='x', color=NEUTRAL, ms=8, mew=2, ls='none',
                    label='Mathis from each Reno trial\'s own RTT')
    for algo in [a for a in ALGOS if a in set(s['algo'])]:
        g = s[s['algo'] == algo]
        ax.errorbar(g['p'], g['x_mbps'], yerr=g['x_mbps_sd'],
                    fmt=ALGO_MARKER[algo] + '-', color=ALGO_COLOR[algo],
                    label=f'{ALGO_LABEL[algo]} (measured)')
    ax.set_xscale('log')
    ax.set_yscale('log')
    ax.set_xlabel('Random loss probability p (fraction of packets, log scale)')
    ax.set_ylabel('Steady-state throughput (Mbps, log scale)')
    ax.set_title('E5: throughput vs random loss (mean ± std over trials)')
    ax.legend(fontsize=8, loc='lower left')
    save(fig, 'e5_throughput_vs_loss')


def table(s):
    lines = ['| --loss (%) | p | Algorithm | Throughput (Mbps) | Avg RTT (ms) | '
             'Mathis (Mbps, capped) | Measured / Mathis | Retransmits |',
             '|---|---|---|---|---|---|---|---|']
    for _, r in s.iterrows():
        lines.append(
            f"| {r['loss']} | {r['p']:g} | {ALGO_LABEL.get(r['algo'], r['algo'])} | "
            f"{fmt_pm(r['x_mbps'], r['x_mbps_sd'], 1)} | "
            f"{fmt_pm(r['rtt_ms'], r['rtt_ms_sd'], 1)} | "
            f"{fmt_pm(r['mathis_mbps'], r['mathis_mbps_sd'], 1)} | "
            f"{r['ratio_to_mathis']:.2f} | "
            f"{fmt_pm(r['retx'], r['retx_sd'], 0)} |")
    lines.append(f"\n_n = {int(s['n'].min())}–{int(s['n'].max())} trials per "
                 'row; Mathis uses each trial\'s own MSS and average RTT; '
                 'it is a model of Reno, so compare the Reno rows most '
                 'closely._\n')
    write_markdown('e5', '\n'.join(lines))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bw', type=float, default=50, help='C in Mbps')
    args = ap.parse_args()
    cap = args.bw * 1e6
    rows = [analyze_trial(loss, algo, t, cap)
            for loss in discover_losses() for algo in ALGOS
            for t in trials('e5', f'e5_l{loss}_{algo}_t{{t}}.json')]
    if not rows:
        raise SystemExit('no E5 data found in data/e5/')
    df = pd.DataFrame(rows)
    s = summarize(df)
    plot(s, df, args.bw)
    table(s)


if __name__ == '__main__':
    main()
