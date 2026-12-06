# Helper functions shared by all the analyze_*.py scripts.
# Parses the ss sampler files and iperf3 json files, plus jain's index,
# mean/std and plotting setup. Should also work for E1/E2.

import glob
import json
import os
import re

import matplotlib
matplotlib.use('Agg')   # VM has no display, just save pngs
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# this file sits in the top folder of the repo, next to data/ and plots/
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(PROJECT_DIR, 'data')
PLOT_DIR = os.path.join(PROJECT_DIR, 'plots')

STEADY_STATE_START_S = 5.0   # skip anything before 5s (slow start)
JAIN_WINDOW = 10             # 10 intervals of 0.5s = 5s window

# same color + marker for each algorithm in every plot
ALGO_COLOR = {'reno': '#257de0', 'cubic': '#f47230', 'bbr': '#00b894'}
ALGO_MARKER = {'reno': 'o', 'cubic': 's', 'bbr': '^'}
ALGO_LABEL = {'reno': 'Reno', 'cubic': 'CUBIC', 'bbr': 'BBR'}
NEUTRAL = '#6b6b6b'

plt.rcParams.update({
    'figure.dpi': 120, 'savefig.dpi': 150, 'savefig.bbox': 'tight',
    'axes.spines.top': False, 'axes.spines.right': False,
    'axes.grid': True, 'grid.color': '#e6e6e6', 'grid.linewidth': 0.8,
    'axes.axisbelow': True, 'lines.linewidth': 2, 'lines.markersize': 7,
    'errorbar.capsize': 4, 'legend.frameon': False, 'font.size': 10,
})


def _out_dir(name):
    # plots go in plots/e3/, plots/e4/ etc. (same layout as e1/e2)
    d = os.path.join(PLOT_DIR, name.split('_')[0])
    os.makedirs(d, exist_ok=True)
    return d


def save(fig, name):
    path = os.path.join(_out_dir(name), f'{name}.png')
    fig.savefig(path)
    plt.close(fig)
    print(f'  wrote {os.path.relpath(path, PROJECT_DIR)}')
    return path


# ---- ss files ----

_TS = re.compile(r'^\d{9,}\.\d+$')   # timestamp lines from date +%s.%N
_FIELDS = {
    'cwnd': re.compile(r'\bcwnd:(\d+)'),
    'rtt_ms': re.compile(r'\brtt:([\d.]+)/'),
    'mss': re.compile(r'\bmss:(\d+)'),
    'bytes_acked': re.compile(r'\bbytes_acked:(\d+)'),
    'bbr_bw_bps': re.compile(r'bbr:\(bw:([\d.]+)bps'),
    'bbr_mrtt_ms': re.compile(r'bbr:\(.*?mrtt:([\d.]+)'),
    'bbr_pacing_gain': re.compile(r'bbr:\(.*?pacing_gain:([\d.]+)'),
}


def _parse_socket(line):
    out = {}
    for key, rx in _FIELDS.items():
        m = rx.search(line)
        if m:
            out[key] = float(m.group(1))
    out.setdefault('bytes_acked', 0.0)
    return out


def parse_ss(path):
    # Returns a dataframe with one row per sample.
    # Every sample has 2 sockets (iperf3 control + data connection). The
    # data connection is the one with more bytes_acked, so we keep that one.
    # t = seconds since the first timestamp (samples aren't exactly 10ms
    # apart so we use the real timestamps)
    rows, ts, sockets = [], None, []

    def flush():
        if ts is not None:
            socks = [s for s in sockets if 'cwnd' in s]
            if socks:
                best = max(socks, key=lambda s: s['bytes_acked'])
                rows.append({'ts': ts, **best})

    with open(path, errors='replace') as f:
        for raw in f:
            line = raw.strip()
            if _TS.match(line):
                flush()
                ts, sockets = float(line), []
            elif 'cwnd:' in line:
                sockets.append(_parse_socket(line))
    flush()

    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df['t'] = df['ts'] - df['ts'].iloc[0]
    return df


def mean_rtt_ms(ss_df, start_s=STEADY_STATE_START_S):
    # average rtt after slow start
    sel = ss_df[ss_df['t'] >= start_s]
    return float(sel['rtt_ms'].mean()) if len(sel) else float('nan')


# ---- iperf3 json ----

def load_iperf(path):
    # returns the per interval throughput (start, end, bps) and retransmits
    with open(path) as f:
        data = json.load(f)
    if 'error' in data:
        raise ValueError(f'{path}: iperf3 error: {data["error"]}')
    iv = pd.DataFrame([{'start': i['sum']['start'], 'end': i['sum']['end'],
                        'bps': i['sum']['bits_per_second']}
                       for i in data['intervals']])
    retx = data.get('end', {}).get('sum_sent', {}).get('retransmits', np.nan)
    return {'intervals': iv, 'retransmits': retx, 'raw': data}


def steady_state(iperf, start_s=STEADY_STATE_START_S):
    # x_i from the handout: average of the intervals that start at 5s or later
    iv = iperf['intervals']
    return float(iv.loc[iv['start'] >= start_s, 'bps'].mean())


# ---- fairness ----

def jain(xs):
    # J = (sum x)^2 / (n * sum x^2)
    xs = np.asarray(xs, dtype=float)
    denom = len(xs) * np.sum(xs ** 2)
    return float(np.sum(xs) ** 2 / denom) if denom > 0 else float('nan')


def sliding_jain(iperf0, iperf1, window=JAIN_WINDOW):
    # jain's index over a sliding 5s window.
    # both flows start at basically the same time so interval k lines up in
    # both files. t is the end time of each window
    a = iperf0['intervals']['bps'].to_numpy()
    b = iperf1['intervals']['bps'].to_numpy()
    n = min(len(a), len(b))
    ends = iperf0['intervals']['end'].to_numpy()[:n]
    out = []
    for k in range(window, n + 1):
        x0, x1 = a[k - window:k].mean(), b[k - window:k].mean()
        out.append({'t': ends[k - 1], 'J': jain([x0, x1])})
    return pd.DataFrame(out)


# ---- stats / files ----

def mean_std(values):
    # mean and sample std over the trials (used for the error bars)
    v = np.asarray([x for x in values if x == x], dtype=float)   # x == x drops NaN
    if len(v) == 0:
        return float('nan'), float('nan')
    return float(v.mean()), float(v.std(ddof=1)) if len(v) > 1 else 0.0


def trials(exp, pattern):
    # finds which trial numbers exist, e.g.
    # trials('e5', 'e5_l0.1_reno_t{t}.json') -> [1, 2, 3, 4, 5]
    rx = re.compile(re.escape(pattern).replace(r'\{t\}', r'(\d+)') + '$')
    found = []
    for p in glob.glob(os.path.join(DATA_DIR, exp, pattern.replace('{t}', '*'))):
        m = rx.search(os.path.basename(p))
        if m:
            found.append(int(m.group(1)))
    return sorted(found)


def data_path(exp, name):
    return os.path.join(DATA_DIR, exp, name)


def fmt_pm(mean, std, digits=2):
    return f'{mean:.{digits}f} ± {std:.{digits}f}'


def write_markdown(name, text):
    # saves the results table to plots/eX/<name>.md so we can paste it in the README
    path = os.path.join(_out_dir(name), f'{name}.md')
    with open(path, 'w') as f:
        f.write(text)
    print(f'  wrote {os.path.relpath(path, PROJECT_DIR)}')
    print(text)
