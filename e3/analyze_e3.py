#!/usr/bin/env python3

import csv
import json
import re
from decimal import Decimal
from pathlib import Path
from statistics import mean, stdev

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "e3"
PLOTS = ROOT / "plots" / "e3"

TRIALS = range(1, 6)
STEADY_START = 5.0
WINDOW_INTERVALS = 10  # 10 x 0.5-second intervals = 5 seconds


TIMESTAMP_RE = re.compile(r"^\s*(\d+\.\d+)\s*$")
SOCKET_RE = re.compile(
    r"^[A-Z][A-Z0-9-]*\s+\d+\s+\d+\s+(\S+)\s+(\S+)"
)

FIELD_PATTERNS = {
    "rtt": re.compile(r"\brtt:([\d.]+)/"),
    "bytes_acked": re.compile(r"\bbytes_acked:(\d+)\b"),
}


def read_last_json(path):
    """
    Read the last JSON object in a file.

    This also works if multiple iperf3 JSON objects were accidentally
    appended to the same file.
    """
    text = path.read_text(encoding="utf-8")
    decoder = json.JSONDecoder()

    position = 0
    documents = []

    while position < len(text):
        while position < len(text) and text[position].isspace():
            position += 1

        if position >= len(text):
            break

        document, position = decoder.raw_decode(text, position)
        documents.append(document)

    if not documents:
        raise ValueError(f"No JSON data found in {path}")

    return documents[-1]


def load_throughput(path):
    """
    Return a list of:

        (interval_start_time_seconds, throughput_Mbps)
    """
    data = read_last_json(path)
    intervals = []

    for interval in data["intervals"]:
        summary = interval["sum"]

        start_time = float(summary["start"])
        throughput_mbps = (
            float(summary["bits_per_second"]) / 1_000_000
        )

        intervals.append((start_time, throughput_mbps))

    if not intervals:
        raise ValueError(f"No iperf3 intervals found in {path}")

    return intervals


def load_rtt(path):
    """
    Parse an ss sampler file.

    The data socket is selected as the socket with the largest
    bytes_acked value. Returns:

        (seconds_since_first_data-socket_sample, RTT_ms)
    """
    samples = []
    current_socket = None

    with path.open(
        encoding="utf-8",
        errors="replace",
    ) as source:
        for line in source:
            timestamp_match = TIMESTAMP_RE.match(line)

            if timestamp_match:
                timestamp = Decimal(timestamp_match.group(1))
                samples.append((timestamp, {}))
                current_socket = None
                continue

            if not samples:
                continue

            socket_match = SOCKET_RE.match(line)

            if socket_match:
                socket_key = (
                    socket_match.group(1),
                    socket_match.group(2),
                )

                current_socket = samples[-1][1].setdefault(
                    socket_key,
                    {},
                )
                continue

            if current_socket is not None and line[:1].isspace():
                for field_name, pattern in FIELD_PATTERNS.items():
                    if field_name in current_socket:
                        continue

                    field_match = pattern.search(line)

                    if field_match:
                        value = field_match.group(1)

                        if field_name == "rtt":
                            current_socket[field_name] = float(value)
                        else:
                            current_socket[field_name] = int(value)

    if not samples:
        raise ValueError(f"No timestamp samples found in {path}")

    # Select the data socket using the largest bytes_acked value.
    maximum_bytes_acked = {}

    for _, sockets in samples:
        for socket_key, fields in sockets.items():
            bytes_acked = fields.get("bytes_acked", 0)

            maximum_bytes_acked[socket_key] = max(
                maximum_bytes_acked.get(socket_key, 0),
                bytes_acked,
            )

    if not maximum_bytes_acked:
        raise ValueError(f"No bytes_acked values found in {path}")

    data_socket = max(
        maximum_bytes_acked,
        key=maximum_bytes_acked.get,
    )

    rtt_points = []

    for timestamp, sockets in samples:
        fields = sockets.get(data_socket, {})

        if "rtt" in fields:
            rtt_points.append(
                (timestamp, fields["rtt"])
            )

    if not rtt_points:
        raise ValueError(
            f"No RTT values found for data socket in {path}"
        )

    first_timestamp = rtt_points[0][0]

    return [
        (
            float(timestamp - first_timestamp),
            rtt_ms,
        )
        for timestamp, rtt_ms in rtt_points
    ]


def calculate_steady_throughput(intervals):
    """
    Average throughput after the first five seconds.
    """
    values = [
        throughput
        for start_time, throughput in intervals
        if start_time >= STEADY_START
    ]

    if not values:
        raise ValueError(
            "No throughput intervals after the 5-second cutoff"
        )

    return mean(values)


def calculate_steady_rtt(rtt_samples):
    """
    Average measured RTT between 5 and 60 seconds.
    """
    values = [
        rtt
        for time_s, rtt in rtt_samples
        if STEADY_START <= time_s <= 60.0
    ]

    if not values:
        raise ValueError(
            "No RTT samples between 5 and 60 seconds"
        )

    return mean(values)


def calculate_jain_series(flow0, flow1):
    """
    Calculate Jain's fairness index using a sliding window
    of ten 0.5-second intervals.
    """
    count = min(len(flow0), len(flow1))

    if count < WINDOW_INTERVALS:
        raise ValueError(
            "Not enough intervals for a 5-second fairness window"
        )

    fairness_values = []

    for end_index in range(
        WINDOW_INTERVALS - 1,
        count,
    ):
        start_index = end_index - WINDOW_INTERVALS + 1

        flow0_values = [
            flow0[index][1]
            for index in range(start_index, end_index + 1)
        ]

        flow1_values = [
            flow1[index][1]
            for index in range(start_index, end_index + 1)
        ]

        x0 = mean(flow0_values)
        x1 = mean(flow1_values)

        denominator = 2 * (x0**2 + x1**2)

        if denominator == 0:
            fairness = 1.0
        else:
            fairness = (x0 + x1) ** 2 / denominator

        time_s = max(
            flow0[end_index][0],
            flow1[end_index][0],
        )

        fairness_values.append((time_s, fairness))

    return fairness_values


def sample_standard_deviation(values):
    if len(values) <= 1:
        return 0.0

    return stdev(values)


def get_trial_paths(algorithm, trial):
    folder = DATA / algorithm
    prefix = f"e3_d40_{algorithm}_t{trial}"

    return {
        "snd0_json": folder / f"{prefix}_snd0.json",
        "snd1_json": folder / f"{prefix}_snd1.json",
        "snd0_ss": folder / f"{prefix}_snd0_ss.txt",
        "snd1_ss": folder / f"{prefix}_snd1_ss.txt",
    }


def collect_results():
    results = []

    for algorithm in ("reno", "cubic"):
        for trial in TRIALS:
            paths = get_trial_paths(
                algorithm,
                trial,
            )

            missing_files = [
                str(path)
                for path in paths.values()
                if not path.exists()
            ]

            if missing_files:
                raise FileNotFoundError(
                    f"Missing files for {algorithm} trial {trial}:\n"
                    + "\n".join(missing_files)
                )

            flow0 = load_throughput(paths["snd0_json"])
            flow1 = load_throughput(paths["snd1_json"])

            rtt0_samples = load_rtt(paths["snd0_ss"])
            rtt1_samples = load_rtt(paths["snd1_ss"])

            x0 = calculate_steady_throughput(flow0)
            x1 = calculate_steady_throughput(flow1)

            rtt0 = calculate_steady_rtt(rtt0_samples)
            rtt1 = calculate_steady_rtt(rtt1_samples)

            fairness_series = calculate_jain_series(
                flow0,
                flow1,
            )

            steady_fairness = [
                fairness
                for time_s, fairness in fairness_series
                if time_s >= STEADY_START
            ]

            results.append(
                {
                    "algorithm": algorithm,
                    "trial": trial,
                    "x0": x0,
                    "x1": x1,
                    "rtt0": rtt0,
                    "rtt1": rtt1,
                    "throughput_ratio": x0 / x1,
                    "rtt_ratio": rtt1 / rtt0,
                    "jain_mean": mean(steady_fairness),
                    "jain_series": fairness_series,
                }
            )

    return results


def write_summary_csv(results):
    output_path = DATA / "e3_summary.csv"

    field_names = [
        "algorithm",
        "trial",
        "x0_mbps",
        "x1_mbps",
        "rtt0_ms",
        "rtt1_ms",
        "throughput_ratio_x0_over_x1",
        "rtt_ratio_rtt1_over_rtt0",
        "jain_mean",
    ]

    with output_path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as output:
        writer = csv.DictWriter(
            output,
            fieldnames=field_names,
        )

        writer.writeheader()

        for row in results:
            writer.writerow(
                {
                    "algorithm": row["algorithm"],
                    "trial": row["trial"],
                    "x0_mbps": f'{row["x0"]:.6f}',
                    "x1_mbps": f'{row["x1"]:.6f}',
                    "rtt0_ms": f'{row["rtt0"]:.6f}',
                    "rtt1_ms": f'{row["rtt1"]:.6f}',
                    "throughput_ratio_x0_over_x1": (
                        f'{row["throughput_ratio"]:.6f}'
                    ),
                    "rtt_ratio_rtt1_over_rtt0": (
                        f'{row["rtt_ratio"]:.6f}'
                    ),
                    "jain_mean": f'{row["jain_mean"]:.6f}',
                }
            )

    print(f"Saved {output_path}")


def plot_ratio_summary(results):
    algorithms = ["reno", "cubic"]
    positions = [0, 1]
    bar_width = 0.34

    fig, axis = plt.subplots(figsize=(8, 5))

    ratio_information = [
        (
            "throughput_ratio",
            "x0 / x1",
            "#4472c4",
            -bar_width / 2,
        ),
        (
            "rtt_ratio",
            "RTT1 / RTT0",
            "#ed7d31",
            bar_width / 2,
        ),
    ]

    for ratio_name, label, color, offset in ratio_information:
        averages = []
        deviations = []

        for algorithm in algorithms:
            values = [
                row[ratio_name]
                for row in results
                if row["algorithm"] == algorithm
            ]

            averages.append(mean(values))
            deviations.append(
                sample_standard_deviation(values)
            )

        axis.bar(
            [
                position + offset
                for position in positions
            ],
            averages,
            bar_width,
            yerr=deviations,
            capsize=4,
            label=label,
            color=color,
        )

    axis.set_xticks(
        positions,
        ["Reno", "CUBIC"],
    )

    axis.set_ylabel("Ratio")
    axis.set_title(
        "E3: throughput ratio versus measured RTT ratio"
    )
    axis.axhline(
        1,
        color="black",
        linewidth=0.8,
    )
    axis.grid(
        axis="y",
        alpha=0.3,
    )
    axis.legend()

    fig.tight_layout()

    output_path = PLOTS / "e3_ratio_summary.png"
    fig.savefig(output_path, dpi=200)
    plt.close(fig)

    print(f"Saved {output_path}")


def plot_throughput_summary(results):
    algorithms = ["reno", "cubic"]
    positions = [0, 1]
    bar_width = 0.34

    fig, axis = plt.subplots(figsize=(8, 5))

    throughput_information = [
        (
            "x0",
            "snd0 throughput",
            "#4472c4",
            -bar_width / 2,
        ),
        (
            "x1",
            "snd1 throughput",
            "#ed7d31",
            bar_width / 2,
        ),
    ]

    for field_name, label, color, offset in throughput_information:
        averages = []
        deviations = []

        for algorithm in algorithms:
            values = [
                row[field_name]
                for row in results
                if row["algorithm"] == algorithm
            ]

            averages.append(mean(values))
            deviations.append(
                sample_standard_deviation(values)
            )

        axis.bar(
            [
                position + offset
                for position in positions
            ],
            averages,
            bar_width,
            yerr=deviations,
            capsize=4,
            label=label,
            color=color,
        )

    axis.set_xticks(
        positions,
        ["Reno", "CUBIC"],
    )

    axis.set_ylabel("Throughput (Mbps)")
    axis.set_title("E3: mean throughput by sender")
    axis.grid(
        axis="y",
        alpha=0.3,
    )
    axis.legend()

    fig.tight_layout()

    output_path = PLOTS / "e3_throughput_summary.png"
    fig.savefig(output_path, dpi=200)
    plt.close(fig)

    print(f"Saved {output_path}")


def plot_fairness(results, algorithm):
    selected_results = [
        row
        for row in results
        if row["algorithm"] == algorithm
    ]

    shortest_series_length = min(
        len(row["jain_series"])
        for row in selected_results
    )

    times = [
        selected_results[0]["jain_series"][index][0]
        for index in range(shortest_series_length)
    ]

    values_at_each_time = []

    for index in range(shortest_series_length):
        values_at_each_time.append(
            [
                row["jain_series"][index][1]
                for row in selected_results
            ]
        )

    averages = [
        mean(values)
        for values in values_at_each_time
    ]

    deviations = [
        sample_standard_deviation(values)
        for values in values_at_each_time
    ]

    lower_bound = [
        max(0.0, average - deviation)
        for average, deviation in zip(
            averages,
            deviations,
        )
    ]

    upper_bound = [
        min(1.0, average + deviation)
        for average, deviation in zip(
            averages,
            deviations,
        )
    ]

    fig, axis = plt.subplots(figsize=(9, 5))

    for row in selected_results:
        trial_times = [
            time_s
            for time_s, _ in row["jain_series"][
                :shortest_series_length
            ]
        ]

        trial_values = [
            fairness
            for _, fairness in row["jain_series"][
                :shortest_series_length
            ]
        ]

        axis.plot(
            trial_times,
            trial_values,
            linewidth=0.7,
            alpha=0.35,
        )

    axis.plot(
        times,
        averages,
        color="#1f4e79",
        linewidth=2,
        label="Mean",
    )

    axis.fill_between(
        times,
        lower_bound,
        upper_bound,
        color="#5b9bd5",
        alpha=0.25,
        label="±1 standard deviation",
    )

    axis.axhline(
        1.0,
        color="black",
        linewidth=0.8,
        linestyle="--",
    )

    axis.set_ylim(0.45, 1.02)
    axis.set_xlabel("Time since flow start (seconds)")
    axis.set_ylabel("Jain fairness index")
    axis.set_title(
        f"E3: {algorithm.upper()} fairness over time"
    )
    axis.grid(alpha=0.3)
    axis.legend()

    fig.tight_layout()

    output_path = PLOTS / f"e3_jain_{algorithm}.png"
    fig.savefig(output_path, dpi=200)
    plt.close(fig)

    print(f"Saved {output_path}")


def print_results(results):
    print()
    print("Per-trial E3 results")
    print(
        "algorithm trial  "
        "x0 Mbps  x1 Mbps  "
        "RTT0 ms  RTT1 ms  "
        "x0/x1  RTT1/RTT0  Jain"
    )

    for row in results:
        print(
            f"{row['algorithm']:8} "
            f"{row['trial']:>5}  "
            f"{row['x0']:>8.2f} "
            f"{row['x1']:>8.2f} "
            f"{row['rtt0']:>8.2f} "
            f"{row['rtt1']:>8.2f} "
            f"{row['throughput_ratio']:>6.2f} "
            f"{row['rtt_ratio']:>10.2f} "
            f"{row['jain_mean']:>5.3f}"
        )

    print()
    print("Five-trial summaries")

    for algorithm in ("reno", "cubic"):
        selected = [
            row
            for row in results
            if row["algorithm"] == algorithm
        ]

        throughput_ratios = [
            row["throughput_ratio"]
            for row in selected
        ]

        rtt_ratios = [
            row["rtt_ratio"]
            for row in selected
        ]

        fairness_values = [
            row["jain_mean"]
            for row in selected
        ]

        print(
            f"{algorithm.upper()}: "
            f"x0/x1 = "
            f"{mean(throughput_ratios):.3f} "
            f"± "
            f"{sample_standard_deviation(throughput_ratios):.3f}; "
            f"RTT1/RTT0 = "
            f"{mean(rtt_ratios):.3f} "
            f"± "
            f"{sample_standard_deviation(rtt_ratios):.3f}; "
            f"J = "
            f"{mean(fairness_values):.3f} "
            f"± "
            f"{sample_standard_deviation(fairness_values):.3f}"
        )


def main():
    PLOTS.mkdir(
        parents=True,
        exist_ok=True,
    )

    results = collect_results()

    print_results(results)
    write_summary_csv(results)

    plot_ratio_summary(results)
    plot_throughput_summary(results)

    plot_fairness(results, "reno")
    plot_fairness(results, "cubic")


if __name__ == "__main__":
    main()
