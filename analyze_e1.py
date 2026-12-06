import json
import re
from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt


DATA_DIR = Path("data/e1")
PLOT_DIR = Path("plots/e1")
PLOT_DIR.mkdir(parents=True, exist_ok=True)

ALGORITHMS = ["reno", "cubic", "bbr"]


def read_json_result(path):
    with open(path) as f:
        data = json.load(f)

    # The handout defines steady-state throughput as the mean of the
    # per-interval rates after the first five seconds, not the whole-run
    # sum_sent rate.  The first five seconds may include slow start.
    rates = [
        interval["sum"]["bits_per_second"]
        for interval in data.get("intervals", [])
        if interval["sum"].get("start", interval.get("start", 0)) >= 5
        and not interval["sum"].get("omitted", interval.get("omitted", False))
    ]
    if not rates:
        raise ValueError(f"no steady-state intervals found in {path}")

    throughput_mbps = float(np.mean(rates)) / 1_000_000
    retransmits = data["end"]["sum_sent"].get("retransmits", 0)

    return throughput_mbps, retransmits


def parse_ss_file(path):
    timestamp_pattern = re.compile(r"^\s*(\d+\.\d+)\s*$")
    cwnd_pattern = re.compile(r"\bcwnd:(\d+)")
    acked_pattern = re.compile(r"\bbytes_acked:(\d+)")

    samples = []
    current_time = None
    candidates = []

    def save_sample():
        if current_time is not None and candidates:
            # Choose the connection with the largest bytes_acked.
            bytes_acked, cwnd = max(candidates)
            samples.append((current_time, cwnd))

    with open(path, errors="ignore") as f:
        for line in f:
            timestamp_match = timestamp_pattern.match(line)

            if timestamp_match:
                save_sample()
                current_time = float(timestamp_match.group(1))
                candidates = []
                continue

            cwnd_match = cwnd_pattern.search(line)

            if cwnd_match:
                cwnd = int(cwnd_match.group(1))
                acked_match = acked_pattern.search(line)

                if acked_match:
                    bytes_acked = int(acked_match.group(1))
                    candidates.append((bytes_acked, cwnd))

    save_sample()

    if not samples:
        return np.array([]), np.array([])

    start_time = samples[0][0]
    times = np.array([t - start_time for t, _ in samples])
    cwnd_values = np.array([c for _, c in samples])

    return times, cwnd_values


def sawtooth_periods(times, cwnd):
    """
    Time between consecutive cwnd back-offs for a loss-based flow.

    A back-off is a fall of more than 20% within 3 samples.  Back-offs
    closer than 1 s apart are the same event (cwnd falls over several
    samples), so only the first one is kept.  Slow start (t < 5 s) is
    ignored.
    """

    drops = []
    for i in range(3, len(cwnd)):
        if times[i] > 5 and cwnd[i] < 0.8 * cwnd[i - 3]:
            if not drops or times[i] - drops[-1] > 1.0:
                drops.append(times[i])
    return np.diff(drops)


def probe_rtt_dips(times, cwnd):
    """
    Start times and durations of BBR's ProbeRTT dips.

    During ProbeRTT BBR cuts cwnd to about 4 packets, so a sample with
    cwnd <= 6 (after the first 2 s) is inside a dip.
    """

    inside = (cwnd <= 6) & (times > 2)
    starts, durations, begin = [], [], None
    for t, flag in zip(times, inside):
        if flag and begin is None:
            begin = t
        elif not flag and begin is not None:
            starts.append(begin)
            durations.append(t - begin)
            begin = None
    return np.array(starts), np.array(durations)


def report_cycles():
    """
    Print cycle statistics quoted in the README: Reno and CUBIC sawtooth
    period over all five trials, and BBR ProbeRTT period and duration.
    """

    print("\nCycle statistics (all trials, t >= 5 s)")
    print("---------------------------------------")

    for algorithm in ("reno", "cubic"):
        periods = []
        for path in sorted(DATA_DIR.glob(f"e1_b1_{algorithm}_t*_ss.txt")):
            times, cwnd = parse_ss_file(path)
            periods.extend(sawtooth_periods(times, cwnd))
        print(
            f"{algorithm.upper()}: sawtooth period median = "
            f"{np.median(periods):.2f} s, mean = {np.mean(periods):.2f} s, "
            f"std = {np.std(periods):.2f} s (n = {len(periods)})"
        )

    start_gaps, durations = [], []
    for path in sorted(DATA_DIR.glob("e1_b1_bbr_t*_ss.txt")):
        times, cwnd = parse_ss_file(path)
        starts, widths = probe_rtt_dips(times, cwnd)
        start_gaps.extend(np.diff(starts))
        durations.extend(widths)
    print(
        f"BBR: ProbeRTT every {np.median(start_gaps):.2f} s, "
        f"lasting {np.median(durations):.2f} s "
        f"({100 * np.median(durations) / np.median(start_gaps):.1f}% of the time)"
    )


def analyze_throughput():
    print("\nThroughput results")
    print("------------------")

    means = []
    standard_deviations = []

    for algorithm in ALGORITHMS:
        values = []

        for path in sorted(DATA_DIR.glob(f"e1_b1_{algorithm}_t*.json")):
            throughput, retransmits = read_json_result(path)
            values.append(throughput)

            print(
                f"{path.name}: "
                f"{throughput:.2f} Mbps, "
                f"retransmits = {retransmits}"
            )

        mean = np.mean(values)
        std = np.std(values, ddof=1)

        means.append(mean)
        standard_deviations.append(std)

        print(
            f"{algorithm.upper()}: "
            f"mean = {mean:.2f} Mbps, "
            f"std = {std:.2f} Mbps"
        )

    plt.figure(figsize=(8, 5))
    plt.bar(
        [a.upper() for a in ALGORITHMS],
        means,
        yerr=standard_deviations,
        capsize=5
    )

    plt.ylabel("Throughput (Mbps)")
    plt.xlabel("TCP Congestion Control Algorithm")
    plt.title("E1: Mean Throughput with Error Bars")
    plt.grid(axis="y", alpha=0.3)
    plt.tight_layout()
    plt.savefig(PLOT_DIR / "throughput_mean_errorbars.png", dpi=200)
    plt.close()


def plot_cwnd():
    plt.figure(figsize=(10, 6))

    for algorithm in ALGORITHMS:
        path = DATA_DIR / f"e1_b1_{algorithm}_t1_ss.txt"
        times, cwnd = parse_ss_file(path)

        print(f"{algorithm.upper()}: {len(cwnd)} cwnd samples")

        if len(cwnd) > 0:
            plt.plot(times, cwnd, label=algorithm.upper(), linewidth=1)

    plt.xlabel("Time (seconds)")
    plt.ylabel("Congestion Window (packets)")
    plt.title("E1: cwnd(t) for Reno, CUBIC, and BBR")
    plt.legend()
    plt.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(PLOT_DIR / "cwnd_t1_comparison.png", dpi=200)
    plt.close()


if __name__ == "__main__":
    analyze_throughput()
    plot_cwnd()
    report_cycles()

    print("\nPlots created in:")
    print("plots/e1/")
