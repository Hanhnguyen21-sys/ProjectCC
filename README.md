## Setup

### Environment

Mininet runs on Linux only. If you use macOS or Windows, use [Multipass](https://canonical.com/multipass) to run an Ubuntu VM:

```bash
multipass launch --name cc --cpus 2 --memory 4G --disk 10G   # create the VM
multipass shell cc                                           # open a shell inside it
multipass transfer dumbbell.py cc:                           # copy a file from your machine into the VM
```

Inside the Ubuntu VM, install the tools and load BBR:

```bash
sudo apt update
sudo apt install mininet openvswitch-switch iperf3 ethtool
sudo modprobe tcp_bbr                                # load the BBR kernel module (Reno and CUBIC are built in)
sysctl net.ipv4.tcp_available_congestion_control    # must list reno cubic bbr
```

The experiments were run in the `cc` Multipass VM using Ubuntu 22.04.5 LTS
with 2 CPUs, 4 GB of memory, and a 10 GB disk.

```bash
uname -r
python3 --version
iperf3 --version
mn --version
```

### Apple Silicon Macs only: keep the VM's CPUs awake

When a VM CPU goes idle, macOS wakes it late, so netem's delays (and BBR's pacing) fire tens of milliseconds late. Before using Mininet, open a second VM shell (`multipass shell cc`), run this, and leave that shell open:

```bash
for i in $(seq $(nproc)); do chrt -i 0 sh -c 'while :; do :; done' & done   # one busy loop per VM CPU
```

`chrt -i 0` runs the loops at the lowest scheduling priority, so they only use CPU time that nothing else wants. Stop them when you are done:

```bash
pkill -f 'while :'
```

### 1. Environment for experiment 1 and 2

6.8.0-147-generic
No LSB modules are available.
Ubuntu 24.04.5 LTS
2
Python 3.12.3
iperf 3.16 (cJSON 1.7.15)
Linux cc 6.8.0-147-generic #147-Ubuntu SMP PREEMPT_DYNAMIC Thu Sep 24 11:39:52 UTC 2026 aarch64
Optional features available: CPU affinity setting, IPv6 flow label, SCTP, TCP congestion algorithm setting, sendfile / zerocopy, socket pacing, authentication, bind to device, support IPv4 don't fragment, POSIX threads
2.3.0

### 2. Environment for experiment 3 and 4

6.6.87.2-microsoft-standard-WSL2
No LSB modules are available.
Ubuntu 24.04.1 LTS
32
Python 3.13.12
iperf 3.16 (cJSON 1.7.15)
Linux aminah-desktop 6.6.87.2-microsoft-standard-WSL2 #1 SMP PREEMPT_DYNAMIC Thu Jun 5 18:30:46 UTC 2025 x86_64
Optional features available: CPU affinity setting, IPv6 flow label, SCTP, TCP congestion algorithm setting, sendfile / zerocopy, socket pacing, authentication, bind to device, support IPv4 don't fragment, POSIX threads
2.3.0

### 3. Environment for experiment 5,6,7

### Experiment

### 1. Start the network

```bash
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 1
```

- To change --bw, --delay, --delay1, --buf, or --loss, type exit and start the script again with the new options.
- If the script crashes, clean up before restarting:
  ```bash
  sudo mn -c
  sudo pkill iperf3
  ```

### 2. One trial = two commands

Every single-flow trial is the same two commands typed at the mininet> prompt.

- Example: Reno, trial 1 of E1:
  - mininet> snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > e1_b1_reno_t1_ss.txt &
  - mininet> snd0 iperf3 -c 10.0.0.101 -C reno -t 60 -i 0.5 -J --logfile e1_b1_reno_t1.json

## E1 — Single flow, cwnd(t)

### A. Reno

### 1. Regenerating the Plot

**Requirements:** Python ≥ 3.8 and matplotlib.

Install matplotlib:

```bash
pip install matplotlib
```

Run the following command from the `project-cc` directory. It reads every
`data/e1/reno/e1_b1_reno_t*_ss.txt` file and writes `plots/e1/e1_reno_cwnd_all.png`:

```bash
python3 e1/analyze_e1.py --algo reno
```

#### Extraction Rules

- **Time origin (`t0`):** The first timestamp in the file.
- **Sample:** One timestamp and all sockets listed after it, up to the next timestamp.
- **Data socket:** The connection identified by its local and peer addresses and ports with the largest `bytes_acked` value across the entire file. This connection is then tracked in every sample, including early samples before it has acknowledged much data.
- **Missing data:** Samples without the data socket are dropped. Missing `cwnd` values are never replaced with zero or interpolated.
- **Time precision:** `time_s = timestamp − t0` is computed using `decimal.Decimal` to preserve the recorded timestamp precision.

### 2. Plot

The dashed line marks BDP + B = 166 packets (the point where the queue overflows). The dotted line marks BDP = 83 packets.

![TCP Reno congestion window over time](plots/e1/e1_reno_cwnd_all.png)

### 3. Steady-State Throughput: Mean and Standard Deviation

For each trial, steady-state throughput is calculated by averaging the per-interval throughput values, excluding intervals that start before 5 seconds. The mean and sample standard deviation are then calculated across the five trial results.

Run:

```bash
python3 e1/throughput_e1.py --algo reno
```

Output:

```text
t1: 47.57 Mbps
t2: 46.28 Mbps
t3: 46.27 Mbps
t4: 46.08 Mbps
t5: 45.66 Mbps
Mean ± SD: 46.37 ± 0.71 Mbps
```

Link utilization is calculated as:

$$
U = \frac{\bar{x}}{C} \times 100\%
  = \frac{46.37}{50} \times 100\%
  = 92.74\%
$$

Here, $\bar{x}$ is the mean steady-state throughput and $C$ is the bottleneck capacity, both in Mbps.

Reno achieved a steady-state throughput of **46.37 ± 0.71 Mbps** across five trials, equivalent to **92.74%** of the 50 Mbps bottleneck capacity. This result is consistent with application throughput being lower than link capacity due to protocol overhead and congestion control behavior.

### 4. Trends and Deviations

**Setup and model.** C = 50 Mbps, RTT_min = 2 × 10 ms = 20 ms, so BDP = 50 Mbps × 20 ms / (1500 B × 8) ≈ 83 packets, and the buffer is B = 1 BDP = 83 packets. In the model, a single Reno flow fills the queue when cwnd reaches BDP + B = 166 packets. The next loss halves cwnd to 83 = BDP. Reno then adds 1 packet per RTT until the queue overflows again.

#### Trends

1. **AIMD sawtooth between BDP and BDP + B.** After slow start, cwnd rises to 166 packets, halves to 83, and repeats. In trial 1, 17 of the 19 cycles after slow start peak at exactly 166 and fall to exactly 83, the values the drop-tail model predicts.

2. **Each ramp curves (concave) instead of rising in a straight line.** A straight ramp assumes a constant RTT. Here, every packet above the BDP waits in the bottleneck queue. RTT therefore grows from 20 ms at cwnd = 83 to 40 ms at cwnd = 166, a full queue being 83 packets × 0.24 ms = 20 ms. Reno adds one packet per RTT, so in packets per second it grows half as fast at the top of a ramp as at the bottom.

3. **The sawtooth period is about 2.6 s.** Integrating dW/dt = 1/RTT(W), with RTT(W) = RTT_min × W / BDP, from 83 to 166 gives a period of RTT_min / (2·BDP) × (166² − 83²) ≈ 2.48 s.

#### Deviations

- **Many losses happened earlier than expected.** In some cycles, cwnd dropped before reaching the predicted 166 packets. Trial 1 had only 2 early losses, while trials 2–5 had 8–15 and lower throughput.

  VM scheduling delays may have caused packets to arrive in bursts and fill the queue early. Trials 4–5 each had 16 sampler gaps longer than 50 ms, compared with none in trial 1. This supports scheduling delays as a possible explanation, but does not prove they caused the losses. Cycle counts also cover different durations, so they are not directly comparable across all trials.

- **Troughs below 83 packets are still Reno's normal halving.** Each deep trough is half of the lower peak before it: 103 → 52 and 107 → 53 in trial 4, and 118 → 59 and 127 → 64 in trial 5. Reno behaves correctly; only the point where loss happens moves. While cwnd is below the BDP the queue is empty and the link is briefly idle, so the trials with more of these cycles have lower throughput.

- **The empty stretch at the left of each panel comes from how the sampler was timed.** `t = 0` is the sampler's first timestamp, not the start of the flow. The sampler started 5–17 s before iperf3: about 5 s for trials 3–5, and 15–17 s for trials 1–2. Trials 4–5 were re-run with the sampler running for the whole flow, so they capture all 59–60 s of it. Trials 1–3 stopped early and cover only 48–50 s.

### B. Cubic

### 1. Regenerating the Plot

Run the following command from the `project-cc` directory. It reads every
`data/e1/e1_b1_cubic_t*_ss.txt` file and writes `plots/e1/e1_cubic_cwnd_all.png`:

```bash
python3 e1/analyze_e1.py --algo cubic
```

The dashed line marks BDP + B = 166 packets (the point where the queue overflows). The dotted line marks BDP = 83 packets.

![TCP Cubic congestion window over time](plots/e1/e1_cubic_cwnd_all.png)

### 2. Throughput

```bash
python3 e1/throughput_e1.py --algo cubic
```

Output:

t1: 41.82 Mbps
t2: 46.92 Mbps
t3: 47.68 Mbps
t4: 46.36 Mbps
t5: 46.12 Mbps
Mean ± SD: 45.78 ± 2.29 Mbps

Link utilization is calculated as:

$$
U = \frac{\bar{x}}{C} \times 100\%
  = \frac{45.78}{50} \times 100\%
  = 91.56\%
$$

### 3. Trends and Deviations

#### Trends

- **Reductions are ×0.7:** The cwnd typically goes 166 → 116 (Reno goes 166 → 83).
- **The ramps fit the cubic curve:** In clean cycles, cwnd stays on average within 0.7–1.8 packets of 0.4(t − 5)³ + 166.
- **The period is about 3.4 s, not K = 5 s.**

#### Deviations

- **Many losses came early:** We expected that every loss happens at about 166 packets. In some trials most losses happen early. Trial 1, for example, had 18 early losses and only 6 full ones. One likely reason is that the VM does not run at a perfectly steady speed. When it pauses for a moment, packets pile up and then leave all at once as a burst. A burst can fill the 83-packet queue before cwnd reaches 166. It can be seen that trial 1 has the most gaps and the most early losses, while trials 3 and 4 have almost no gap and few early losses.

- **Few clean cycles are clean:** We expected most cycles are clean, but trial 5 has only 4. A clean cycle needs two full losses in a row. One early loss breaks two cycles at once: the cycle it ends and the cycle it starts. In trial 5 the full losses are scattered between early ones, so few of them are back to back

- **cwnd sometimes falls below the BDP:** After a loss, we expected the BDP = 0.7 x 166 = 116 (>83). However, in some trials, cwnd falls to 62-75. It may be because of several losses happening close together, and each one multiplies cwnd by 0.7 again.

- **Cubic was not clearly better than Reno:** We expected that Cubic should beat Reno. However, we observed that results, on average, were about the same: CUBIC 46.26 Mbps vs Reno 46.37 Mbps. It may come from the 1st trial (41.82Mbps), which pulls CUBIC's average down.

### C. BBR

### 1. Regenerating the Plot

Run the following command from the `project-cc` directory. It reads every
`data/e1/bbr/e1_b1_bbr_t*_ss.txt` file and writes `plots/e1/e1_bbr_cwnd_all.png`:

```bash
python3 e1/analyze_e1.py --algo bbr
```

The dashed line marks BDP + B = 166 packets (the point where the queue overflows). The dotted line marks BDP = 83 packets.

![TCP BBR congestion window over time](plots/e1/e1_bbr_cwnd_all.png)

### 2. Throughput

```bash
python3 e1/throughput_e1.py --algo bbr
```

Output:

```text
t1: 46.31 Mbps
t2: 46.29 Mbps
t3: 43.65 Mbps
t4: 45.09 Mbps
t5: 45.90 Mbps
Mean ± SD: 45.45 ± 1.12 Mbps
```

Link utilization is calculated as:

$$
U = \frac{\bar{x}}{C} \times 100\%
  = \frac{45.45}{50} \times 100\%
  = 90.90\%
$$

BBR achieved **45.45 ± 1.12 Mbps** across five trials, **90.90%** of the 50 Mbps bottleneck. That is a little lower than Reno (46.37 Mbps) and CUBIC (46.26 Mbps). The reasons are explained in the Deviations below.

### 3. Trends

- **No sawtooth: cwnd is almost flat:** after Startup, cwnd stays at about **190–196 packets** in all five trials. It does not climb and drop like Reno and CUBIC. BBR does not react to loss, so there is no "grow until loss, then cut" cycle. It sends at the measured link speed and keeps that steady.

- **ProbeBW gain cycling shows up exactly as expected:** We expected that in the 8-step cycle, gain 1.25 should take 1/8 of the time (12.5%), 0.75 another 1/8 (12.5%), and gain 1 the other 6/8 (75%). Here is what we observed:

  | pacing_gain | Expected | Measured (5 trials) |
  | ----------- | -------- | ------------------- |
  | 1.25        | 12.5%    | 12.4–13.1%          |
  | 0.75        | 12.5%    | 11.9–12.3%          |
  | 1           | 75%      | 74.8–75.7%          |

- **ProbeRTT dips every 10 seconds:** We expected that every 10 s, cwnd drops to 4 packets for about 200 ms. We observed that very trial has exactly **5 dips** (25 in total). These are the deep, narrow drops to the bottom of each panel.

- **BBR measures the link correctly and keeps the queue small:**
  - **BtlBw ≈ 48.2 Mbps** in every trial, not 50. The link counts full Ethernet frames (1514 bytes), but BBR counts only the TCP data in them (1448 bytes): 50 × 1448 / 1514 ≈ 47.8 Mbps, very close to 48.2.
  - **RTprop = 20.0 ms** in every trial, exactly 2 × 10 ms (receiving and sending).
  - **The RTT stays low:** the median RTT is **23.7–26.4 ms**, so the queue holds only about 4–6 ms of data, or about 15–25 packets. Reno and CUBIC filled the whole 83-packet queue, so their RTT went up to about 40 ms. **Low delay is BBR's main advantage.**

### 4. Deviations

- **cwnd is about 194, not 2 × BDP = 166:** We expected cwnd = 2 × BDP = 166 packets. We observed that cwnd sits at about **192–194 packets** (median) in every trial. It may because Linux BBR adds a small allowance on top of 2 × BDP. It covers packets that are sent in small batches and ACKs that arrive in bunches, which happens a lot in a VM.

- **Losses during steady state, and spikes in cwnd:** We expected that after Startup, BBR should lose almost nothing. However, some trials have many retransmissions after Startup, from 41 in trial 1 to 640 in trial 3. It may be because of the VM's pauses. When the VM stops for 100–500 ms, ACKs stop arriving and BBR's steady pacing breaks. When the VM wakes up, a burst of packets is sent at once. Here cwnd (≈194) is **larger** than what the link plus queue can hold (166), so cwnd cannot stop such a burst from overflowing the queue, and packets are lost.

- **BBR's throughput is a little lower than Reno's and CUBIC's:** We expected that BBR should use the link about as well as the others, but with a much shorter queue. However, BBR averages 45.45 Mbps, compared with 46.37 (Reno) and 46.26 (CUBIC). There are twom main reasons:
  1. **ProbeRTT costs time:** for about 0.21 s out of every ~10.2 s (about 2%), cwnd is only 4 packets and the link is mostly idle. That alone costs roughly 1 Mbps.
  2. **VM pauses:** the noisiest trials lose the most. Trial 3 (34 gaps) has the lowest throughput, 43.65 Mbps. The two quietest trials (1 and 2) reach 46.3 Mbps, about the same as Reno and CUBIC.

## E2 — Vary B / BDP

E2 repeats E1's single-flow trials with three buffer sizes, `--buf 0.1`, `--buf 1` and `--buf 4`, for each algorithm. For each one it measures the **queueing delay** and the **link utilization U**, to show the trade-off between the two.

**What we expect** (C = 50 Mbps, RTT_min = 20 ms, BDP = 83 packets):

| `--buf` | B (packets) | Predicted peak delay B / C = buf × RTT_min |
| ------- | ----------- | ------------------------------------------ |
| 0.1     | 8           | about 2 ms                                 |
| 1       | 83          | about 20 ms                                |
| 4       | 333         | about 80 ms                                |

- **Reno and CUBIC** (loss-based) keep growing cwnd until the buffer overflows, so their delay climbs toward B / C again and again (_bufferbloat_). With `--buf 0.1` they should fall short of U ≈ 100%, because after each loss cwnd drops below the BDP and the link sits partly idle.
- **BBR** should keep the queue near 0 for every buffer size.

**Measuring queueing delay.** Queueing delay = `rtt` from each `ss` sample − RTT_min, using the samples from 5 s to 60 s of the flow. RTT_min = 20.00 ms, the smallest `minrtt` reported by ss (the RTT with an empty queue). We report the **mean** and the **95th percentile (p95)**. The p95 is close to the peak, which is what B / C predicts.

### A. Reno

### 1. Running the Plots

```bash
python3 e2/analyze_e2.py --algo <algo> --buf <number>

python3 e2/analyze_e2.py --algo reno --buf 0.1
```

In the cwnd plots, the dashed line marks BDP + B (where the queue overflows) and the dotted line marks BDP = 83 packets.

**`--buf 0.1`** (B = 8 packets, BDP + B = 91, B / C = 1.9 ms)

![Reno cwnd, buf 0.1](plots/e2/e2_reno_buf0.1_cwnd.png)

**`--buf 1`** (B = 83 packets, BDP + B = 166, B / C = 19.9 ms)

![Reno cwnd, buf 1](plots/e2/e2_reno_buf1_cwnd.png)

**`--buf 4`** (B = 333 packets, BDP + B = 416, B / C = 79.9 ms)

![Reno cwnd, buf 4](plots/e2/e2_reno_buf4_cwnd.png)

### 2. Throughput and Queueing Delay

The same commands also print, for each trial, the throughput (iperf3 intervals starting at 5 s or later, same as E1), U = x / C, and the queueing delay.

`--buf 0.1`:

```text
trial  throughput     U   mean delay  p95 delay  retransmits
t1      24.61 Mbps  49.2%    0.50 ms    1.18 ms       286
t2      22.67 Mbps  45.3%    0.61 ms    1.35 ms       487
t3      22.88 Mbps  45.8%    0.55 ms    1.27 ms       241
t4      21.25 Mbps  42.5%    0.75 ms    1.49 ms       432
t5      25.03 Mbps  50.1%    0.50 ms    1.22 ms       213

Mean ± SD throughput: 23.29 ± 1.54 Mbps, U = 46.58%
Mean queueing delay: 0.58 ms, p95: 1.30 ms (predicted peak 1.92 ms)
```

`--buf 1`:

```text
trial  throughput     U   mean delay  p95 delay  retransmits
t1      47.85 Mbps  95.7%   11.01 ms   19.27 ms       209
t2      47.70 Mbps  95.4%   10.86 ms   19.21 ms       265
t3      45.56 Mbps  91.1%   10.93 ms   19.21 ms       276
t4      47.62 Mbps  95.2%   10.76 ms   19.19 ms       216
t5      47.13 Mbps  94.3%   10.85 ms   19.18 ms       222

Mean ± SD throughput: 47.17 ± 0.94 Mbps, U = 94.35%
Mean queueing delay: 10.88 ms, p95: 19.21 ms (predicted peak 19.92 ms)
```

`--buf 4`:

```text
trial  throughput     U   mean delay  p95 delay  retransmits
t1      46.66 Mbps  93.3%   58.17 ms   78.03 ms       456
t2      47.05 Mbps  94.1%   55.30 ms   77.67 ms       431
t3      42.80 Mbps  85.6%   60.34 ms   79.77 ms       444
t4      46.75 Mbps  93.5%   52.21 ms   73.41 ms       548
t5      47.00 Mbps  94.0%   54.13 ms   75.46 ms       468

Mean ± SD throughput: 46.05 ± 1.83 Mbps, U = 92.10%
Mean queueing delay: 56.03 ms, p95: 76.87 ms (predicted peak 79.92 ms)
```

**Summary: the trade-off.**

| `--buf` | Predicted peak B / C | Mean queueing delay | p95 queueing delay | Throughput        | U         |
| ------- | -------------------- | ------------------- | ------------------ | ----------------- | --------- |
| 0.1     | 1.9 ms               | 0.58 ms             | 1.30 ms            | 23.29 ± 1.54 Mbps | **46.6%** |
| 1       | 19.9 ms              | 10.88 ms            | 19.21 ms           | 47.17 ± 0.94 Mbps | **94.4%** |
| 4       | 79.9 ms              | 56.03 ms            | 76.87 ms           | 46.05 ± 1.83 Mbps | **92.1%** |

- **From 0.1 to 1:** a buffer 10× larger made the queueing delay about 19× larger, but doubled the throughput. This is a good trade.
- **From 1 to 4:** a buffer 4× larger made the queueing delay about 5× larger, but gave **no** extra throughput.

### 3. Trends

- **Delay matches the prediction:**

- **With `--buf 0.1`, the link is half empty:** cwnd stays below the BDP (83) almost the whole time, averaging about 42 packets. Since 42 / 83 ≈ 50%, that matches the measured U of 46.6%.

- **With `--buf 4`, the queue never empties:** After a loss, cwnd only drops to 416 / 2 = 208, which is still more than the BDP. So the delay never goes below about 22 ms. Each cycle is also much slower, about 16 s (the model predicts 15.6 s), so there are only 3–4 losses per run.

### 4. Deviations

- **U does not match the model:** At `--buf 0.1` we expected about 81% but got 46.6%, because Reno sends bursts and just 9 packets overflow the 8-packet buffer, so cwnd drops at about 52 instead of 91. At `--buf 4` we got 92.1%, a bit below `--buf 1` (94.4%), but only because trial 3 was slow; without it both are about 94%, near the 95.6% maximum.

### B. CUBIC

### 1. Running the Plots

In the cwnd plots, the dashed line marks BDP + B (where the queue overflows) and the dotted line marks BDP = 83 packets.

**`--buf 0.1`** (B = 8 packets, BDP + B = 91, B / C = 1.9 ms)

![CUBIC cwnd, buf 0.1](plots/e2/e2_cubic_buf0.1_cwnd.png)

**`--buf 1`** (B = 83 packets, BDP + B = 166, B / C = 19.9 ms)

![CUBIC cwnd, buf 1](plots/e2/e2_cubic_buf1_cwnd.png)

**`--buf 4`** (B = 333 packets, BDP + B = 416, B / C = 79.9 ms)

![CUBIC cwnd, buf 4](plots/e2/e2_cubic_buf4_cwnd.png)

### 2. Throughput and Queueing Delay

`--buf 0.1`:

```text
trial  throughput     U   mean delay  p95 delay  retransmits
t1      17.87 Mbps  35.7%    0.78 ms    1.48 ms       486
t2      18.78 Mbps  37.6%    0.65 ms    1.32 ms       404
t3      17.71 Mbps  35.4%    0.76 ms    1.49 ms       587
t4      16.32 Mbps  32.6%    0.90 ms    1.97 ms       537
t5      16.38 Mbps  32.8%    0.85 ms    1.75 ms       601

Mean ± SD throughput: 17.41 ± 1.05 Mbps, U = 34.82%
Mean queueing delay: 0.79 ms, p95: 1.60 ms (predicted peak 1.92 ms)
```

`--buf 1`:

```text
trial  throughput     U   mean delay  p95 delay  retransmits
t1      45.81 Mbps  91.6%   12.73 ms   19.34 ms       416
t2      45.41 Mbps  90.8%   12.14 ms   19.20 ms       444
t3      47.78 Mbps  95.6%   14.77 ms   19.43 ms       111
t4      46.75 Mbps  93.5%   13.95 ms   19.40 ms       225
t5      47.47 Mbps  94.9%   15.08 ms   19.47 ms        82

Mean ± SD throughput: 46.64 ± 1.02 Mbps, U = 93.29%
Mean queueing delay: 13.73 ms, p95: 19.37 ms (predicted peak 19.92 ms)
```

`--buf 4`:

```text
trial  throughput     U   mean delay  p95 delay  retransmits
t1      46.34 Mbps  92.7%   67.21 ms   78.99 ms       246
t2      44.22 Mbps  88.4%   61.33 ms   80.39 ms       138
t3      41.90 Mbps  83.8%   67.73 ms   80.96 ms       124
t4      45.36 Mbps  90.7%   66.48 ms   78.78 ms       246
t5      47.87 Mbps  95.7%   66.11 ms   79.23 ms        47

Mean ± SD throughput: 45.14 ± 2.25 Mbps, U = 90.27%
Mean queueing delay: 65.77 ms, p95: 79.67 ms (predicted peak 79.92 ms)
```

**Summary: the trade-off.**

| `--buf` | Predicted peak B / C | Mean queueing delay | p95 queueing delay | Throughput        | U         |
| ------- | -------------------- | ------------------- | ------------------ | ----------------- | --------- |
| 0.1     | 1.9 ms               | 0.79 ms             | 1.60 ms            | 17.41 ± 1.05 Mbps | **34.8%** |
| 1       | 19.9 ms              | 13.73 ms            | 19.37 ms           | 46.64 ± 1.02 Mbps | **93.3%** |
| 4       | 79.9 ms              | 65.77 ms            | 79.67 ms           | 45.14 ± 2.25 Mbps | **90.3%** |

- **From 0.1 to 1:** the delay went up about 17×, and the throughput went up about 2.7×. CUBIC needs a big enough buffer even more than Reno does.
- **From 1 to 4:** the delay went up about 5×, with **no** extra throughput. Same as Reno: the extra buffer only adds delay.

### 3. Trends

- **Delay matches the prediction:** the p95 delay is close to B / C for all three buffers (1.6, 19.4 and 79.7 ms). Like Reno, CUBIC fills the queue whatever its size.

- **CUBIC keeps the queue fuller than Reno:** the mean delay is 13.7 ms at `--buf 1` (Reno: 10.9) and 65.8 ms at `--buf 4` (Reno: 56.0). CUBIC only cuts cwnd to 70% after a loss (Reno cuts to 50%), and its curve stays flat near the top for a long time, so the queue rarely drains.

- **Every loss cuts cwnd to about 70%:** the median trough ÷ peak is **0.70** at `--buf 1` and `--buf 4`, and 0.68 at `--buf 0.1`.

- **`--buf 4` shows the whole cubic curve:** this is the only buffer size where the plateau and the convex "probing" part both appear. The cycles alternate:
  - a **short cycle** (about 4.6–4.9 s): after a loss at 416, cwnd drops to 291 and climbs back toward 416, then loses again at about 412–417;
  - a **long cycle** (about 11 s): that second loss is just below the previous peak, so Linux lowers its target to 0.85 × 414 ≈ 350 (_fast convergence_). cwnd rises to 350, stays flat for several seconds, then speeds up again (the convex part) until it hits 416.

  Trial 5 shows this most clearly. The model predicts the long cycle takes about 10.8 s; we measured 11.0–11.2 s.

- **With `--buf 0.1`, CUBIC grows at half Reno's speed:** RTT is only about 20 ms here, so CUBIC uses its Reno-friendly window, which grows by about 0.53 packets per RTT. We measured **25 packets/s**, close to 0.53 / 20.6 ms ≈ 26, and about half of Reno's 48.5 packets/s.

### 4. Deviations

- **U at `--buf 0.1` is even lower than Reno's:** we got 34.8% (Reno: 46.6%). Just like Reno, bursts overflow the 8-packet buffer early: cwnd never reaches 91 and usually drops at about 38 packets. CUBIC also grows back half as fast as Reno, so its average cwnd is only about 32 packets. 32 / 83 ≈ 39%, close to the measured U.

- **Noisy trials have lower U:** at `--buf 4`, trial 5 had no sampler gaps and reached 95.7%, while trial 3 had 51 gaps and only 83.8%. At `--buf 1`, the two quietest trials (3 and 5) reached about 95%, while the two noisiest (1 and 2) had about 4× more retransmissions and about 91%. As in E1, VM pauses most likely cause early losses.

- **Many losses at `--buf 4` happen well before 416:** in trials 2 and 3 several peaks are only 350–370. Each early loss lowers the target again (fast convergence), so cwnd plateaus lower (about 300 instead of 350). Even so, cwnd never gets close to the BDP, so the link stays full.

### C. BBR

### 1. Running the Plots

In the cwnd plots, the dashed line marks BDP + B (where the queue overflows) and the dotted line marks BDP = 83 packets.

**`--buf 0.1`** (B = 8 packets, BDP + B = 91, B / C = 1.9 ms)

![BBR cwnd, buf 0.1](plots/e2/e2_bbr_buf0.1_cwnd.png)

**`--buf 1`** (B = 83 packets, BDP + B = 166, B / C = 19.9 ms)

![BBR cwnd, buf 1](plots/e2/e2_bbr_buf1_cwnd.png)

**`--buf 4`** (B = 333 packets, BDP + B = 416, B / C = 79.9 ms)

![BBR cwnd, buf 4](plots/e2/e2_bbr_buf4_cwnd.png)

### 2. Throughput and Queueing Delay

`--buf 0.1`:

```text
trial  throughput     U   mean delay  p95 delay  retransmits
t1      46.42 Mbps  92.8%    0.71 ms    1.98 ms      9174
t2      46.46 Mbps  92.9%    0.68 ms    1.98 ms      9075
t3      45.32 Mbps  90.6%    0.88 ms    2.00 ms      9394
t4      46.48 Mbps  93.0%    0.68 ms    1.98 ms      9068
t5      46.35 Mbps  92.7%    0.69 ms    1.97 ms      9131

Mean ± SD throughput: 46.21 ± 0.50 Mbps, U = 92.41%
Mean queueing delay: 0.73 ms, p95: 1.98 ms (predicted peak 1.92 ms)
```

`--buf 1`:

```text
trial  throughput     U   mean delay  p95 delay  retransmits
t1      45.77 Mbps  91.5%    5.52 ms   12.36 ms       347
t2      46.18 Mbps  92.4%    6.15 ms   15.11 ms       541
t3      45.39 Mbps  90.8%    6.31 ms   14.93 ms       752
t4      46.80 Mbps  93.6%    4.06 ms    7.74 ms       217
t5      44.41 Mbps  88.8%    6.13 ms   14.83 ms       545

Mean ± SD throughput: 45.71 ± 0.89 Mbps, U = 91.42%
Mean queueing delay: 5.63 ms, p95: 12.99 ms (predicted peak 19.92 ms)
```

`--buf 4`:

```text
trial  throughput     U   mean delay  p95 delay  retransmits
t1      44.93 Mbps  89.9%    8.14 ms   20.77 ms         8
t2      46.14 Mbps  92.3%    6.91 ms   19.66 ms         0
t3      46.82 Mbps  93.6%    3.97 ms    7.67 ms         0
t4      42.77 Mbps  85.5%    5.16 ms    8.20 ms         3
t5      46.63 Mbps  93.3%    4.77 ms   10.69 ms         0

Mean ± SD throughput: 45.46 ± 1.67 Mbps, U = 90.92%
Mean queueing delay: 5.79 ms, p95: 13.40 ms (predicted peak 79.92 ms)
```

**Summary: the trade-off.**

| `--buf` | Predicted peak B / C | Mean queueing delay | p95 queueing delay | Throughput        | U         | Retransmits per run |
| ------- | -------------------- | ------------------- | ------------------ | ----------------- | --------- | ------------------- |
| 0.1     | 1.9 ms               | 0.73 ms             | 1.98 ms            | 46.21 ± 0.50 Mbps | **92.4%** | about 9,000         |
| 1       | 19.9 ms              | 5.63 ms             | 12.99 ms           | 45.71 ± 0.89 Mbps | **91.4%** | 217–752             |
| 4       | 79.9 ms              | 5.79 ms             | 13.40 ms           | 45.46 ± 1.67 Mbps | **90.9%** | 0–8                 |

- **BBR has no real trade-off:** U stays at about 91–92% for every buffer size, and the mean delay stays under 6 ms even when the buffer could hold 80 ms.
- **The cost is loss at `--buf 0.1`:** about 9,000 retransmissions per run, roughly 4% of the packets sent.

### 3. Trends

- **BBR keeps the queue small, as predicted:** at `--buf 1` and `--buf 4` the mean delay is about the same (5.6 and 5.8 ms), even though B / C goes from 20 ms to 80 ms. Reno and CUBIC filled whatever buffer they had (56 and 66 ms at `--buf 4`). BBR sends at the measured link rate and keeps only about 97–105 packets in flight (BDP + 15–20), so it never uses the extra buffer.

- **cwnd looks the same for every buffer:** about 190–194 packets, with a ProbeRTT dip to 4 packets every **10.2–10.5 s** (5 dips per run). BBR sets cwnd from its estimates (2 × BDP plus a small allowance), not from the buffer size.

- **U does not depend on the buffer:** BBR does not cut its rate after a loss, so a small buffer does not leave the link idle. At `--buf 0.1` BBR gets 92.4%, against 46.6% for Reno and 34.8% for CUBIC.

### 4. Deviations

- **At `--buf 0.1`, BBR loses packets every gain cycle:** we expected BBR to keep the queue near empty and avoid loss. But the 1.25 probe phase sends 25% faster for one RTT, which adds about 0.25 × 83 ≈ 20 extra packets, more than the 8-packet buffer can hold. So every 8-phase gain cycle (about 8 × 20.6 ms = 165 ms) ends with a burst of losses: the plot shows cwnd dropping from about 190 to about 95 **6.1 times per second**, exactly once per cycle. BBR ignores these losses and keeps sending at the link rate, so U stays high, but this would be unfair to Reno or CUBIC flows sharing the link.

- **The gain-cycle shares change at `--buf 0.1`:** at `--buf 1` and `--buf 4` the 1.25 and 0.75 phases each take about 12.5% of the time, as expected. At `--buf 0.1` the 1.25 phase takes about 17% and the 0.75 phase only about 7%. After the losses, the number of packets in flight is already at or below the BDP, so the 0.75 "drain" phase has nothing to drain and ends early.

- **Startup overshoots less at `--buf 0.1`:** cwnd peaks at 196–200 instead of about 274, because the small buffer causes losses earlier in Startup.

- **Noisy trials have lower U:** trial 4 of `--buf 4` (85.5%) and trial 5 of `--buf 1` (88.8%) had VM freezes of about 1.3–1.5 s, where iperf3 measured 0 Mbps for over a second. In trial 4 of `--buf 4`, that freeze also delayed one ProbeRTT dip (12.0 s apart instead of 10.2 s).

## E3 — Two Flows, Same Algorithm, Different RTTs

### 1. Objective

This experiment tests how different round-trip times affect the fairness of two TCP flows sharing the same bottleneck. Reno and CUBIC were tested separately.

The expected behavior was:

- Reno should favor the flow with the shorter RTT.
- CUBIC should be less dependent on RTT and therefore share the bottleneck more fairly.

### 2. Setup

The network used the following configuration:

- Bottleneck capacity: 50 Mbps
- `snd0` one-way delay: 10 ms
- `snd1` one-way delay: 40 ms
- Buffer size: 1 BDP
- Algorithms: Reno and CUBIC
- Trials: five trials per algorithm
- `snd0` sent to `rcv0`
- `snd1` sent to `rcv1`

The propagation RTTs were approximately 20 ms for `snd0` and 80 ms for `snd1`. However, the measured RTTs were higher because both flows shared the bottleneck queue.

### 3. Running the Experiment

The network was started with:

```bash
sudo python3 dumbbell.py --bw 50 --delay 10ms --delay1 40ms --buf 1
```

For each trial, an `ss` sampler was started on both senders before starting the iperf3 flows. For example, Reno trial 1 used:

```text
mininet> snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > data/e3/reno/e3_d40_reno_t1_snd0_ss.txt &
mininet> snd1 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.102:5201; sleep 0.01; done' > data/e3/reno/e3_d40_reno_t1_snd1_ss.txt &
mininet> snd1 iperf3 -c 10.0.0.102 -C reno -t 60 -i 0.5 -J --logfile data/e3/reno/e3_d40_reno_t1_snd1.json &
mininet> snd0 iperf3 -c 10.0.0.101 -C reno -t 60 -i 0.5 -J --logfile data/e3/reno/e3_d40_reno_t1_snd0.json
```

The same procedure was repeated for trials 1–5. CUBIC trials used `-C cubic` and stored their files in `data/e3/cubic`.

The analysis and plots were regenerated with:

```bash
python3 e3/analyze_e3.py
```

### 4. Analysis Method

For each flow, steady-state throughput was calculated by averaging the iperf3 interval throughputs whose interval began at or after 5 seconds.

The RTT was calculated from the measured `rtt` values of the data socket in the `ss` sampler logs. The data socket was identified as the connection with the largest `bytes_acked` value.

The throughput ratio was calculated as:

$$
\frac{x_0}{x_1}
$$

where \($x_0$\) and \($x_1$\) are the throughputs of `snd0` and `snd1`.

The RTT ratio was calculated as:

$$
\frac{RTT_1}{RTT_0}
$$

Jain's fairness index was calculated over a sliding 5-second window:

$$
J = \frac{(x_0+x_1)^2}{2(x_0^2+x_1^2)}
$$

A Jain index of 1 indicates perfectly equal sharing. For two flows, 0.5 is the lowest possible value.

The reported Jain value for each trial is the mean of the sliding-window fairness values during steady state. The plots show the mean fairness over the five trials with a ±1 standard-deviation shaded region.

### 5. Five-Trial Summary

| Algorithm | Throughput ratio \(x_0/x_1\) | RTT ratio \(RTT_1/RTT_0\) | Jain fairness |
| --------- | ---------------------------: | ------------------------: | ------------: |
| Reno      |                3.081 ± 0.538 |             2.964 ± 0.013 | 0.800 ± 0.038 |
| CUBIC     |                1.325 ± 0.273 |             2.742 ± 0.009 | 0.951 ± 0.013 |

The ratios and fairness values are averaged across the five individual trials, with the standard deviation shown as the error measurement.

### 6. Per-Trial Results

| Algorithm | Trial | \(x_0\) (Mbps) | \(x_1\) (Mbps) | \(RTT_0\) (ms) | \(RTT_1\) (ms) | \(x_0/x_1\) | \(RTT_1/RTT_0\) |  Jain |
| --------- | ----: | -------------: | -------------: | -------------: | -------------: | ----------: | --------------: | ----: |
| Reno      |     1 |          38.85 |          13.77 |          30.48 |          89.86 |        2.82 |            2.95 | 0.790 |
| Reno      |     2 |          37.00 |          12.07 |          30.48 |          90.59 |        3.07 |            2.97 | 0.807 |
| Reno      |     3 |          34.48 |          14.33 |          30.78 |          90.94 |        2.41 |            2.95 | 0.857 |
| Reno      |     4 |          37.25 |          11.46 |          30.57 |          90.58 |        3.25 |            2.96 | 0.792 |
| Reno      |     5 |          38.58 |           9.99 |          30.38 |          90.56 |        3.86 |            2.98 | 0.753 |
| CUBIC     |     1 |          31.75 |          19.00 |          34.04 |          93.71 |        1.67 |            2.75 | 0.930 |
| CUBIC     |     2 |          24.19 |          26.73 |          34.52 |          94.56 |        0.90 |            2.74 | 0.964 |
| CUBIC     |     3 |          29.57 |          22.33 |          34.25 |          93.47 |        1.32 |            2.73 | 0.958 |
| CUBIC     |     4 |          29.77 |          21.95 |          33.89 |          93.09 |        1.36 |            2.75 | 0.956 |
| CUBIC     |     5 |          28.40 |          20.75 |          34.39 |          94.33 |        1.37 |            2.74 | 0.949 |

### 7. Plots

The throughput-ratio and throughput-summary plots show error bars representing the standard deviation across the five trials. The Jain fairness plots show the mean fairness with a shaded ±1 standard-deviation region.

<p align="center"><img src="plots/e3/e3_ratio_summary.png"
alt="E3 throughput ratio versus RTT ratio" width="700"></p>

<p align="center"><img src="plots/e3/e3_throughput_summary.png"
alt="E3 throughput summary" width="700"></p>

<p align="center"><img src="plots/e3/e3_jain_reno.png"
alt="Reno Jain fairness over time" width="700"></p>

<p align="center"><img src="plots/e3/e3_jain_cubic.png"
alt="CUBIC Jain fairness over time" width="700"></p>

### 8. Discussion

#### Reno

Reno strongly favored the shorter-RTT `snd0` flow. Its average throughput ratio was 3.081, which was close to the measured RTT ratio of 2.964. This agrees with the expected RTT unfairness of Reno because Reno's congestion-window growth is dependent on the round-trip time.

The Reno throughput ratio was greater than 1 in every trial, meaning that `snd0` always achieved higher throughput than `snd1`. The ratio ranged from 2.41 to 3.86. This produced a mean Jain fairness index of 0.800, indicating noticeable unfairness.

The Reno result was close to the linear \(1/RTT\) model. The throughput ratio did not approach the much larger squared RTT ratio, which would have been approximately ($2.96^2 \approx 8.8$).

#### CUBIC

CUBIC was considerably less RTT-dependent than Reno. Although its measured RTT ratio was 2.742, its throughput ratio was only 1.325. This was much closer to equal sharing than Reno's ratio of 3.081.

CUBIC also achieved a higher Jain fairness index of 0.951. This indicates that the two flows shared the bottleneck more evenly.

CUBIC trial 2 slightly favored the longer-RTT flow, with an \($x_0$/$x_1$\) ratio of 0.90. This trial-level variation contributed to CUBIC's throughput-ratio standard deviation, but the overall five-trial result still showed substantially better fairness than Reno.

#### Queueing Delay and Deviations

The measured RTTs were higher than the propagation RTTs because both flows shared the bottleneck queue. The queueing delay was included in the `ss` RTT measurements for both flows.

The measured RTTs were approximately 30–31 ms for Reno's `snd0` flow and 90–91 ms for its `snd1` flow. For CUBIC, they were approximately 34 ms and 93–95 ms. The additional delay was caused by packets waiting in the shared bottleneck queue.

Differences between individual trials may have been caused by packet bursts, queue-drop timing, and VM scheduling variation. Nevertheless, the overall results consistently showed that Reno was more sensitive to RTT differences, while CUBIC shared the bottleneck more fairly.

## E4 — BBR versus CUBIC

### 1. Objective

This experiment compares a BBR flow against a CUBIC flow while both flows share the same bottleneck and have the same RTT. The buffer size was varied to determine how it affects throughput sharing and fairness.

The expected behavior was:

- BBR should dominate with shallow buffers.
- CUBIC may gain an advantage with deeper buffers.
- Larger buffers should generally improve fairness but may increase queueing delay.

### 2. Setup

The network used the following configuration:

- Bottleneck capacity: 50 Mbps
- One-way delay for both senders: 10 ms
- Approximate propagation RTT: 20 ms
- Algorithms:
  - `snd0`: BBR
  - `snd1`: CUBIC
- Buffer sizes: 0.1, 1, and 4 BDP
- Trials: five trials per buffer size

The network was restarted whenever the buffer size changed.

### 3. Running the Experiment

For example, the network for the 0.1-BDP configuration was started with:

```bash
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 0.1
```

A representative trial used two `ss` samplers and two simultaneous iperf3 flows:

```text
mininet> snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > data/e4/b0.1/e4_b0.1_bbr_cubic_t1_snd0_ss.txt &
mininet> snd1 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.102:5201; sleep 0.01; done' > data/e4/b0.1/e4_b0.1_bbr_cubic_t1_snd1_ss.txt &
mininet> snd0 iperf3 -c 10.0.0.101 -C bbr -t 60 -i 0.5 -J --logfile data/e4/b0.1/e4_b0.1_bbr_cubic_t1_snd0.json &
mininet> snd1 iperf3 -c 10.0.0.102 -C cubic -t 60 -i 0.5 -J --logfile data/e4/b0.1/e4_b0.1_bbr_cubic_t1_snd1.json
```

The procedure was repeated for trials 1–5 for each buffer size. The corresponding buffer directories were:

```text
data/e4/b0.1
data/e4/b1
data/e4/b4
```

The analysis and plots were regenerated with:

```bash
python3 e4/analyze_e4.py
```

### 4. Analysis Method

For each flow, steady-state throughput was calculated by averaging the iperf3 interval throughputs whose interval began at or after 5 seconds.

Because `snd0` used BBR and `snd1` used CUBIC:

$$
x_0 = \text{BBR throughput}
$$

$$
x_1 = \text{CUBIC throughput}
$$

The throughput share of each flow was calculated as:

$$
share_0 = \frac{x_0}{x_0+x_1}
$$

$$
share_1 = \frac{x_1}{x_0+x_1}
$$

Jain's fairness index was calculated as:

$$
J = \frac{(x_0+x_1)^2}{2(x_0^2+x_1^2)}
$$

A Jain index of 1 indicates perfectly equal sharing. For two flows, 0.5 is the lowest possible value.

The Jain values in the summary table were calculated from each trial's steady-state average throughputs. The fairness-over-time plot uses a sliding 5-second window.

### 5. Five-Trial Summary

| Buffer size | BBR throughput (Mbps) | CUBIC throughput (Mbps) |     BBR share |   CUBIC share | Jain fairness |
| ----------- | --------------------: | ----------------------: | ------------: | ------------: | ------------: |
| 0.1 BDP     |        45.012 ± 0.045 |           3.275 ± 0.473 | 0.932 ± 0.009 | 0.068 ± 0.009 | 0.572 ± 0.010 |
| 1 BDP       |        41.573 ± 0.064 |           7.565 ± 0.661 | 0.846 ± 0.011 | 0.154 ± 0.011 | 0.676 ± 0.014 |
| 4 BDP       |        19.374 ± 0.625 |          29.501 ± 0.551 | 0.396 ± 0.012 | 0.604 ± 0.012 | 0.958 ± 0.009 |

The throughput-share and throughput-summary plots include error bars representing the standard deviation across the five trials. The Jain fairness plots show the mean fairness with a shaded ±1-standard-deviation region.

<p align="center">
  <img src="plots/e4/e4_throughput_share.png"
  alt="E4 BBR and CUBIC throughput shares" width="700">
</p>

<p align="center">
  <img src="plots/e4/e4_throughput_summary.png"
  alt="E4 BBR and CUBIC throughput summary" width="700">
</p>

<p align="center">
  <img src="plots/e4/e4_jain_summary.png"
  alt="E4 Jain fairness summary" width="700">
</p>

<p align="center">
  <img src="plots/e4/e4_jain_over_time.png"
  alt="E4 Jain fairness over time" width="700">
</p>

### 6. Per-Trial Results

| Buffer  | Trial | BBR (Mbps) | CUBIC (Mbps) | BBR share | CUBIC share |  Jain |
| ------- | ----: | ---------: | -----------: | --------: | ----------: | ----: |
| 0.1 BDP |     1 |      45.03 |         3.16 |     0.934 |       0.066 | 0.570 |
| 0.1 BDP |     2 |      45.05 |         3.51 |     0.928 |       0.072 | 0.577 |
| 0.1 BDP |     3 |      45.03 |         2.76 |     0.942 |       0.058 | 0.561 |
| 0.1 BDP |     4 |      45.01 |         2.97 |     0.938 |       0.062 | 0.566 |
| 0.1 BDP |     5 |      44.94 |         3.97 |     0.919 |       0.081 | 0.588 |
| 1 BDP   |     1 |      41.66 |         7.17 |     0.853 |       0.147 | 0.667 |
| 1 BDP   |     2 |      41.50 |         8.27 |     0.834 |       0.166 | 0.692 |
| 1 BDP   |     3 |      41.56 |         7.40 |     0.849 |       0.151 | 0.673 |
| 1 BDP   |     4 |      41.62 |         8.22 |     0.835 |       0.165 | 0.690 |
| 1 BDP   |     5 |      41.52 |         6.77 |     0.860 |       0.140 | 0.659 |
| 4 BDP   |     1 |      18.66 |        29.70 |     0.386 |       0.614 | 0.950 |
| 4 BDP   |     2 |      20.13 |        28.62 |     0.413 |       0.587 | 0.971 |
| 4 BDP   |     3 |      18.91 |        30.08 |     0.386 |       0.614 | 0.951 |
| 4 BDP   |     4 |      19.88 |        29.40 |     0.403 |       0.597 | 0.964 |
| 4 BDP   |     5 |      19.27 |        29.70 |     0.394 |       0.606 | 0.957 |

### 7. Discussion

#### Shallow buffer: 0.1 BDP

With the shallowest buffer, BBR achieved 93.2% of the total throughput while CUBIC received only 6.8%. The Jain fairness index was 0.572, which is close to the minimum possible value of 0.5 for two flows.

The small queue could not absorb the bursts created during CUBIC's congestion-window growth. Packet losses caused CUBIC to reduce its congestion window repeatedly. BBR maintained a much higher sending rate because it estimates the bottleneck bandwidth and does not reduce its rate in the same loss-based manner as CUBIC.

#### Medium buffer: 1 BDP

With a buffer of 1 BDP, BBR still dominated, receiving 84.6% of the throughput. CUBIC's share increased to 15.4%, and Jain's fairness index increased to 0.676.

The larger queue allowed CUBIC to maintain a larger congestion window for longer periods, but BBR still obtained most of the bottleneck capacity.

#### Deep buffer: 4 BDP

With the deepest buffer, CUBIC became the dominant flow. CUBIC received 60.4% of the throughput, while BBR received 39.6%. Jain's fairness index increased to 0.958, showing that the two flows shared the bottleneck much more evenly.

The deep buffer gave CUBIC enough space to grow and maintain a large congestion window without immediately overflowing the queue. This allowed CUBIC to compete successfully with BBR. The result supports the prediction that CUBIC can outperform BBR when the bottleneck buffer is sufficiently deep.

### 8. Overall Conclusion

The results support the expected behavior of BBR and CUBIC:

- BBR dominated with shallow buffers.
- Increasing the buffer allowed CUBIC to obtain a larger throughput share.
- CUBIC became dominant with the 4-BDP buffer.
- Fairness improved as the buffer increased, with Jain's index increasing from 0.572 to 0.958.
- The total throughput remained close to the 50 Mbps bottleneck capacity in all configurations, so the buffer primarily changed how the bandwidth was divided between BBR and CUBIC.

## E5 — Random (non-congestion) loss

This experiment tests how Reno, CUBIC, and BBR respond to random packet loss that isn't caused by congestion.

The bottleneck capacity is C = 50 Mbps, the minimum RTT is approximately 20 ms, and the buffer is set to 1 BDP. The random loss rates are:

```text
0.01%, 0.1%, 0.5%, 1%, and 2%
```

The `--loss` value is specified as a percentage. Therefore:

```text
--loss 0.01 → p = 0.0001
--loss 0.1  → p = 0.001
--loss 0.5  → p = 0.005
--loss 1    → p = 0.01
--loss 2    → p = 0.02
```

For every loss rate and algorithm, five trials were completed. The data is stored using the following layout:

```text
data/e5/<algorithm>/l<loss>/t<trial>.json
data/e5/<algorithm>/l<loss>/t<trial>_ss.txt
```

### 1. Regenerating the Analysis

The E5 results and plot can be regenerated with:

```bash
python3 e5/analyze_e5.py | tee data/e5/e5_summary.txt
```

The script calculates:

- Steady-state throughput using intervals starting at or after 5 seconds.
- Mean and sample standard deviation across the five trials.
- Average RTT from the `ss` samples.
- Average MSS from the `ss` samples.
- Mathis-model throughput prediction.

The Mathis model is:

$$
x \approx \frac{MSS}{RTT}\sqrt{\frac{3}{2p}}
$$

The prediction is converted to Mbps and capped at the 50 Mbps bottleneck capacity.

### 2. Running the Experiments

The E5 trials can be run from the project root with:

```bash
sudo ./e5/run_e5
```

The script runs five trials for Reno, CUBIC, and BBR at each random-loss rate. It stores the JSON throughput results and `ss` sampler logs under `data/e5/`. Completed trials are skipped, so the script can be rerun if interrupted.


### 3. Throughput Results

The results were:

| Loss rate | Algorithm | Throughput (Mbps) | RTT (ms) | MSS (bytes) | Mathis prediction (Mbps) |
| --------- | --------- | ----------------- | -------- | ----------- | ------------------------ |
| 0.01%     | BBR       | 46.26 ± 0.89      | 27.33    | 1448        | 47.66                    |
| 0.01%     | CUBIC     | 44.20 ± 0.76      | 25.26    | 1448        | 50.00                    |
| 0.01%     | Reno      | 42.10 ± 0.99      | 25.48    | 1448        | 50.00                    |
| 0.1%      | BBR       | 46.93 ± 0.07      | 24.01    | 1448        | 18.69                    |
| 0.1%      | CUBIC     | 22.32 ± 1.07      | 20.60    | 1448        | 21.78                    |
| 0.1%      | Reno      | 22.99 ± 1.26      | 20.65    | 1448        | 21.72                    |
| 0.5%      | BBR       | 45.05 ± 0.29      | 28.04    | 1448        | 7.16                     |
| 0.5%      | CUBIC     | 8.63 ± 0.44       | 21.24    | 1448        | 9.45                     |
| 0.5%      | Reno      | 9.73 ± 0.57       | 20.99    | 1448        | 9.56                     |
| 1%        | BBR       | 45.44 ± 0.22      | 25.41    | 1448        | 5.58                     |
| 1%        | CUBIC     | 5.63 ± 0.24       | 22.00    | 1448        | 6.45                     |
| 1%        | Reno      | 6.52 ± 0.22       | 21.80    | 1448        | 6.51                     |
| 2%        | BBR       | 45.11 ± 0.35      | 23.72    | 1448        | 4.23                     |
| 2%        | CUBIC     | 3.84 ± 0.20       | 22.64    | 1448        | 4.43                     |
| 2%        | Reno      | 4.45 ± 0.11       | 22.25    | 1447        | 4.51                     |

### 4. Plot

![Throughput under random packet loss](plots/e5/e5_throughput_vs_loss.png)

The x-axis is the random loss probability $p$ and the y-axis is steady-state throughput. Both axes use logarithmic scales because the experiment covers multiple orders of magnitude in loss probability and throughput.

The error bars show the standard deviation across the five trials.

### 5. Trends and Deviations

#### Trends

1. **BBR maintains nearly constant throughput.** BBR remains close to 45–47 Mbps across all loss rates. Its throughput changes very little even as the loss probability increases from 0.0001 to 0.02.

2. **Reno and CUBIC degrade sharply as loss increases.** At 0.01% loss, Reno and CUBIC achieve approximately 42–44 Mbps. At 2% loss, Reno falls to 4.45 Mbps and CUBIC falls to 3.84 Mbps.

3. **Reno follows the Mathis model at higher loss rates.** At 0.5%, 1%, and 2% loss, Reno's measured throughput is close to the Mathis prediction:
   - 0.5%: 9.73 Mbps measured versus 9.56 Mbps predicted
   - 1%: 6.52 Mbps measured versus 6.51 Mbps predicted
   - 2%: 4.45 Mbps measured versus 4.51 Mbps predicted

4. **CUBIC follows the same general loss-dependent trend.** CUBIC is close to the Mathis prediction, although it is somewhat lower than the prediction at the higher loss rates.

5. **BBR is much more robust to random loss.** At 2% loss, BBR achieves approximately 45.11 Mbps, while Reno achieves 4.45 Mbps and CUBIC achieves 3.84 Mbps. BBR therefore achieves roughly ten times the throughput of the loss-based algorithms in this condition.

#### Deviations

- **The Mathis prediction is capped at 50 Mbps at 0.01% loss.** Without the capacity cap, the model predicts more throughput than the physical bottleneck can provide. Therefore, the 50 Mbps prediction represents the link-capacity limit rather than the uncapped Mathis value.

- **Measured throughput is below the 50 Mbps bottleneck even at very low loss.** This is expected because iperf3 measures application throughput, which is lower than link capacity due to TCP/IP headers, Ethernet overhead, congestion-control behavior, and occasional retransmissions.

- **BBR does not follow the Mathis curve.** Mathis models loss-based congestion control, especially Reno. BBR primarily estimates bottleneck bandwidth and propagation delay, so random packet loss does not cause the same repeated multiplicative reductions.

- **CUBIC is slightly worse than Reno at higher loss rates.** At 2% loss, CUBIC achieves 3.84 Mbps compared with Reno's 4.45 Mbps. This is a measured difference in this emulated environment rather than evidence that CUBIC is always worse than Reno.

### 6. Conclusion

The experiment confirms the expected difference between loss-based and model-based congestion control. Reno and CUBIC interpret random packet loss as a congestion signal and sharply reduce their sending rates. Their throughput approximately follows the Mathis relationship as loss increases. BBR maintains nearly full bottleneck throughput because it does not rely on packet loss as its primary congestion signal. Therefore, BBR is substantially more robust to random, non-congestion packet loss in this experiment.

## E6 — Same-RTT Flow Fairness

This experiment tests whether two flows using the same congestion-control algorithm and the same RTT share the bottleneck fairly.

Unlike E3, where the flows have different RTTs, both flows in E6 use the same one-way delay. Reno, CUBIC, and BBR are tested separately.

### 1. Hypothesis

Two flows using the same congestion-control algorithm and identical RTTs should converge toward equal throughput. Each flow should receive approximately half of the available bottleneck bandwidth, resulting in a Jain fairness index close to 1.

### 2. Running the Experiment

The E6 batch runner executes five trials for each algorithm:

```text
Reno:  5 trials
CUBIC: 5 trials
BBR:   5 trials
```

The network uses:

```text
Bottleneck capacity: 50 Mbps
One-way sender delay: 10 ms
Minimum RTT: approximately 20 ms
Buffer: 1 BDP
```

Run the complete experiment from the project root:

```bash
sudo ./e6/run_e6
```

The runner skips trials that already have results, so it can rerun after an interruption.

The raw data is stored as:

```text
data/e6/<algorithm>/t<trial>_snd0.json
data/e6/<algorithm>/t<trial>_snd0_ss.txt
data/e6/<algorithm>/t<trial>_snd1.json
data/e6/<algorithm>/t<trial>_snd1_ss.txt
```

For example:

```text
data/e6/reno/t1_snd0.json
data/e6/reno/t1_snd1.json
```

### 3. Regenerating the Analysis

After all trials have been completed, run:

```bash
python3 e6/analyze_e6.py | tee data/e6/e6_analysis.txt
```

The analysis script reads the two iperf3 JSON files for each trial and calculates:

- Mean throughput for each sender
- Throughput share for each sender
- Jain's fairness index
- Sliding five-second Jain fairness over time

The numerical summary is saved to:

```text
data/e6/e6_summary.csv
```

The script produces:

```text
plots/e6/e6_reno_throughput.png
plots/e6/e6_reno_jain.png
plots/e6/e6_cubic_throughput.png
plots/e6/e6_cubic_jain.png
plots/e6/e6_bbr_throughput.png
plots/e6/e6_bbr_jain.png
```

The throughput plots show the mean throughput over the five trials. The shaded regions show trial-to-trial variation.

The Jain plots show fairness using a sliding five-second window. The dashed horizontal line at 1.0 represents perfect fairness.

### 4. Jain's Fairness Index

For two flows, Jain's fairness index is:

$$
J = \frac{(x_0+x_1)^2}{2(x_0^2+x_1^2)}
$$

where $x_0$ and $x_1$ are the throughputs of the two flows.

The index has the following interpretation:

```text
J = 1.0  → perfectly equal sharing
J ≈ 1.0  → nearly equal sharing
J = 0.5  → one flow receives nearly all bandwidth
```

### 5. Results

The average results across five trials were:

| Algorithm | snd0 throughput   | snd1 throughput   | snd0 share | snd1 share | Jain index |
| --------- | ----------------- | ----------------- | ---------- | ---------- | ---------- |
| Reno      | 22.65 ± 0.46 Mbps | 22.56 ± 0.83 Mbps | 0.501      | 0.499      | 0.999      |
| CUBIC     | 21.69 ± 1.90 Mbps | 23.90 ± 2.06 Mbps | 0.476      | 0.524      | 0.992      |
| BBR       | 22.07 ± 0.58 Mbps | 22.93 ± 0.37 Mbps | 0.490      | 0.510      | 0.999      |

### 6. Throughput Results

#### Reno

![Reno equal-RTT throughput](plots/e6/e6_reno_throughput.png)

The two Reno flows fluctuate around approximately 20–25 Mbps each. Their throughput lines overlap substantially, and neither sender consistently dominates the other.

The average throughputs are almost identical: 22.65 Mbps for `snd0` and 22.56 Mbps for `snd1`.

#### CUBIC

![CUBIC equal-RTT throughput](plots/e6/e6_cubic_throughput.png)

CUBIC shows greater variation between the two flows. `snd1` receives slightly more bandwidth on average than `snd0`, with throughputs of 23.90 Mbps and 21.69 Mbps respectively.

However, the difference is not large enough to represent severe unfairness.

#### BBR

![BBR equal-RTT throughput](plots/e6/e6_bbr_throughput.png)

The BBR flows fluctuate considerably over time, but their average throughputs remain close: 22.07 Mbps for `snd0` and 22.93 Mbps for `snd1`.

Neither flow consistently dominates. The variation is consistent with BBR's pacing and probing behavior, as well as scheduling variation in the virtual machine.

### 7. Jain Fairness Results

#### Reno

![Reno Jain fairness](plots/e6/e6_reno_jain.png)

Reno remains very close to the perfect-fairness line throughout the experiment. Its temporary dips are small and recover quickly. The overall Jain index of 0.999 indicates almost perfectly equal sharing.

#### CUBIC

![CUBIC Jain fairness](plots/e6/e6_cubic_jain.png)

CUBIC has deeper and longer temporary fairness dips than Reno. Some trials fall below 0.9 during portions of the experiment, particularly around 20–30 seconds.

Despite these short-term differences, the overall Jain index is still 0.992, indicating very high fairness across the complete trials.

#### BBR

![BBR Jain fairness](plots/e6/e6_bbr_jain.png)

BBR also achieves an overall Jain index of 0.999. However, the sliding fairness graph contains some temporary dips caused by short-term changes in the two flows' bandwidth shares.

Therefore, BBR is highly fair over the full experiment even though its short-term allocation can fluctuate during probing.

### 8. Trends and Deviations

1. **Equal-RTT flows share bandwidth fairly.** All three algorithms produced throughput shares close to 50% for both senders.

2. **Reno achieved the most consistent equal sharing.** Its two flows had nearly identical average throughput and a Jain index of 0.999.

3. **CUBIC showed a small persistent bias.** `snd1` received approximately 52.4% of the total throughput while `snd0` received 47.6%. This explains its slightly lower Jain index of 0.992.

4. **BBR was fair overall but fluctuated in the short term.** Its average shares were 49.0% and 51.0%, but its Jain graph showed temporary dips during periods when its pacing behavior changed.

5. **The instantaneous throughput is noisy.** The throughput plots fluctuate substantially even though the long-term averages are close. These variations can result from congestion-window adjustments, packet timing, queue behavior, and VM scheduling.

6. **The overall Jain index and sliding Jain index measure different behavior.** The summary Jain index is calculated from the average throughput over the full steady-state period. The Jain plots use a sliding five-second window, so they reveal temporary unfairness that may disappear in the full-trial average.

### 9. Conclusion

The results of the experiment support our hypothesis that equal-RTT flows using the same congestion-control algorithm share the bottleneck approximately equally.

Reno and BBR both achieved an overall Jain fairness index of 0.999. CUBIC achieved 0.992, showing a small but still minor imbalance. Therefore, the experiment shows that removing RTT differences substantially improves fairness and that all three algorithms can provide highly fair sharing when competing flows have the same RTT.

## E7 — Toy UDP Congestion Control versus TCP CUBIC

This experiment compares a simple user-space UDP congestion controller against a competing
TCP CUBIC flow sharing the same 50 Mbps bottleneck.

The UDP sender uses:

- additive increase after successful acknowledgements;
- multiplicative decrease after packet timeouts;
- a delay signal that reduces the congestion window when RTT increases;
- paced packet transmission.

The experiment tests whether this basic controller can share bandwidth fairly
with a standard TCP CUBIC flow.

### 1. Running the Experiments

Run the following commands from the project root inside the Multipass VM:

```bash
cd ~/ProjectCC

sudo mn -c
sudo ./e7/run_e7
```

The batch runner performs five 60-second trials. Each trial creates:

```text
data/e7/t<trial>_udp.json
data/e7/t<trial>_cubic.json
data/e7/t<trial>_receiver.json
```

The UDP flow runs from `snd0` to `rcv0`, while the TCP CUBIC flow runs from
`snd1` to `rcv1`. Both flows share the same 50 Mbps bottleneck and 20 ms
minimum RTT.

### 2. Regenerating the Analysis

After all five trials finish, run:

```bash
python3 e7/analyze_e7.py | tee data/e7/e7_analysis.txt
```

The analysis excludes the first five seconds of each trial so that startup
behavior does not dominate the steady-state results.

The script calculates:

- average UDP throughput;
- average TCP CUBIC throughput;
- each flow's throughput share;
- Jain's fairness index;
- UDP packet losses;
- UDP smoothed RTT;
- average UDP congestion-window size.

It produces:

```text
data/e7/e7_summary.csv
data/e7/e7_analysis.txt
plots/e7/e7_trial1.png
plots/e7/e7_trial2.png
plots/e7/e7_trial3.png
plots/e7/e7_trial4.png
plots/e7/e7_trial5.png
```

### 3. Results

| Trial | UDP Mbps | CUBIC Mbps | UDP share | CUBIC share | Jain | UDP losses | UDP RTT (ms) | UDP cwnd |
|------:|---------:|-----------:|----------:|------------:|-----:|------------:|-------------:|---------:|
| 1 | 1.06 | 46.48 | 0.022 | 0.978 | 0.523 | 4 | 33.03 | 3.50 |
| 2 | 1.37 | 45.67 | 0.029 | 0.971 | 0.530 | 9 | 31.20 | 3.90 |
| 3 | 1.41 | 45.68 | 0.030 | 0.970 | 0.531 | 4 | 30.41 | 4.23 |
| 4 | 1.25 | 45.82 | 0.026 | 0.974 | 0.527 | 10 | 31.16 | 3.92 |
| 5 | 1.29 | 45.78 | 0.027 | 0.973 | 0.528 | 9 | 30.89 | 3.97 |

Across the five trials, the average results were approximately:

```text
UDP throughput:   1.28 Mbps
CUBIC throughput: 45.89 Mbps
UDP share:        2.7%
CUBIC share:      97.3%
Jain fairness:    0.528
UDP RTT:          31.34 ms
UDP cwnd:         3.90 packets
```

### 4. Interpretation

The toy UDP controller receives very little bandwidth compared with CUBIC.
CUBIC consistently obtains approximately 46 Mbps, while the UDP flow receives
only about 1.1–1.4 Mbps.

The UDP flow's average congestion window remains small, generally around
4 packets. The occasional spikes in the congestion-window plots show moments
where the controller increases its sending window, but these increases do not
produce sustained throughput.

The Jain fairness index is approximately `0.53`. For two flows, `0.5` is the
lowest possible value, representing almost completely unequal sharing.
Therefore, E7 demonstrates that this simple user-space controller is not
TCP-friendly: TCP CUBIC dominates the bottleneck.

This result is expected for a basic educational controller. Unlike a mature
TCP implementation, it does not include advanced loss recovery, slow-start
behavior, retransmission strategies, or the extensive fairness mechanisms
used by CUBIC. The experiment shows why user-space congestion control must be
carefully designed if it is expected to compete fairly with TCP.
