#!/usr/bin/env python3
"""Analyze E4: BBR on snd0 versus CUBIC on snd1.

Expected data layout:

  data/e4/b0.1/e4_b0.1_bbr_cubic_t1_snd0.json
  data/e4/b0.1/e4_b0.1_bbr_cubic_t1_snd1.json
  data/e4/b1/e4_b1_bbr_cubic_t1_snd0.json
  data/e4/b4/e4_b4_bbr_cubic_t1_snd1.json

The script calculates steady-state throughput after five seconds,
throughput shares, Jain fairness, five-trial means and standard deviations,
and writes CSV and PNG outputs.
"""

import csv
import json
from pathlib import Path
from statistics import mean, stdev

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "e4"
PLOTS = ROOT / "plots" / "e4"

BUFFERS = ["0.1", "1", "4"]
TRIALS = range(1, 6)
STEADY_START = 5.0
WINDOW_INTERVALS = 10  # ten 0.5-second intervals = five seconds


def read_last_json(path):
    """Read the final JSON object, including files with appended runs."""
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


def load_intervals(path):
    """Return [(interval_start_seconds, throughput_Mbps)]."""
    data = read_last_json(path)
    intervals = []

    for interval in data.get("intervals", []):
        summary = interval["sum"]
        intervals.append(
            (
                float(summary["start"]),
                float(summary["bits_per_second"]) / 1_000_000,
            )
        )

    if not intervals:
        raise ValueError(f"No iperf3 intervals found in {path}")

    return intervals


def steady_throughput(intervals):
    values = [
        throughput
        for start_time, throughput in intervals
        if start_time >= STEADY_START
    ]

    if not values:
        raise ValueError("No throughput intervals after five seconds")

    return mean(values)


def jain_index(x0, x1):
    denominator = 2 * (x0**2 + x1**2)

    if denominator == 0:
        return 1.0

    return (x0 + x1) ** 2 / denominator


def sliding_jain(flow0, flow1):
    """Return [(time_seconds, Jain_index)] using 5-second windows."""
    count = min(len(flow0), len(flow1))

    if count < WINDOW_INTERVALS:
        raise ValueError("Not enough intervals for a five-second window")

    values = []

    for end in range(WINDOW_INTERVALS - 1, count):
        start = end - WINDOW_INTERVALS + 1

        x0 = mean(
            flow0[index][1]
            for index in range(start, end + 1)
        )

        x1 = mean(
            flow1[index][1]
            for index in range(start, end + 1)
        )

        time_s = max(flow0[end][0], flow1[end][0])
        values.append((time_s, jain_index(x0, x1)))

    return values


def sample_sd(values):
    return stdev(values) if len(values) > 1 else 0.0


def trial_paths(buffer_value, trial):
    folder = DATA / f"b{buffer_value}"
    prefix = f"e4_b{buffer_value}_bbr_cubic_t{trial}"

    return {
        "snd0": folder / f"{prefix}_snd0.json",
        "snd1": folder / f"{prefix}_snd1.json",
    }


def collect_results():
    results = []

    for buffer_value in BUFFERS:
        for trial in TRIALS:
            paths = trial_paths(buffer_value, trial)
            missing = [
                str(path)
                for path in paths.values()
                if not path.exists()
            ]

            if missing:
                raise FileNotFoundError(
                    f"Missing files for buffer {buffer_value}, trial {trial}:\n"
                    + "\n".join(missing)
                )

            flow0 = load_intervals(paths["snd0"])
            flow1 = load_intervals(paths["snd1"])

            x0 = steady_throughput(flow0)
            x1 = steady_throughput(flow1)
            total = x0 + x1

            share0 = x0 / total
            share1 = x1 / total

            fairness = jain_index(x0, x1)
            fairness_series = sliding_jain(flow0, flow1)

            steady_window_fairness = [
                value
                for time_s, value in fairness_series
                if time_s >= STEADY_START
            ]

            results.append(
                {
                    "buffer": buffer_value,
                    "trial": trial,
                    "x0": x0,
                    "x1": x1,
                    "share0": share0,
                    "share1": share1,
                    "jain": fairness,
                    "jain_window_mean": mean(steady_window_fairness),
                    "jain_series": fairness_series,
                }
            )

    return results


def write_csv(results):
    output_path = DATA / "e4_summary.csv"

    fields = [
        "buffer_bdp",
        "trial",
        "bbr_throughput_mbps",
        "cubic_throughput_mbps",
        "bbr_share",
        "cubic_share",
        "jain_from_steady_means",
        "jain_sliding_window_mean",
    ]

    with output_path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()

        for row in results:
            writer.writerow(
                {
                    "buffer_bdp": row["buffer"],
                    "trial": row["trial"],
                    "bbr_throughput_mbps": f'{row["x0"]:.6f}',
                    "cubic_throughput_mbps": f'{row["x1"]:.6f}',
                    "bbr_share": f'{row["share0"]:.6f}',
                    "cubic_share": f'{row["share1"]:.6f}',
                    "jain_from_steady_means": f'{row["jain"]:.6f}',
                    "jain_sliding_window_mean": (
                        f'{row["jain_window_mean"]:.6f}'
                    ),
                }
            )

    print(f"Saved {output_path}")


def summarize(results, field):
    summary = {}

    for buffer_value in BUFFERS:
        values = [
            row[field]
            for row in results
            if row["buffer"] == buffer_value
        ]

        summary[buffer_value] = {
            "mean": mean(values),
            "sd": sample_sd(values),
        }

    return summary


def plot_share_summary(results):
    bbr = summarize(results, "share0")
    cubic = summarize(results, "share1")

    positions = list(range(len(BUFFERS)))
    width = 0.34

    fig, axis = plt.subplots(figsize=(8, 5))

    axis.bar(
        [position - width / 2 for position in positions],
        [bbr[value]["mean"] for value in BUFFERS],
        width,
        yerr=[bbr[value]["sd"] for value in BUFFERS],
        capsize=4,
        label="BBR (`snd0`)",
        color="#4472c4",
    )

    axis.bar(
        [position + width / 2 for position in positions],
        [cubic[value]["mean"] for value in BUFFERS],
        width,
        yerr=[cubic[value]["sd"] for value in BUFFERS],
        capsize=4,
        label="CUBIC (`snd1`)",
        color="#ed7d31",
    )

    axis.set_xticks(
        positions,
        [f"{value} BDP" for value in BUFFERS],
    )
    axis.set_ylim(0, 1)
    axis.set_ylabel("Throughput share")
    axis.set_title("E4: BBR and CUBIC throughput shares")
    axis.grid(axis="y", alpha=0.3)
    axis.legend()

    fig.tight_layout()
    output_path = PLOTS / "e4_throughput_share.png"
    fig.savefig(output_path, dpi=200)
    plt.close(fig)

    print(f"Saved {output_path}")


def plot_throughput_summary(results):
    bbr = summarize(results, "x0")
    cubic = summarize(results, "x1")

    positions = list(range(len(BUFFERS)))
    width = 0.34

    fig, axis = plt.subplots(figsize=(8, 5))

    axis.bar(
        [position - width / 2 for position in positions],
        [bbr[value]["mean"] for value in BUFFERS],
        width,
        yerr=[bbr[value]["sd"] for value in BUFFERS],
        capsize=4,
        label="BBR (`snd0`)",
        color="#4472c4",
    )

    axis.bar(
        [position + width / 2 for position in positions],
        [cubic[value]["mean"] for value in BUFFERS],
        width,
        yerr=[cubic[value]["sd"] for value in BUFFERS],
        capsize=4,
        label="CUBIC (`snd1`)",
        color="#ed7d31",
    )

    axis.set_xticks(
        positions,
        [f"{value} BDP" for value in BUFFERS],
    )
    axis.set_ylabel("Throughput (Mbps)")
    axis.set_title("E4: BBR and CUBIC throughput")
    axis.grid(axis="y", alpha=0.3)
    axis.legend()

    fig.tight_layout()
    output_path = PLOTS / "e4_throughput_summary.png"
    fig.savefig(output_path, dpi=200)
    plt.close(fig)

    print(f"Saved {output_path}")


def plot_jain_summary(results):
    fairness = summarize(results, "jain")
    positions = list(range(len(BUFFERS)))

    fig, axis = plt.subplots(figsize=(8, 5))

    axis.bar(
        positions,
        [fairness[value]["mean"] for value in BUFFERS],
        yerr=[fairness[value]["sd"] for value in BUFFERS],
        capsize=4,
        color="#70ad47",
    )

    axis.set_xticks(
        positions,
        [f"{value} BDP" for value in BUFFERS],
    )
    axis.set_ylim(0.5, 1.02)
    axis.set_ylabel("Jain fairness index")
    axis.set_title("E4: Jain fairness by buffer size")
    axis.axhline(1.0, color="black", linewidth=0.8, linestyle="--")
    axis.grid(axis="y", alpha=0.3)

    fig.tight_layout()
    output_path = PLOTS / "e4_jain_summary.png"
    fig.savefig(output_path, dpi=200)
    plt.close(fig)

    print(f"Saved {output_path}")


def plot_jain_over_time(results):
    fig, axes = plt.subplots(
        len(BUFFERS),
        1,
        sharex=True,
        figsize=(9, 8),
    )

    for axis, buffer_value in zip(axes, BUFFERS):
        selected = [
            row
            for row in results
            if row["buffer"] == buffer_value
        ]

        shortest_length = min(
            len(row["jain_series"])
            for row in selected
        )

        times = [
            selected[0]["jain_series"][index][0]
            for index in range(shortest_length)
        ]

        values_by_time = [
            [
                row["jain_series"][index][1]
                for row in selected
            ]
            for index in range(shortest_length)
        ]

        averages = [mean(values) for values in values_by_time]
        deviations = [
            sample_sd(values)
            for values in values_by_time
        ]

        lower = [
            max(0.0, average - deviation)
            for average, deviation in zip(averages, deviations)
        ]

        upper = [
            min(1.0, average + deviation)
            for average, deviation in zip(averages, deviations)
        ]

        for row in selected:
            trial_values = [
                value
                for _, value in row["jain_series"][:shortest_length]
            ]
            axis.plot(
                times,
                trial_values,
                linewidth=0.7,
                alpha=0.3,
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
            lower,
            upper,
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
        axis.set_ylabel(f"{buffer_value} BDP")
        axis.grid(alpha=0.3)
        axis.legend(loc="lower left")

    axes[-1].set_xlabel("Time since flow start (seconds)")
    fig.suptitle("E4: Jain fairness over time")
    fig.tight_layout()

    output_path = PLOTS / "e4_jain_over_time.png"
    fig.savefig(output_path, dpi=200)
    plt.close(fig)

    print(f"Saved {output_path}")


def print_results(results):
    print()
    print(
        "buffer trial  BBR Mbps  CUBIC Mbps  "
        "BBR share  CUBIC share  Jain"
    )

    for row in results:
        print(
            f"{row['buffer']:>6} {row['trial']:>5}  "
            f"{row['x0']:>8.2f}  "
            f"{row['x1']:>10.2f}  "
            f"{row['share0']:>9.3f}  "
            f"{row['share1']:>11.3f}  "
            f"{row['jain']:>5.3f}"
        )

    print()
    print("Five-trial summaries")

    for buffer_value in BUFFERS:
        selected = [
            row
            for row in results
            if row["buffer"] == buffer_value
        ]

        for field, label in [
            ("x0", "BBR throughput"),
            ("x1", "CUBIC throughput"),
            ("share0", "BBR share"),
            ("share1", "CUBIC share"),
            ("jain", "Jain fairness"),
        ]:
            values = [row[field] for row in selected]
            print(
                f"buf {buffer_value:>3} {label:16}: "
                f"{mean(values):.3f} ± {sample_sd(values):.3f}"
            )

        print()


def main():
    PLOTS.mkdir(parents=True, exist_ok=True)

    results = collect_results()
    print_results(results)
    write_csv(results)

    plot_share_summary(results)
    plot_throughput_summary(results)
    plot_jain_summary(results)
    plot_jain_over_time(results)


if __name__ == "__main__":
    main()
