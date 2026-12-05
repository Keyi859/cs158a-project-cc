#!/usr/bin/env python3
# E3 analysis - two flows, same algorithm, different RTTs
# For each --delay1 and algorithm it gets x0, x1, the measured RTTs (avg rtt
# from the ss files), x0/x1 vs RTT1/RTT0 and (RTT1/RTT0)^2, and jain's index
# (overall + sliding 5s window).
# makes plots/e3/e3_ratio.png, e3_jain_time.png, e3_throughput.png and e3.md
# run: python3 analysis/analyze_e3.py

import glob
import os
import re

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ccparse import (ALGO_COLOR, ALGO_LABEL, ALGO_MARKER, DATA_DIR, NEUTRAL,
                     data_path, fmt_pm, jain, load_iperf, mean_rtt_ms,
                     mean_std, parse_ss, save, sliding_jain, steady_state,
                     trials, write_markdown)

ALGO_ORDER = ['reno', 'cubic', 'bbr']


def discover():
    # find which (delay1, algo) combos we have data for
    combos = set()
    for p in glob.glob(os.path.join(DATA_DIR, 'e3', 'e3_d*_t*_snd0.json')):
        m = re.match(r'e3_d([\d.]+)_(\w+)_t\d+_snd0\.json$', os.path.basename(p))
        if m:
            combos.add((m.group(1), m.group(2)))
    return sorted(combos, key=lambda c: (float(c[0]), ALGO_ORDER.index(c[1])
                                         if c[1] in ALGO_ORDER else 9))


def analyze_trial(d1, algo, t):
    stem = f'e3_d{d1}_{algo}_t{t}'
    f0 = load_iperf(data_path('e3', f'{stem}_snd0.json'))
    f1 = load_iperf(data_path('e3', f'{stem}_snd1.json'))
    x0, x1 = steady_state(f0), steady_state(f1)
    rtt0 = mean_rtt_ms(parse_ss(data_path('e3', f'{stem}_snd0_ss.txt')))
    rtt1 = mean_rtt_ms(parse_ss(data_path('e3', f'{stem}_snd1_ss.txt')))
    return {'d1': d1, 'algo': algo, 't': t,
            'x0_mbps': x0 / 1e6, 'x1_mbps': x1 / 1e6,
            'rtt0_ms': rtt0, 'rtt1_ms': rtt1,
            'x_ratio': x0 / x1, 'rtt_ratio': rtt1 / rtt0,
            'rtt_ratio_sq': (rtt1 / rtt0) ** 2,
            'jain': jain([x0, x1]),
            'retx0': f0['retransmits'], 'retx1': f1['retransmits'],
            'jain_series': sliding_jain(f0, f1)}


def summarize(df):
    cols = ['x0_mbps', 'x1_mbps', 'rtt0_ms', 'rtt1_ms', 'x_ratio',
            'rtt_ratio', 'rtt_ratio_sq', 'jain', 'retx0', 'retx1']
    rows = []
    for (d1, algo), g in df.groupby(['d1', 'algo'], sort=False):
        row = {'d1': d1, 'algo': algo, 'n': len(g)}
        for c in cols:
            row[c], row[c + '_sd'] = mean_std(g[c])
        rows.append(row)
    return pd.DataFrame(rows)


def plot_ratio(s):
    # measured x0/x1 vs measured RTT ratio, with the two model lines on top
    fig, ax = plt.subplots(figsize=(6.4, 4.6))
    hi = max(s['rtt_ratio'].max() * 1.15, 2)
    r = np.linspace(0.9, hi, 100)
    ax.plot(r, r, color=NEUTRAL, ls='--', lw=1.5,
            label='simple model: x0/x1 = RTT1/RTT0')
    ax.plot(r, r ** 2, color=NEUTRAL, ls=':', lw=1.5,
            label='drop-tail: x0/x1 = (RTT1/RTT0)²')
    for algo in [a for a in ALGO_ORDER if a in set(s['algo'])]:
        g = s[s['algo'] == algo]
        ax.errorbar(g['rtt_ratio'], g['x_ratio'], xerr=g['rtt_ratio_sd'],
                    yerr=g['x_ratio_sd'], fmt=ALGO_MARKER[algo], ls='none',
                    color=ALGO_COLOR[algo], label=ALGO_LABEL[algo])
        for _, row in g.iterrows():
            ax.annotate(f"--delay1 {row['d1']}ms",
                        (row['rtt_ratio'], row['x_ratio']),
                        textcoords='offset points', xytext=(8, -4), fontsize=8,
                        color='#444444')
    ax.set_xlabel('Measured RTT ratio RTT1 / RTT0 (unitless)')
    ax.set_ylabel('Throughput ratio x0 / x1 (unitless)')
    ax.set_title('E3: throughput ratio vs RTT ratio (mean ± std over trials)')
    ax.set_xlim(left=0.9)
    ax.set_ylim(bottom=0)
    ax.legend(loc='upper left', fontsize=8)
    save(fig, 'e3_ratio')


def plot_jain_time(df):
    # one subplot per --delay1. line is the mean over trials, band is +-1 std
    d1s = sorted(df['d1'].unique(), key=float)
    fig, axes = plt.subplots(1, len(d1s), figsize=(5.2 * len(d1s), 3.8),
                             sharey=True, squeeze=False)
    for ax, d1 in zip(axes[0], d1s):
        for algo in [a for a in ALGO_ORDER if a in set(df['algo'])]:
            g = df[(df['d1'] == d1) & (df['algo'] == algo)]
            if g.empty:
                continue
            series = pd.concat([js.assign(t_idx=range(len(js)))
                                for js in g['jain_series']])
            agg = series.groupby('t_idx').agg(t=('t', 'mean'),
                                              m=('J', 'mean'), sd=('J', 'std'))
            agg['sd'] = agg['sd'].fillna(0)
            c = ALGO_COLOR[algo]
            ax.plot(agg['t'], agg['m'], color=c, label=ALGO_LABEL[algo])
            ax.fill_between(agg['t'], agg['m'] - agg['sd'],
                            (agg['m'] + agg['sd']).clip(upper=1),
                            color=c, alpha=0.18, lw=0)
        ax.axhline(0.5, color=NEUTRAL, lw=1, ls=':')
        ax.set_title(f'--delay 10ms, --delay1 {d1}ms')
        ax.set_xlabel('Time (s), end of 5 s window')
        ax.set_ylim(0.45, 1.02)
    axes[0][0].set_ylabel("Jain's fairness index J (unitless)")
    axes[0][0].legend(loc='lower right')
    fig.suptitle("E3: Jain's index over a sliding 5 s window "
                 '(line = mean, band = ±1 std over trials)', y=1.03)
    save(fig, 'e3_jain_time')


def plot_throughput(s):
    labels = [f"{ALGO_LABEL.get(a, a)}\n--delay1 {d}ms"
              for d, a in zip(s['d1'], s['algo'])]
    xs = np.arange(len(s))
    w = 0.38
    fig, ax = plt.subplots(figsize=(max(6, 1.3 * len(s) + 2), 4))
    ax.bar(xs - w / 2, s['x0_mbps'], w, yerr=s['x0_mbps_sd'],
           color='#257de0', label='snd0 (short RTT)')
    ax.bar(xs + w / 2, s['x1_mbps'], w, yerr=s['x1_mbps_sd'],
           color='#84b9f3', hatch='//', edgecolor='white',
           label='snd1 (long RTT)')
    ax.set_xticks(xs, labels, fontsize=8)
    ax.set_ylabel('Steady-state throughput (Mbps)')
    ax.set_title('E3: per-flow throughput (mean ± std over trials)')
    ax.legend()
    save(fig, 'e3_throughput')


def table(s):
    lines = ['| Algorithm | --delay1 | x0 (Mbps) | x1 (Mbps) | RTT0 (ms) | '
             'RTT1 (ms) | x0/x1 | RTT1/RTT0 | (RTT1/RTT0)² | Jain J |',
             '|---|---|---|---|---|---|---|---|---|---|']
    for _, r in s.iterrows():
        lines.append(
            f"| {ALGO_LABEL.get(r['algo'], r['algo'])} | {r['d1']} ms | "
            f"{fmt_pm(r['x0_mbps'], r['x0_mbps_sd'], 1)} | "
            f"{fmt_pm(r['x1_mbps'], r['x1_mbps_sd'], 1)} | "
            f"{fmt_pm(r['rtt0_ms'], r['rtt0_ms_sd'], 1)} | "
            f"{fmt_pm(r['rtt1_ms'], r['rtt1_ms_sd'], 1)} | "
            f"{fmt_pm(r['x_ratio'], r['x_ratio_sd'])} | "
            f"{fmt_pm(r['rtt_ratio'], r['rtt_ratio_sd'])} | "
            f"{fmt_pm(r['rtt_ratio_sq'], r['rtt_ratio_sq_sd'])} | "
            f"{fmt_pm(r['jain'], r['jain_sd'], 3)} |")
    lines.append(f"\n_n = {int(s['n'].min())}–{int(s['n'].max())} trials per "
                 'row; values are mean ± sample std._\n')
    write_markdown('e3', '\n'.join(lines))


def main():
    rows = []
    for d1, algo in discover():
        for t in trials('e3', f'e3_d{d1}_{algo}_t{{t}}_snd0.json'):
            rows.append(analyze_trial(d1, algo, t))
    if not rows:
        raise SystemExit('no E3 data found in data/e3/')
    df = pd.DataFrame(rows)
    s = summarize(df)
    plot_ratio(s)
    plot_jain_time(df)
    plot_throughput(s)
    table(s)


if __name__ == '__main__':
    main()
