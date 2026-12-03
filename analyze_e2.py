import json
import re
from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt


# Folder containing the E1 data.
# We reuse E1's buffer = 1 BDP data for E2.
E1_DIR = Path("data/e1")

# Folder containing the new E2 data for buffer = 0.1 and 4 BDP.
E2_DIR = Path("data/e2")

# Folder where all E2 plots will be saved.
PLOT_DIR = Path("plots/e2")
PLOT_DIR.mkdir(parents=True, exist_ok=True)


# The three TCP congestion control algorithms.
ALGORITHMS = ["reno", "cubic", "bbr"]


# Each tuple contains:
# 1. The buffer label shown in the report.
# 2. The filename prefix used for the raw data.
#
# Buffer = 1 BDP uses the data collected during E1.
CONFIGS = [
    ("0.1", "e2_b0.1"),
    ("1", "e1_b1"),
    ("4", "e2_b4"),
]


# Network constants from the experiment setup.
BOTTLENECK_MBPS = 50
RTT_MIN_MS = 20


def json_path(prefix, algorithm, trial):
    """
    Build the path to one iperf3 JSON file.

    Example:
    e2_b0.1 + reno + trial 1
    becomes:
    data/e2/e2_b0.1_reno_t1.json
    """

    # Buffer = 1 uses files stored in data/e1.
    if prefix == "e1_b1":
        directory = E1_DIR
    else:
        directory = E2_DIR

    return directory / f"{prefix}_{algorithm}_t{trial}.json"


def ss_path(prefix, algorithm, trial):
    """
    Build the path to one TCP sampler file.

    Example:
    data/e2/e2_b4_cubic_t3_ss.txt
    """

    if prefix == "e1_b1":
        directory = E1_DIR
    else:
        directory = E2_DIR

    return directory / f"{prefix}_{algorithm}_t{trial}_ss.txt"


def read_throughput(path):
    """
    Read the final sender throughput from an iperf3 JSON file.

    iperf3 stores throughput in bits per second.
    We divide by 1,000,000 to convert it to Mbps.
    """

    # Open and decode the JSON file.
    with open(path) as f:
        data = json.load(f)

    # The final sender summary contains bits_per_second.
    result = data["end"]["sum_sent"]

    # Convert bits per second to megabits per second.
    throughput_mbps = result["bits_per_second"] / 1_000_000

    return throughput_mbps


def parse_ss_file(path):
    """
    Read TCP information from one sampler file.

    The sampler file contains repeated sections:
    - a timestamp
    - one or more TCP socket records
    - cwnd
    - bytes_acked
    - rtt

    iperf3 creates more than one socket.
    We choose the socket with the largest bytes_acked value,
    because that is the actual data connection.
    """

    # A timestamp line contains only a decimal number.
    timestamp_pattern = re.compile(r"^\s*(\d+\.\d+)\s*$")

    # Extract bytes_acked from an ss line.
    acked_pattern = re.compile(r"\bbytes_acked:(\d+)")

    # Extract the first RTT value from rtt:min/variance.
    # Example: rtt:20.05/10.025
    rtt_pattern = re.compile(r"\brtt:(\d+(?:\.\d+)?)/")

    # Extract cwnd from an ss line.
    # Example: cwnd:42
    cwnd_pattern = re.compile(r"\bcwnd:(\d+)")

    # Each saved sample will contain:
    # timestamp, RTT, and cwnd.
    samples = []

    # The current timestamp being processed.
    current_time = None

    # There may be multiple socket records for one timestamp.
    candidates = []

    def save_sample():
        """
        Save the best socket record for the current timestamp.

        The socket with the largest bytes_acked is selected
        as the data connection.
        """

        if current_time is not None and candidates:
            selected = max(candidates, key=lambda item: item[0])

            bytes_acked, rtt, cwnd = selected

            samples.append((current_time, rtt, cwnd))

    # Read the sampler file line by line.
    with open(path, errors="ignore") as f:
        for line in f:
            timestamp_match = timestamp_pattern.match(line)

            # A new timestamp means the previous sample is finished.
            if timestamp_match:
                save_sample()

                current_time = float(timestamp_match.group(1))
                candidates = []

                continue

            # Try to find TCP values on this line.
            acked_match = acked_pattern.search(line)
            rtt_match = rtt_pattern.search(line)
            cwnd_match = cwnd_pattern.search(line)

            # Only use lines containing all required values.
            if acked_match and rtt_match and cwnd_match:
                bytes_acked = int(acked_match.group(1))
                rtt = float(rtt_match.group(1))
                cwnd = int(cwnd_match.group(1))

                candidates.append((bytes_acked, rtt, cwnd))

    # Save the final sample in the file.
    save_sample()

    # If no valid samples were found, return empty arrays.
    if not samples:
        return np.array([]), np.array([]), np.array([])

    # Convert absolute timestamps into elapsed time.
    first_time = samples[0][0]

    times = np.array([
        item[0] - first_time
        for item in samples
    ])

    # Extract RTT values.
    rtts = np.array([
        item[1]
        for item in samples
    ])

    # Extract congestion window values.
    cwnds = np.array([
        item[2]
        for item in samples
    ])

    return times, rtts, cwnds


def steady_state_mean(values, times):
    """
    Compute the average after the first 5 seconds.

    The first 5 seconds may include TCP slow start,
    so E2 uses the steady-state portion of the experiment.
    """

    # Ignore samples before 5 seconds.
    steady_state = times >= 5

    # Use the filtered samples if they exist.
    if np.any(steady_state):
        return np.mean(values[steady_state])

    # Otherwise, use all samples as a fallback.
    return np.mean(values)


def collect_results():
    """
    Read every JSON and sampler file.

    The function stores throughput, RTT, and queueing delay
    for every algorithm, buffer size, and trial.
    """

    results = {}

    # Process buffer sizes 0.1, 1, and 4 BDP.
    for buffer_label, prefix in CONFIGS:
        results[buffer_label] = {}

        # Process Reno, CUBIC, and BBR.
        for algorithm in ALGORITHMS:
            throughputs = []
            rtts = []
            queue_delays = []

            # Each configuration has five trials.
            for trial in range(1, 6):
                json_file = json_path(prefix, algorithm, trial)
                ss_file = ss_path(prefix, algorithm, trial)

                # Read throughput from the JSON file.
                throughputs.append(
                    read_throughput(json_file)
                )

                # Read RTT values from the sampler file.
                times, sample_rtts, _ = parse_ss_file(ss_file)

                # Calculate the average steady-state RTT.
                mean_rtt = steady_state_mean(
                    sample_rtts,
                    times
                )

                # Queueing delay = measured RTT - minimum RTT.
                #
                # If the result is slightly negative because of
                # measurement noise, use zero instead.
                mean_queueing_delay = max(
                    0,
                    mean_rtt - RTT_MIN_MS
                )

                rtts.append(mean_rtt)
                queue_delays.append(mean_queueing_delay)

            # Store all five trial values.
            results[buffer_label][algorithm] = {
                "throughput": np.array(throughputs),
                "rtt": np.array(rtts),
                "queue_delay": np.array(queue_delays),
            }

    return results


def print_results(results):
    """
    Print the average and standard deviation
    for every buffer and algorithm.
    """

    print("\nE2 Results")
    print("==========")

    for buffer_label in ["0.1", "1", "4"]:
        print(f"\nBuffer = {buffer_label} BDP")

        for algorithm in ALGORITHMS:
            data = results[buffer_label][algorithm]

            # Calculate throughput statistics.
            throughput_mean = np.mean(data["throughput"])
            throughput_std = np.std(
                data["throughput"],
                ddof=1
            )

            # Calculate RTT statistics.
            rtt_mean = np.mean(data["rtt"])
            rtt_std = np.std(
                data["rtt"],
                ddof=1
            )

            # Calculate queueing-delay statistics.
            queue_mean = np.mean(data["queue_delay"])
            queue_std = np.std(
                data["queue_delay"],
                ddof=1
            )

            # Link utilization is throughput divided by capacity.
            utilization = (
                100 * throughput_mean / BOTTLENECK_MBPS
            )

            print(
                f"{algorithm.upper()}: "
                f"throughput = "
                f"{throughput_mean:.2f} +/- "
                f"{throughput_std:.2f} Mbps, "
                f"RTT = "
                f"{rtt_mean:.2f} +/- "
                f"{rtt_std:.2f} ms, "
                f"queueing delay = "
                f"{queue_mean:.2f} +/- "
                f"{queue_std:.2f} ms, "
                f"utilization = "
                f"{utilization:.2f}%"
            )


def plot_throughput(results):
    """
    Create a grouped bar chart showing throughput
    for each algorithm and buffer size.

    Error bars represent the standard deviation
    across the five trials.
    """

    buffers = ["0.1", "1", "4"]

    # Create x-axis positions.
    x = np.arange(len(buffers))

    # Width of each bar.
    width = 0.25

    plt.figure(figsize=(9, 5))

    for index, algorithm in enumerate(ALGORITHMS):
        means = []
        stds = []

        for buffer_label in buffers:
            values = results[buffer_label][algorithm]["throughput"]

            means.append(np.mean(values))
            stds.append(np.std(values, ddof=1))

        # Draw bars with standard-deviation error bars.
        plt.bar(
            x + (index - 1) * width,
            means,
            width,
            yerr=stds,
            capsize=4,
            label=algorithm.upper()
        )

    plt.xticks(
        x,
        ["0.1 BDP", "1 BDP", "4 BDP"]
    )

    plt.ylabel("Throughput (Mbps)")
    plt.xlabel("Buffer size")
    plt.title("E2: Throughput vs. Buffer Size")
    plt.legend()
    plt.grid(axis="y", alpha=0.3)
    plt.tight_layout()

    plt.savefig(
        PLOT_DIR / "throughput_vs_buffer.png",
        dpi=200
    )

    plt.close()


def plot_queueing_delay(results):
    """
    Create a line chart showing queueing delay
    as the buffer size changes.
    """

    buffers = ["0.1", "1", "4"]

    plt.figure(figsize=(9, 5))

    for algorithm in ALGORITHMS:
        means = []
        stds = []

        for buffer_label in buffers:
            values = results[buffer_label][algorithm]["queue_delay"]

            means.append(np.mean(values))
            stds.append(np.std(values, ddof=1))

        # Plot mean queueing delay with error bars.
        plt.errorbar(
            buffers,
            means,
            yerr=stds,
            marker="o",
            capsize=4,
            label=algorithm.upper()
        )

    plt.xticks(
        range(3),
        ["0.1 BDP", "1 BDP", "4 BDP"]
    )

    plt.xlabel("Buffer size")
    plt.ylabel("Queueing delay (ms)")
    plt.title("E2: Queueing Delay vs. Buffer Size")
    plt.legend()
    plt.grid(alpha=0.3)
    plt.tight_layout()

    plt.savefig(
        PLOT_DIR / "queueing_delay_vs_buffer.png",
        dpi=200
    )

    plt.close()


def plot_utilization(results):
    """
    Create a line chart showing link utilization.

    Utilization is calculated as:

        throughput / bottleneck capacity * 100
    """

    buffers = ["0.1", "1", "4"]

    plt.figure(figsize=(9, 5))

    for algorithm in ALGORITHMS:
        means = []
        stds = []

        for buffer_label in buffers:
            values = results[buffer_label][algorithm]["throughput"]

            # Convert throughput to utilization percentage.
            means.append(
                100 * np.mean(values) / BOTTLENECK_MBPS
            )

            stds.append(
                100 * np.std(values, ddof=1)
                / BOTTLENECK_MBPS
            )

        plt.errorbar(
            buffers,
            means,
            yerr=stds,
            marker="o",
            capsize=4,
            label=algorithm.upper()
        )

    plt.xticks(
        range(3),
        ["0.1 BDP", "1 BDP", "4 BDP"]
    )

    plt.xlabel("Buffer size")
    plt.ylabel("Link utilization (%)")
    plt.title("E2: Link Utilization vs. Buffer Size")
    plt.ylim(0, 105)
    plt.legend()
    plt.grid(alpha=0.3)
    plt.tight_layout()

    plt.savefig(
        PLOT_DIR / "utilization_vs_buffer.png",
        dpi=200
    )

    plt.close()


# This is the main part of the program.
# It runs all analysis steps in order.
if __name__ == "__main__":

    # Read all raw E2 data.
    results = collect_results()

    # Print means, standard deviations, RTT,
    # queueing delay, and utilization.
    print_results(results)

    # Generate all three plots.
    plot_throughput(results)
    plot_queueing_delay(results)
    plot_utilization(results)

    print("\nPlots created in plots/e2/")
