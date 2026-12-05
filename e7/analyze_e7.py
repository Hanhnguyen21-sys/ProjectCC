#!/usr/bin/env python3
"""E7: analyze a toy UDP congestion-controlled flow competing with TCP CUBIC.

Expected files:
  data/e7/t<trial>_udp.json
  data/e7/t<trial>_cubic.json
  data/e7/t<trial>_receiver.json

The UDP sender records time-series samples containing throughput, congestion
window size, in-flight packets, RTT, and detected losses. The CUBIC sender
records 0.5-second iperf3 throughput intervals. Samples and intervals starting
before 5 seconds are excluded from steady-state summaries so that startup
behavior does not dominate the results.

The script calculates:
  - mean steady-state throughput for the UDP and CUBIC flows;
  - each flow's average throughput share;
  - Jain's fairness index;
  - UDP packet losses;
  - UDP smoothed RTT;
  - UDP average congestion-window size.

Outputs:
  data/e7/e7_summary.csv
  data/e7/e7_analysis.txt
  plots/e7/e7_trial<trial>.png

Usage:
  python3 e7/analyze_e7.py | tee data/e7/e7_analysis.txt
"""
import argparse
import csv
import json
from pathlib import Path
from statistics import mean, stdev

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_udp(path):
    """Load UDP results and keep steady-state samples."""
    data = json.loads(path.read_text())

    samples = [
        sample
        for sample in data["samples"]
        if sample["time_s"] >= 5
    ]

    if not samples:
        raise ValueError(
            f"No UDP steady-state samples in {path}"
        )

    return data, samples


def load_cubic(path):
    """Load CUBIC throughput intervals."""
    data = json.loads(path.read_text())

    rates = [
        interval["sum"]["bits_per_second"] / 1_000_000
        for interval in data["intervals"]
        if interval["sum"].get("start", 0) >= 5
    ]

    if not rates:
        raise ValueError(
            f"No CUBIC intervals in {path}"
        )

    return data, rates


def jain_fairness(first, second):
    """Calculate Jain's fairness index for two flows."""
    total = first + second

    if total == 0:
        return 0.0

    return (
        total ** 2
        / (2 * (first ** 2 + second ** 2))
    )


def mean_and_error(values):
    """Return mean and standard deviation."""
    if len(values) == 1:
        return mean(values), 0.0

    return mean(values), stdev(values)


def main():
    """Read E7 files, write summary CSV, and create plots."""
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--data-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "e7"
    )

    parser.add_argument(
        "--plot-dir",
        type=Path,
        default=PROJECT_ROOT / "plots" / "e7"
    )

    args = parser.parse_args()
    args.plot_dir.mkdir(parents=True, exist_ok=True)

    rows = []

    for trial in range(1, 6):
        udp_path = args.data_dir / f"t{trial}_udp.json"
        cubic_path = args.data_dir / f"t{trial}_cubic.json"

        udp_data, udp_samples = load_udp(udp_path)
        _, cubic_rates = load_cubic(cubic_path)

        udp_rates = [
            sample["throughput_mbps"]
            for sample in udp_samples
        ]

        udp_mbps = mean(udp_rates)
        cubic_mbps = mean(cubic_rates)

        total = udp_mbps + cubic_mbps

        rtt_values = [
            sample["srtt_ms"]
            for sample in udp_samples
            if sample["srtt_ms"] is not None
        ]

        row = {
            "trial": trial,
            "udp_mbps": udp_mbps,
            "cubic_mbps": cubic_mbps,
            "udp_share": udp_mbps / total,
            "cubic_share": cubic_mbps / total,
            "jain": jain_fairness(
                udp_mbps,
                cubic_mbps
            ),
            "udp_losses": udp_data.get(
                "losses",
                0
            ),
            "udp_rtt_ms": (
                mean(rtt_values)
                if rtt_values
                else 0.0
            ),
            "udp_cwnd": mean(
                sample["cwnd"]
                for sample in udp_samples
            ),
        }

        rows.append(row)

        times = [
            sample["time_s"]
            for sample in udp_samples
        ]

        cwnd_values = [
            sample["cwnd"]
            for sample in udp_samples
        ]

        figure, axes = plt.subplots(
            2,
            1,
            figsize=(9, 7),
            sharex=True
        )

        axes[0].plot(
            times,
            udp_rates,
            label="Toy UDP"
        )

        axes[0].axhline(
            cubic_mbps,
            color="tab:orange",
            linestyle="--",
            label="CUBIC average"
        )

        axes[0].set_ylabel("Throughput (Mbps)")
        axes[0].legend()
        axes[0].grid(True, alpha=0.25)

        axes[1].plot(
            times,
            cwnd_values,
            color="tab:green"
        )

        axes[1].set_xlabel("Time (s)")
        axes[1].set_ylabel("UDP cwnd (packets)")
        axes[1].grid(True, alpha=0.25)

        figure.suptitle(
            f"E7 Trial {trial}: Toy UDP versus CUBIC"
        )

        figure.tight_layout()
        figure.savefig(
            args.plot_dir / f"e7_trial{trial}.png"
        )
        plt.close(figure)

    summary_path = args.data_dir / "e7_summary.csv"

    with summary_path.open("w", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0])
        )
        writer.writeheader()
        writer.writerows(rows)

    print(
        "trial  UDP Mbps  CUBIC Mbps  "
        "UDP share  CUBIC share  Jain  "
        "UDP losses  UDP RTT  UDP cwnd"
    )

    for row in rows:
        print(
            f"{row['trial']:5d}  "
            f"{row['udp_mbps']:8.2f}  "
            f"{row['cubic_mbps']:10.2f}  "
            f"{row['udp_share']:9.3f}  "
            f"{row['cubic_share']:11.3f}  "
            f"{row['jain']:.3f}  "
            f"{row['udp_losses']:10d}  "
            f"{row['udp_rtt_ms']:7.2f}  "
            f"{row['udp_cwnd']:8.2f}"
        )

    print(f"\nSaved {summary_path}")
    print(f"Saved plots to {args.plot_dir}")


if __name__ == "__main__":
    main()