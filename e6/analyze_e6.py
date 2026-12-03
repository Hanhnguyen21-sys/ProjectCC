#!/usr/bin/env python3
"""E6: analyze fairness between two equal-RTT TCP flows.

Expected files:
  data/e6/<algorithm>/t<trial>_snd0.json
  data/e6/<algorithm>/t<trial>_snd1.json

Each JSON file contains 0.5-second iperf3 throughput intervals. Intervals
starting before 5 seconds are excluded from steady-state summaries so that
slow start does not dominate the results.

The script calculates:
  - mean throughput and standard deviation for each sender;
  - each flow's average throughput share;
  - Jain's fairness index;
  - a sliding 5-second Jain index using ten 0.5-second intervals.

Outputs:
  data/e6/e6_summary.csv
  plots/e6/e6_<algorithm>_throughput.png
  plots/e6/e6_<algorithm>_jain.png

Usage:
  python3 e6/analyze_e6.py | tee data/e6/e6_analysis.txt
"""
import argparse
import csv
import json
from pathlib import Path
from statistics import mean, stdev

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parent.parent
ALGORITHMS = ("reno", "cubic", "bbr")
TRIALS = range(1, 6)
STEADY_START = 5.0
WINDOW = 10  # ten 0.5-second intervals = a 5-second window


def load_intervals(path):
    """Return (start time, Mbps) pairs from one iperf3 JSON file."""
    data = json.loads(path.read_text())
    if data.get("error") or not data.get("intervals"):
        raise ValueError(f"Invalid iperf3 result: {path}")
    return [(item["sum"]["start"],
             item["sum"]["bits_per_second"] / 1e6)
            for item in data["intervals"]]


def jain(x0, x1):
    """Compute Jain's fairness index for two nonnegative throughputs."""
    total = x0 + x1
    if total == 0:
        return 0.0
    return total * total / (2 * (x0 * x0 + x1 * x1))


def align(a, b):
    """Align two flows by interval number, not exact timestamp.

    The two iperf3 clients start a few microseconds apart, so their JSON
    interval timestamps are not exactly identical. Matching timestamps with
    dictionary keys would therefore discard almost every interval. Since both
    flows use the same 0.5-second interval length and run for the same 60
    seconds, matching by interval position is the correct alignment.
    """
    count = min(len(a), len(b))
    return [((a[i][0] + b[i][0]) / 2, a[i][1], b[i][1])
            for i in range(count)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data" / "e6")
    ap.add_argument("--plot-dir", type=Path, default=ROOT / "plots" / "e6")
    ap.add_argument("--summary", type=Path,
                    default=ROOT / "data" / "e6" / "e6_summary.csv")
    args = ap.parse_args()
    args.plot_dir.mkdir(parents=True, exist_ok=True)

    summary_rows = []
    for algorithm in ALGORITHMS:
        folder = args.data_dir / algorithm
        all_trial_series = []
        for trial in TRIALS:
            snd0 = load_intervals(folder / f"t{trial}_snd0.json")
            snd1 = load_intervals(folder / f"t{trial}_snd1.json")
            aligned = align(snd0, snd1)
            steady = [(t, x0, x1) for t, x0, x1 in aligned
                      if t >= STEADY_START]
            if not steady:
                raise ValueError(f"No steady-state intervals for {algorithm} t{trial}")

            x0 = mean(row[1] for row in steady)
            x1 = mean(row[2] for row in steady)
            total = x0 + x1
            summary_rows.append({
                "algorithm": algorithm,
                "trial": trial,
                "snd0_mbps": x0,
                "snd1_mbps": x1,
                "snd0_share": x0 / total,
                "snd1_share": x1 / total,
                "jain": jain(x0, x1),
            })

            # Calculate Jain fairness in each sliding five-second window.
            times, fairness = [], []
            for i in range(WINDOW - 1, len(steady)):
                window = steady[i - WINDOW + 1:i + 1]
                w0 = mean(row[1] for row in window)
                w1 = mean(row[2] for row in window)
                times.append(steady[i][0])
                fairness.append(jain(w0, w1))
            all_trial_series.append((trial, steady, times, fairness))

        # Plot mean throughput for the two senders, with trial SD error bars.
        throughput_times = [t for t, _, _ in all_trial_series[0][1]]
        x0_series = [[row[1] for row in trial[1]] for trial in all_trial_series]
        x1_series = [[row[2] for row in trial[1]] for trial in all_trial_series]
        n = min(map(len, x0_series + x1_series))
        times = throughput_times[:n]
        mean0 = [mean(series[i] for series in x0_series) for i in range(n)]
        mean1 = [mean(series[i] for series in x1_series) for i in range(n)]
        sd0 = [stdev(series[i] for series in x0_series) for i in range(n)]
        sd1 = [stdev(series[i] for series in x1_series) for i in range(n)]

        fig, ax = plt.subplots(figsize=(9, 5), dpi=160)
        ax.plot(times, mean0, label="snd0", color="tab:blue")
        ax.fill_between(times, [x - s for x, s in zip(mean0, sd0)],
                        [x + s for x, s in zip(mean0, sd0)], alpha=.2,
                        color="tab:blue")
        ax.plot(times, mean1, label="snd1", color="tab:orange")
        ax.fill_between(times, [x - s for x, s in zip(mean1, sd1)],
                        [x + s for x, s in zip(mean1, sd1)], alpha=.2,
                        color="tab:orange")
        ax.set_title(f"E6 - {algorithm.upper()}: equal-RTT throughput")
        ax.set_xlabel("Time (s)")
        ax.set_ylabel("Throughput (Mbps)")
        ax.grid(True, alpha=.25)
        ax.legend()
        fig.tight_layout()
        fig.savefig(args.plot_dir / f"e6_{algorithm}_throughput.png")
        plt.close(fig)

        # Plot the sliding Jain fairness index for every trial.
        fig, ax = plt.subplots(figsize=(9, 5), dpi=160)
        for trial, _, times, fairness in all_trial_series:
            ax.plot(times, fairness, alpha=.7, label=f"trial {trial}")
        ax.axhline(1.0, color="black", linestyle="--", linewidth=.9,
                   label="perfect fairness")
        ax.set_title(f"E6 - {algorithm.upper()}: Jain fairness")
        ax.set_xlabel("Time (s)")
        ax.set_ylabel("Jain's fairness index")
        ax.set_ylim(.45, 1.02)
        ax.grid(True, alpha=.25)
        ax.legend()
        fig.tight_layout()
        fig.savefig(args.plot_dir / f"e6_{algorithm}_jain.png")
        plt.close(fig)

    with args.summary.open("w", newline="") as f:
        fields = list(summary_rows[0])
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(summary_rows)

    print("algorithm  snd0 Mbps  snd1 Mbps  snd0 share  snd1 share  Jain")
    for algorithm in ALGORITHMS:
        rows = [r for r in summary_rows if r["algorithm"] == algorithm]
        x0 = [r["snd0_mbps"] for r in rows]
        x1 = [r["snd1_mbps"] for r in rows]
        j = [r["jain"] for r in rows]
        print(f"{algorithm:9s} {mean(x0):8.2f} +/- {stdev(x0):.2f} "
              f"{mean(x1):8.2f} +/- {stdev(x1):.2f} "
              f"{mean(r['snd0_share'] for r in rows):10.3f} "
              f"{mean(r['snd1_share'] for r in rows):10.3f} "
              f"{mean(j):.3f}")
    print(f"Saved {args.summary}")


if __name__ == "__main__":
    main()
