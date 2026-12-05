#!/usr/bin/env python3
# E4 analysis - bbr (snd0) vs cubic (snd1) for --buf 0.1, 1, 4
# For each buffer size: throughput share of each flow, jain's index, avg RTT
# of the bbr flow and retransmits.
# makes plots/e4/e4_share.png, e4_jain.png, e4_jain_time.png and e4.md
# run: python3 analysis/analyze_e4.py

import glob
import os
import re

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ccparse import (ALGO_COLOR, ALGO_LABEL, DATA_DIR, NEUTRAL, data_path,
                     fmt_pm, jain, load_iperf, mean_rtt_ms, mean_std,
                     parse_ss, save, sliding_jain, steady_state, trials,
                     write_markdown)

# light to dark blue for small to big buffer
SEQ_BUF = {0: '#9dc8f7', 1: '#519ced', 2: '#1757ac'}


def discover_bufs():
    bufs = set()
    for p in glob.glob(os.path.join(DATA_DIR, 'e4', 'e4_b*_bbr_t*_snd0.json')):
        m = re.match(r'e4_b([\d.]+)_bbr_t\d+_snd0\.json$', os.path.basename(p))
        if m:
            bufs.add(m.group(1))
    return sorted(bufs, key=float)


def analyze_trial(buf, t):
    b = load_iperf(data_path('e4', f'e4_b{buf}_bbr_t{t}_snd0.json'))
    c = load_iperf(data_path('e4', f'e4_b{buf}_cubic_t{t}_snd1.json'))
    xb, xc = steady_state(b), steady_state(c)
    row = {'buf': buf, 't': t, 'x_bbr': xb / 1e6, 'x_cubic': xc / 1e6,
           'share_bbr': xb / (xb + xc), 'share_cubic': xc / (xb + xc),
           'jain': jain([xb, xc]), 'retx_bbr': b['retransmits'],
           'retx_cubic': c['retransmits'], 'jain_series': sliding_jain(b, c)}
    ss = data_path('e4', f'e4_b{buf}_bbr_t{t}_snd0_ss.txt')
    row['rtt_bbr_ms'] = mean_rtt_ms(parse_ss(ss)) if os.path.exists(ss) \
        else float('nan')
    return row


def summarize(df):
    cols = ['x_bbr', 'x_cubic', 'share_bbr', 'share_cubic', 'jain',
            'retx_bbr', 'retx_cubic', 'rtt_bbr_ms']
    rows = []
    for buf, g in df.groupby('buf', sort=False):
        row = {'buf': buf, 'n': len(g)}
        for c in cols:
            row[c], row[c + '_sd'] = mean_std(g[c])
        rows.append(row)
    return pd.DataFrame(rows)


def plot_share(s):
    xs = np.arange(len(s))
    w = 0.38
    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    ax.bar(xs - w / 2, s['share_bbr'], w, yerr=s['share_bbr_sd'],
           color=ALGO_COLOR['bbr'], label='BBR (snd0)')
    ax.bar(xs + w / 2, s['share_cubic'], w, yerr=s['share_cubic_sd'],
           color=ALGO_COLOR['cubic'], hatch='//', edgecolor='white',
           label='CUBIC (snd1)')
    ax.axhline(0.5, color=NEUTRAL, ls='--', lw=1.2, label='fair share (0.5)')
    ax.set_xticks(xs, [f'--buf {b}\n(B = {b} × BDP)' for b in s['buf']])
    ax.set_ylabel('Throughput share x_i / (x0 + x1) (fraction)')
    ax.set_ylim(0, 1.05)
    ax.set_title('E4: BBR vs CUBIC throughput share (mean ± std over trials)')
    ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.2), ncol=3,
              fontsize=8)
    save(fig, 'e4_share')


def plot_jain(s):
    xs = np.arange(len(s))
    fig, ax = plt.subplots(figsize=(5.2, 3.8))
    ax.bar(xs, s['jain'], 0.5, yerr=s['jain_sd'], color='#257de0')
    for x, (m, sd) in enumerate(zip(s['jain'], s['jain_sd'])):
        ax.annotate(f'{m:.3f}', (x, min(m + sd, 1.0)), textcoords='offset points',
                    xytext=(0, 4), ha='center', fontsize=8)
    ax.set_xticks(xs, [f'--buf {b}' for b in s['buf']])
    ax.set_ylabel("Jain's fairness index J (unitless)")
    ax.set_ylim(0.5, 1.05)
    ax.set_title("E4: Jain's index, BBR vs CUBIC (mean ± std)")
    save(fig, 'e4_jain')


def plot_jain_time(df):
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    for i, buf in enumerate(sorted(df['buf'].unique(), key=float)):
        g = df[df['buf'] == buf]
        series = pd.concat([js.assign(k=range(len(js)))
                            for js in g['jain_series']])
        agg = series.groupby('k').agg(t=('t', 'mean'), m=('J', 'mean'),
                                      sd=('J', 'std'))
        agg['sd'] = agg['sd'].fillna(0)
        c = SEQ_BUF.get(i, '#0e3d7e')
        ax.plot(agg['t'], agg['m'], color=c, label=f'--buf {buf}')
        ax.fill_between(agg['t'], agg['m'] - agg['sd'],
                        (agg['m'] + agg['sd']).clip(upper=1),
                        color=c, alpha=0.18, lw=0)
    ax.set_xlabel('Time (s), end of 5 s window')
    ax.set_ylabel("Jain's fairness index J (unitless)")
    ax.set_ylim(0.45, 1.02)
    ax.set_title("E4: Jain's index over time (line = mean, band = ±1 std)")
    ax.legend(loc='lower right')
    save(fig, 'e4_jain_time')


def table(s):
    lines = ['| --buf | BBR x (Mbps) | CUBIC x (Mbps) | BBR share | '
             'CUBIC share | Jain J | BBR avg RTT (ms) | BBR retx | CUBIC retx |',
             '|---|---|---|---|---|---|---|---|---|']
    for _, r in s.iterrows():
        lines.append(
            f"| {r['buf']} | {fmt_pm(r['x_bbr'], r['x_bbr_sd'], 1)} | "
            f"{fmt_pm(r['x_cubic'], r['x_cubic_sd'], 1)} | "
            f"{fmt_pm(r['share_bbr'], r['share_bbr_sd'])} | "
            f"{fmt_pm(r['share_cubic'], r['share_cubic_sd'])} | "
            f"{fmt_pm(r['jain'], r['jain_sd'], 3)} | "
            f"{fmt_pm(r['rtt_bbr_ms'], r['rtt_bbr_ms_sd'], 1)} | "
            f"{fmt_pm(r['retx_bbr'], r['retx_bbr_sd'], 0)} | "
            f"{fmt_pm(r['retx_cubic'], r['retx_cubic_sd'], 0)} |")
    lines.append(f"\n_n = {int(s['n'].min())}–{int(s['n'].max())} trials per "
                 'row; values are mean ± sample std._\n')
    write_markdown('e4', '\n'.join(lines))


def main():
    rows = [analyze_trial(buf, t) for buf in discover_bufs()
            for t in trials('e4', f'e4_b{buf}_bbr_t{{t}}_snd0.json')]
    if not rows:
        raise SystemExit('no E4 data found in data/e4/')
    df = pd.DataFrame(rows)
    s = summarize(df)
    plot_share(s)
    plot_jain(s)
    plot_jain_time(df)
    table(s)


if __name__ == '__main__':
    main()
