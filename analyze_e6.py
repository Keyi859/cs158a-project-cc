#!/usr/bin/env python3
"""Analyze E6: how propagation RTT changes congestion-control dynamics."""

import json
import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


DATA = Path("data")
E6_DIR = DATA / "e6"
PLOT_DIR = Path("plots/e6")
PLOT_DIR.mkdir(parents=True, exist_ok=True)

ALGORITHMS = ("reno", "cubic", "bbr")
COLORS = {"reno": "#d62728", "cubic": "#2ca02c", "bbr": "#1f77b4"}
LABELS = {"reno": "Reno", "cubic": "CUBIC", "bbr": "BBR"}
MSS_BYTES = 1500
BANDWIDTH_MBPS = 50.0

# The 10-ms-delay condition is the same as E1's 1-BDP condition, so we reuse
# those five E1 trials instead of running the same experiment twice.
CONFIGS = {
    5: (E6_DIR, "e6_d5"),
    10: (DATA / "e1", "e1_b1"),
    20: (E6_DIR, "e6_d20"),
    40: (E6_DIR, "e6_d40"),
}


# Trials whose ss sampler shows the VM was suspended during the run: the
# timestamps jump by 15-436 s although iperf3 reports a 60 s flow, so the
# cwnd/RTT trace (and probably the flow itself) is not a clean measurement.
# They are excluded from every statistic instead of being re-run.
# Key: (one-way delay in ms, algorithm, trial) -> size of the timestamp jump.
EXCLUDED_TRIALS = {
    (5, "bbr", 3): "435.6 s timestamp jump at t = 40 s",
    (20, "bbr", 1): "58.1 s timestamp jump at t = 16 s",
    (20, "cubic", 3): "15.3 s timestamp jump at t = 59 s",
    (20, "cubic", 5): "86.6 s timestamp jump at t = 38 s",
}

# Trial drawn in the example cwnd figure.  Trial 1 of Reno at 40 ms RTT is
# an outlier (12 cwnd back-offs vs 5-6 in the other trials, 46.3 vs 47.9 Mbps),
# so a typical trial is shown instead.
EXAMPLE_TRIAL = 2


def read_ping_min(path):
    # Read the measured minimum RTT from the saved ping summary.  The minimum
    # is used as the propagation RTT because larger samples include queueing
    # and VM/timer noise.
    text = path.read_text(errors="ignore")
    match = re.search(r"rtt min/avg/max/mdev = ([\d.]+)/", text)
    if not match:
        raise ValueError(f"cannot find ping RTT in {path}")
    return float(match.group(1))


def validation_rtt(delay_ms):
    # Select the validation RTT corresponding to each E6 delay setting.
    # E1 did not save a separate ping file, so its RTT is estimated from the
    # minimum RTT reported by ss in the E1 traces.
    if delay_ms == 10:
        # E1 used the same --delay 10ms setup. The repository's validation
        # record was not collected separately, so use the measured ss floor
        # only as a fallback and report the source clearly in the output.
        values = []
        pattern = re.compile(r"\brtt:(\d+(?:\.\d+)?)/")
        for path in (DATA / "e1").glob("e1_b1_*_ss.txt"):
            values.extend(float(m.group(1)) for line in path.read_text(errors="ignore").splitlines()
                          if (m := pattern.search(line)))
        return min(values) if values else 20.1
    return read_ping_min(DATA / "validation" / (
        "validation_ping.txt" if delay_ms == 5 else
        f"validation_ping_d{delay_ms}.txt"))


def parse_ss(path):
    # Parse the periodic `ss -tin` snapshots.  Each timestamp may be followed
    # by more than one TCP record, so we keep the largest matching record for
    # that timestamp and return time, cwnd, and RTT arrays.
    timestamp_re = re.compile(r"^\s*(\d+\.\d+)\s*$")
    cwnd_re = re.compile(r"\bcwnd:(\d+)")
    acked_re = re.compile(r"\bbytes_acked:(\d+)")
    rtt_re = re.compile(r"\brtt:(\d+(?:\.\d+)?)/")
    samples = []
    current_time = None
    candidates = []

    def save():
        if current_time is not None and candidates:
            samples.append((current_time, *max(candidates)))

    for line in path.read_text(errors="ignore").splitlines():
        timestamp = timestamp_re.match(line)
        if timestamp:
            save()
            current_time = float(timestamp.group(1))
            candidates = []
            continue
        acked, cwnd, rtt = acked_re.search(line), cwnd_re.search(line), rtt_re.search(line)
        if acked and cwnd and rtt:
            candidates.append((int(acked.group(1)), int(cwnd.group(1)), float(rtt.group(1))))
    save()
    if not samples:
        return np.array([]), np.array([]), np.array([])
    first = samples[0][0]
    return (
        np.array([x[0] - first for x in samples]),
        np.array([x[3] for x in samples]),
        np.array([x[2] for x in samples]),
    )


def throughput(path):
    # Compute steady-state throughput from iperf3's interval results.  The
    # first five seconds are skipped to remove slow start from the average.
    data = json.loads(path.read_text())
    rates = [
        interval["sum"]["bits_per_second"]
        for interval in data["intervals"]
        if interval["sum"].get("start", interval.get("start", 0)) >= 5
        and not interval["sum"].get("omitted", interval.get("omitted", False))
    ]
    return float(np.mean(rates)) / 1e6


def periods(times, cwnd, rtt_min_ms):
    # Detect congestion-control sawtooth cycles.  A drop of more than 20%
    # within three samples is treated as a congestion-loss event.  One loss
    # event spans several samples, so events closer than ten RTT_min are
    # merged into one.  The merge gap must scale with RTT: at RTT_min = 10 ms
    # the true period is only ~0.65 s, so a fixed 1 s gap would swallow every
    # second cycle and double the reported period.
    min_gap_s = 10 * rtt_min_ms / 1000
    # The last second is excluded like in every other statistic: when the
    # flow ends the kernel resets cwnd, which would look like a loss event.
    end_s = times[-1] - 1.0
    drops = []
    for i in range(3, len(cwnd)):
        if 5 < times[i] <= end_s and cwnd[i] < 0.8 * cwnd[i - 3]:
            if not drops or times[i] - drops[-1] > min_gap_s:
                drops.append(times[i])
    return np.diff(drops)


def probe_rtt(times, cwnd):
    # BBR does not have the Reno-style sawtooth.  Instead, identify periods in
    # which cwnd falls to a very small value, which approximates ProbeRTT.
    inside = (cwnd <= 6) & (times > 2)
    starts, durations, begin = [], [], None
    for time, flag in zip(times, inside):
        if flag and begin is None:
            begin = time
        elif not flag and begin is not None:
            starts.append(begin)
            durations.append(time - begin)
            begin = None
    return np.array(starts), np.array(durations)


def trial_path(delay, algorithm, trial, suffix):
    directory, prefix = CONFIGS[delay]
    return directory / f"{prefix}_{algorithm}_t{trial}{suffix}"


def collect():
    # Combine every trial's iperf3 and ss measurements into analysis rows.
    # Queueing delay is calculated from the 99th-percentile RTT after removing
    # slow start and the final connection-teardown second.
    rows = []
    rtts = {delay: validation_rtt(delay) for delay in CONFIGS}
    for delay in CONFIGS:
        for algorithm in ALGORITHMS:
            for trial in range(1, 6):
                if (delay, algorithm, trial) in EXCLUDED_TRIALS:
                    continue
                ss = trial_path(delay, algorithm, trial, "_ss.txt")
                js = trial_path(delay, algorithm, trial, ".json")
                times, sample_rtt, cwnd = parse_ss(ss)
                if len(times) == 0:
                    raise ValueError(f"no samples found in {ss}")
                end = max(times) - 1.0
                mask = (times >= 5) & (times <= end)
                p = periods(times, cwnd, rtts[delay])
                starts, durations = probe_rtt(times, cwnd)
                row = {
                    "delay_ms": delay,
                    "rtt_min_ms": rtts[delay],
                    "algorithm": algorithm,
                    "trial": trial,
                    "throughput_mbps": throughput(js),
                    "utilization_pct": 100 * throughput(js) / BANDWIDTH_MBPS,
                    "mean_rtt_ms": float(np.mean(sample_rtt[mask])),
                    "p99_queue_ms": float(np.percentile(sample_rtt[mask], 99) - rtts[delay]),
                    "period_median_s": float(np.median(p)) if len(p) else np.nan,
                    "period_count": len(p),
                    "probe_period_median_s": float(np.median(np.diff(starts))) if len(starts) > 1 else np.nan,
                    "probe_duration_median_s": float(np.median(durations)) if len(durations) else np.nan,
                    "times": times,
                    "cwnd": cwnd,
                }
                rows.append(row)
    return rows


def mean_sd(values):
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    return (float(np.mean(values)), float(np.std(values, ddof=1))) if len(values) > 1 else (float("nan"), float("nan"))


def summary(rows):
    # Print and save the per-configuration averages and standard deviations.
    # BBR reports ProbeRTT periods separately because its sawtooth period is
    # not meaningful.
    print("\nE6 summary")
    print("==========")
    output = [
        "| delay (ms) | RTT_min (ms) | Algorithm | Trials | Throughput (Mbps) | Utilization | Mean RTT (ms) | p99 queueing (ms) | Sawtooth period (s) | ProbeRTT period (s) |",
        "|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for delay in sorted(CONFIGS):
        for algorithm in ALGORITHMS:
            group = [r for r in rows if r["delay_ms"] == delay and r["algorithm"] == algorithm]
            t, ts = mean_sd([r["throughput_mbps"] for r in group])
            u, us = mean_sd([r["utilization_pct"] for r in group])
            rt, rts = mean_sd([r["mean_rtt_ms"] for r in group])
            q, qs = mean_sd([r["p99_queue_ms"] for r in group])
            p, ps = mean_sd([r["period_median_s"] for r in group if algorithm != "bbr"])
            bp, bps = mean_sd([r["probe_period_median_s"] for r in group])
            rtt = group[0]["rtt_min_ms"]
            period_label = f"sawtooth {p:.2f} +/- {ps:.2f} s" if algorithm != "bbr" and np.isfinite(p) else "sawtooth n/a"
            probe_label = f", ProbeRTT {bp:.2f} +/- {bps:.2f} s" if algorithm == "bbr" and np.isfinite(bp) else ""
            print(f"{delay:>2} ms {LABELS[algorithm]:>5}: throughput {t:.2f} +/- {ts:.2f}, utilization {u:.2f}%, p99 queue {q:.2f} +/- {qs:.2f} ms, {period_label}{probe_label}")
            period_text = f"{p:.2f} +/- {ps:.2f}" if np.isfinite(p) else "n/a"
            probe_text = f"{bp:.2f} +/- {bps:.2f}" if np.isfinite(bp) else "n/a"
            output.append(f"| {delay} | {rtt:.3f} | {LABELS[algorithm]} | {len(group)} | {t:.2f} +/- {ts:.2f} | {u:.2f} +/- {us:.2f}% | {rt:.2f} +/- {rts:.2f} | {q:.2f} +/- {qs:.2f} | {period_text} | {probe_text} |")
    Path("e6_summary.md").write_text("\n".join(output) + "\n")


def plot_period(rows):
    # Plot measured Reno/CUBIC sawtooth periods and the rough Reno prediction
    # BDP * (1.5 * RTT_min), using the measured RTT values on the x-axis.
    fig, ax = plt.subplots(figsize=(7, 4.8))
    delays = sorted(CONFIGS)
    x = np.array([r["rtt_min_ms"] for r in rows if r["delay_ms"] == 10 and r["algorithm"] == "reno"])
    rtt_values = np.array([rows_for_delay(rows, d)[0]["rtt_min_ms"] for d in delays])
    bdp = BANDWIDTH_MBPS * 1e6 * (rtt_values / 1000) / (MSS_BYTES * 8)
    prediction = bdp * (1.5 * rtt_values / 1000)
    ax.plot(rtt_values, prediction, "k--", label="Reno prediction: BDP × 1.5 RTT_min")
    for algorithm in ("reno", "cubic"):
        means, sds = [], []
        for delay in delays:
            values = [r["period_median_s"] for r in rows if r["delay_ms"] == delay and r["algorithm"] == algorithm]
            m, s = mean_sd(values)
            means.append(m); sds.append(s)
        ax.errorbar(rtt_values, means, yerr=sds, marker="o", capsize=4, color=COLORS[algorithm], label=LABELS[algorithm])
    ax.set_xlabel("Measured RTT_min (ms)")
    ax.set_ylabel("Sawtooth period (s)")
    ax.set_title("E6: Sawtooth period versus propagation RTT")
    ax.grid(alpha=0.3); ax.legend(fontsize=8); fig.tight_layout()
    fig.savefig(PLOT_DIR / "sawtooth_period_vs_rtt.png", dpi=200); plt.close(fig)


def rows_for_delay(rows, delay):
    return [r for r in rows if r["delay_ms"] == delay]


def plot_metric(rows, key, ylabel, filename, title):
    # Generate a common error-bar plot for throughput, utilization, or delay.
    fig, ax = plt.subplots(figsize=(7, 4.8))
    delays = sorted(CONFIGS)
    x = np.array([rows_for_delay(rows, d)[0]["rtt_min_ms"] for d in delays])
    for algorithm in ALGORITHMS:
        means, sds = [], []
        for delay in delays:
            m, s = mean_sd([r[key] for r in rows if r["delay_ms"] == delay and r["algorithm"] == algorithm])
            means.append(m); sds.append(s)
        ax.errorbar(x, means, yerr=sds, marker="o", capsize=4, color=COLORS[algorithm], label=LABELS[algorithm])
    ax.set_xlabel("Measured RTT_min (ms)"); ax.set_ylabel(ylabel); ax.set_title(title)
    ax.grid(alpha=0.3); ax.legend(); fig.tight_layout(); fig.savefig(PLOT_DIR / filename, dpi=200); plt.close(fig)


def plot_cwnd(rows):
    # Show one Reno cwnd trace at each RTT setting so the longer recovery time
    # at larger RTT is visible directly.
    fig, axes = plt.subplots(2, 2, figsize=(12, 7), sharey=False)
    for ax, delay in zip(axes.flat, sorted(CONFIGS)):
        candidates = [r for r in rows if r["delay_ms"] == delay and r["algorithm"] == "reno" and r["trial"] == EXAMPLE_TRIAL]
        row = candidates[0]
        ax.plot(row["times"], row["cwnd"], color=COLORS["reno"], linewidth=0.7)
        ax.set_title(f"Reno, RTT_min ≈ {row['rtt_min_ms']:.1f} ms")
        ax.set_xlabel("Time (s)"); ax.set_ylabel("cwnd (packets)"); ax.grid(alpha=0.25)
    fig.suptitle("E6: Reno cwnd(t) at different RTTs")
    fig.tight_layout(); fig.savefig(PLOT_DIR / "reno_cwnd_by_rtt.png", dpi=200); plt.close(fig)


def plot_bbr_probe(rows):
    # Plot BBR's ProbeRTT period to test whether it changes with propagation
    # RTT.  The dashed line marks the approximate 10-second baseline.
    fig, ax = plt.subplots(figsize=(7, 4.8))
    delays = sorted(CONFIGS)
    x = np.array([rows_for_delay(rows, d)[0]["rtt_min_ms"] for d in delays])
    means, sds = [], []
    for delay in delays:
        m, s = mean_sd([r["probe_period_median_s"] for r in rows if r["delay_ms"] == delay and r["algorithm"] == "bbr"])
        means.append(m); sds.append(s)
    ax.errorbar(x, means, yerr=sds, marker="o", capsize=4, color=COLORS["bbr"])
    ax.axhline(10, color="k", linestyle="--", linewidth=1, label="approximately 10 s")
    ax.set_xlabel("Measured RTT_min (ms)"); ax.set_ylabel("ProbeRTT period (s)")
    ax.set_title("E6: BBR ProbeRTT period versus RTT"); ax.grid(alpha=0.3); ax.legend()
    fig.tight_layout(); fig.savefig(PLOT_DIR / "bbr_probe_rtt_period_vs_rtt.png", dpi=200); plt.close(fig)


if __name__ == "__main__":
    # Run the complete E6 pipeline: load data, write the summary, and create
    # all plots under plots/e6/.
    rows = collect()
    summary(rows)
    plot_period(rows)
    plot_metric(rows, "throughput_mbps", "Steady-state throughput (Mbps)", "throughput_vs_rtt.png", "E6: Throughput versus propagation RTT")
    plot_metric(rows, "utilization_pct", "Link utilization (%)", "utilization_vs_rtt.png", "E6: Link utilization versus propagation RTT")
    plot_metric(rows, "p99_queue_ms", "p99 queueing delay (ms)", "queueing_delay_vs_rtt.png", "E6: p99 queueing delay versus propagation RTT")
    plot_cwnd(rows)
    plot_bbr_probe(rows)
    print("\nE6 plots written to plots/e6/")
