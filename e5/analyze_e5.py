#!/usr/bin/env python3
"""E5: measure throughput under random, non-congestion packet loss.

For each algorithm, loss rate, and trial, this script reads:

  data/e5/<algorithm>/l<loss>/t<trial>.json
  data/e5/<algorithm>/l<loss>/t<trial>_ss.txt

The JSON file contains per-interval iperf3 throughput. The sampler file
contains the TCP socket's RTT and MSS values. The data socket is selected by
the largest bytes_acked value because iperf3 also creates a control socket.

The script reports:

  - steady-state throughput, excluding intervals before 5 seconds;
  - mean and sample standard deviation across the five trials;
  - average RTT and MSS from the sampler files;
  - the Mathis throughput prediction, capped at the bottleneck capacity.

It also writes a log-log plot comparing Reno, CUBIC, and BBR with Mathis.

Usage:
  python3 e5/analyze_e5.py
  python3 e5/analyze_e5.py --data-dir data/e5 \
      --output plots/e5/e5_throughput_vs_loss.png
"""
import argparse
import json
import math
import re
from pathlib import Path
from statistics import mean, stdev

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

TS = re.compile(r"^\s*(\d+\.\d+)\s*$")
SOCK = re.compile(r"^[A-Z][A-Z0-9-]*\s+\d+\s+\d+\s+(\S+)\s+(\S+)")
FIELDS = {k: re.compile(p) for k, p in {
    "rtt": r"\brtt:([\d.]+)/", "mss": r"\bmss:(\d+)\b",
    "acked": r"\bbytes_acked:(\d+)\b"}.items()}
TRIAL = re.compile(r"t(\d+)\.json$")


def load_trace(path):
    """Return the data socket's mean RTT and mean MSS from one ss log."""
    samples, current = [], None
    with path.open(errors="replace") as f:
        for line in f:
            m = TS.match(line)
            if m:
                samples.append((float(m.group(1)), {}))
                current = None
                continue
            if not samples:
                continue
            m = SOCK.match(line)
            if m:
                current = samples[-1][1].setdefault((m.group(1), m.group(2)), {})
            elif current is not None and line[:1].isspace():
                for key, rx in FIELDS.items():
                    if key not in current:
                        m = rx.search(line)
                        if m: current[key] = float(m.group(1))
    if not samples:
        raise ValueError(f"No samples in {path}")

    # iperf3 creates a control connection as well as a data connection.
    # The data connection is the one that acknowledges the most bytes.
    totals = {}
    for _, sockets in samples:
        for key, fields in sockets.items():
            totals[key] = max(totals.get(key, 0), fields.get("acked", 0))
    if not totals:
        raise ValueError(f"No sockets in {path}")
    data_key = max(totals, key=totals.get)
    points = [fields for _, sockets in samples
              for key, fields in sockets.items() if key == data_key]
    rtt = [p["rtt"] for p in points if "rtt" in p]
    mss = [p["mss"] for p in points if "mss" in p]
    if not rtt or not mss:
        raise ValueError(f"Missing RTT/MSS in {path}")
    return mean(rtt), int(round(mean(mss)))


def load_throughput(path):
    """Return mean Mbps for intervals whose start time is at least 5 s."""
    text, decoder, pos, data = path.read_text(), json.JSONDecoder(), 0, None
    while pos < len(text):
        while pos < len(text) and text[pos].isspace(): pos += 1
        if pos < len(text):
            data, pos = decoder.raw_decode(text, pos)
    if not data or data.get("error"):
        raise ValueError(f"Bad iperf file: {path}")
    rates = [x["sum"]["bits_per_second"] / 1e6 for x in data["intervals"]
             if x["sum"].get("start", 0) >= 5]
    if not rates:
        raise ValueError(f"No steady-state intervals in {path}")
    return mean(rates)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path("data/e5"))
    ap.add_argument("--output", type=Path,
                    default=Path("plots/e5/e5_throughput_vs_loss.png"))
    ap.add_argument("--capacity", type=float, default=50.0)
    a = ap.parse_args()
    # Group records by (loss percentage, algorithm). Each group should contain
    # five trials, although the script also works while data is incomplete.
    grouped = {}
    # E5 follows the project's nested data convention:
    # data/e5/<algorithm>/l<loss>/t<trial>.json
    for algo_dir in sorted(a.data_dir.iterdir()):
        if not algo_dir.is_dir() or algo_dir.name not in ("reno", "cubic", "bbr"):
            continue
        for loss_dir in sorted(algo_dir.glob("l*")):
            if not loss_dir.is_dir():
                continue
            try:
                loss = float(loss_dir.name[1:])
            except ValueError:
                continue
            algo = algo_dir.name
            for jp in sorted(loss_dir.glob("t*.json")):
                if not TRIAL.match(jp.name):
                    continue
                rtt, mss = load_trace(jp.with_name(jp.stem + "_ss.txt"))

                # --loss is entered as a percentage. Mathis requires a
                # probability, so 0.1% becomes p = 0.001.
                p = loss / 100.0
                mathis = min(
                    (mss / (rtt / 1000) * math.sqrt(3 / (2 * p))) * 8 / 1e6,
                    a.capacity,
                )
                grouped.setdefault((loss, algo), []).append(
                    (load_throughput(jp), rtt, mss, mathis))
    if not grouped:
        raise SystemExit(f"No E5 files found in {a.data_dir}")

    print("loss(%) algorithm trials throughput(Mbps) RTT(ms) MSS Mathis(Mbps)")
    for (loss, algo), values in sorted(grouped.items()):
        xs = [v[0] for v in values]
        sd = stdev(xs) if len(xs) > 1 else 0
        print(f"{loss:7g} {algo:9s} {len(xs):6d} "
              f"{mean(xs):7.2f} +/- {sd:5.2f} {mean(v[1] for v in values):7.2f} "
              f"{mean(v[2] for v in values):3.0f} {mean(v[3] for v in values):10.2f}")

    colors = {"reno": "tab:red", "cubic": "tab:green", "bbr": "tab:blue"}
    fig, ax = plt.subplots(figsize=(9, 6), dpi=160)
    for algo in ("reno", "cubic", "bbr"):
        pts = sorted((loss, vals) for (loss, name), vals in grouped.items()
                     if name == algo)
        if not pts:
            continue
        x = [loss / 100 for loss, _ in pts]
        y = [mean(v[0] for v in vals) for _, vals in pts]
        e = [stdev([v[0] for v in vals]) if len(vals) > 1 else 0 for _, vals in pts]
        ax.errorbar(x, y, yerr=e, marker="o", capsize=3,
                    color=colors[algo], label=algo.upper())
    losses = sorted({loss for loss, _ in grouped})
    mathis = [mean(v[3] for (loss, _), vals in grouped.items() if loss == x
                   for v in vals) for x in losses]
    ax.plot([x / 100 for x in losses], mathis, "k--", label="Mathis prediction")
    # The assignment requests log-log axes because loss probability spans
    # multiple orders of magnitude and Mathis predicts a square-root trend.
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Random loss probability p")
    ax.set_ylabel("Steady-state throughput (Mbps)")
    ax.set_title("E5 - Throughput under random packet loss")
    ax.grid(True, which="both", alpha=.25)
    ax.legend()
    fig.tight_layout()
    a.output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(a.output)
    print(f"Saved {a.output}")


if __name__ == "__main__": main()
