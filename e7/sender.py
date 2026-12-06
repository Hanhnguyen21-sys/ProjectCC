#!/usr/bin/env python3
"""
E7 toy UDP congestion-controlled sender.

The controller uses AIMD with a delay signal: 
ACKs increase cwnd, timeouts halve cwnd, and excessive RTT
causes a small decrease before packet loss occurs.
"""
import argparse
import json
import socket
import struct
import time

DATA_HEADER = struct.Struct("!4sId")
ACK_HEADER = struct.Struct("!4sI")
DATA_MAGIC = b"E7DT"
ACK_MAGIC = b"E7AK"
PAYLOAD = b"E7" + b"x" * 1390
MSS = DATA_HEADER.size + len(PAYLOAD)


def parse_args():
    """Read sender configuration from the command line."""
    parser = argparse.ArgumentParser(
        description="E7 toy UDP congestion-controlled Sender"
    )

    parser.add_argument(
        "--destination",
        required=True,
        help="IP address of the UDP receiver"
    )

    parser.add_argument(
        "--port",
        type=int,
        default=5000,
        help="UDP destination port"
    )

    parser.add_argument(
        "--duration",
        type=float,
        default=60.0,
        help="How long to send packets (in seconds)"
    )

    parser.add_argument(
        "--log",
        required=True,
        help="Path for the sender JSON file"
    )

    return parser.parse_args()

def create_socket():
    """Create a nonblocking UDP socket."""
    sock = socket.socket(
        socket.AF_INET,
        socket.SOCK_DGRAM
    )

    sock.setblocking(False) # Don't pause while waiting for acks

    return sock


def build_packet(sequence, timestamp):
    """Build one numbered data packet."""
    header = DATA_HEADER.pack(
        DATA_MAGIC, # Identifies this as an e7 data packet
        sequence, # Packet num
        timestamp # Time the packet was made
    )

    return header + PAYLOAD


def send_packet(sock, destination, sequence, inflight):
    """Send one packet and record its send time."""
    send_time = time.monotonic()

    packet = build_packet(
        sequence,
        send_time
    )

    sock.sendto(
        packet, 
        destination
    )

    inflight[sequence] = send_time

def update_rtt(state, measured_rtt):
    """Update smoothed and minimum RTT values."""
    if measured_rtt <= 0:
        return

    # Store the first RTT measurement
    if state["srtt"] is None:
        state["srtt"] = measured_rtt

    # Smoothen out later measurements using an exponential weighted average
    else:
        state["srtt"] = (
            0.875 * state["srtt"]
            + 0.125 * measured_rtt
        )

    # Keep the smallest RTT observed so far
    if state["min_rtt"] is None:
        state["min_rtt"] = measured_rtt
    else:
        state["min_rtt"] = min(
            state["min_rtt"],
            measured_rtt
        )


def increase_cwnd(state):
    """Apply additive increase after a successful ACK."""
    if state["cwnd"] <= 0:
        state["cwnd"] = 1.0

    # Increase slower as the congestion window becomes larger
    state["cwnd"] += 1.0 / state["cwnd"]


def decrease_cwnd_on_loss(state):
    """Apply multiplicative decrease after a timeout."""
    state["cwnd"] = max(
        1.0,                  # Never allow fewer than one packet
        state["cwnd"] / 2.0   # Halve the current congestion window
    )


def apply_delay_signal(state, measured_rtt):
    """Reduce sending pressure when queueing delay grows."""
    min_rtt = state["min_rtt"]

    # Can't compare against a baseline until one exists
    if min_rtt is None:
        return

    # Allow natural RTT variation before reacting
    delay_threshold = 1.25 * min_rtt

    if measured_rtt > delay_threshold:
        # Reduce cwnd gently since delay is increasing
        state["cwnd"] = max(
            1.0,
            state["cwnd"] * 0.9
        )

def process_ack(data, inflight, state):
    """Validate one ACK and update sender state."""
    # Ignore packets that are too short to contain an ACK header
    if len(data) < ACK_HEADER.size:
        return False

    magic, sequence = ACK_HEADER.unpack(
        data[:ACK_HEADER.size]
    )

    # Ignore packets that are not valid e7 acknowledgements
    if magic != ACK_MAGIC:
        return False

    # Ignore dupe or unknown acks
    if sequence not in inflight:
        return False

    # Calculate how long this packet took to be ack'd
    measured_rtt = time.monotonic() - inflight[sequence]

    # The packet is no longer waiting for an ack
    del inflight[sequence]

    # Update RTT measurements and congestion-control
    update_rtt(state, measured_rtt)
    apply_delay_signal(state, measured_rtt)
    increase_cwnd(state)

    # Count this successfully ack    packet
    state["acked_packets"] = state.get(
        "acked_packets",
        0
    ) + 1

    return True

def detect_timeouts(inflight, state, now):
    """Find packets that have waited too long for an ACK."""
    # Use the smoothed RTT when available.
    if state["srtt"] is None:
        timeout = 1.0
    else:
        # Give the packet roughly two RTTs to be ack'd
        timeout = max(
            0.2,
            2.0 * state["srtt"]
        )

    timed_out = []

    # Make a copy so entries can safely be removed
    for sequence, send_time in list(inflight.items()):
        if now - send_time > timeout:
            timed_out.append(sequence)

    for sequence in timed_out:
        del inflight[sequence]

        # Count the lost packet
        state["losses"] = state.get(
            "losses",
            0
        ) + 1

        # Reduce the sending rate after the loss
        decrease_cwnd_on_loss(state)

    return len(timed_out)

def send_available(sock, destination, inflight, state, next_sequence, now):
    """Send packets while the congestion window allows it."""
    window_size = max(
        1,
        int(state["cwnd"])
    )

    # Remember when the next packet is allowed to be sent
    next_send_time = state.get(
        "next_send_time",
        now
    )

    # Limit chunks so packets are spread out/paced
    packets_sent = 0
    maximum_burst = 4

    while (
        len(inflight) < window_size
        and now >= next_send_time
        and packets_sent < maximum_burst
    ):
        send_packet(
            sock,
            destination,
            next_sequence,
            inflight
        )

        next_sequence += 1
        packets_sent += 1

        # Spread packets across approx one RTT
        current_rtt = state["srtt"]

        if current_rtt is None:
            current_rtt = 0.05

        pacing_interval = max(
            0.001,
            current_rtt / max(1.0, state["cwnd"])
        )

        next_send_time += pacing_interval

    state["next_send_time"] = next_send_time

    return next_sequence, next_send_time


def record_sample(samples, state, start, now, bytes_at_sample, acked_bytes):
    """Record one time-series measurement."""
    elapsed = now - start

    # Use the time since the previous sample for throughput
    if samples:
        previous_time = start + samples[-1]["time_s"]
    else:
        previous_time = start

    sample_duration = max(
        0.001,
        now - previous_time
    )

    throughput_mbps = (
        acked_bytes * 8
        / sample_duration
        / 1_000_000
    )

    samples.append({
        "time_s": elapsed,

        # Throughput ack'd during the sample interval
        "throughput_mbps": throughput_mbps,

        # Current congestion-window size
        "cwnd": state["cwnd"],

        # Number of packets waiting for acks
        "inflight": state.get(
            "inflight",
            0
        ),

        # Smoothened RTT in m(illisecond)s
        "srtt_ms": (
            None
            if state["srtt"] is None
            else state["srtt"] * 1000
        ),

        # Total ack'd bytes at this sample
        "bytes_acked": bytes_at_sample,

        # Total detected losses so far
        "losses": state.get(
            "losses",
            0
        )
    })


def main_loop(sock, destination, duration):
    """Run the sender until the configured duration expires."""
    start = time.monotonic()

    state = {
        "cwnd": 1.0,
        "srtt": None,
        "min_rtt": None,
        "acked_packets": 0,
        "losses": 0,
        "inflight": 0,
        "next_send_time": start,
    }

    inflight = {}
    samples = []

    next_sequence = 0
    last_sample_time = start
    last_acked_bytes = 0

    while time.monotonic() - start < duration:
        now = time.monotonic()

        # Detect packets that have waited too long for acks
        detect_timeouts(
            inflight,
            state,
            now
        )

        # Send packets allowed by the cwnd
        next_sequence, _ = send_available(
            sock,
            destination,
            inflight,
            state,
            next_sequence,
            now
        )

        # Process all currently available acks
        while True:
            try:
                data, _ = sock.recvfrom(65535)

            except BlockingIOError:
                break

            process_ack(
                data,
                inflight,
                state
            )

        state["inflight"] = len(inflight)

        # Record one measurement approx every 0.5 seconds
        now = time.monotonic()

        if now - last_sample_time >= 0.5:
            total_acked_bytes = (
                state["acked_packets"] * MSS
            )

            interval_acked_bytes = (
                total_acked_bytes - last_acked_bytes
            )

            record_sample(
                samples,
                state,
                start,
                now,
                total_acked_bytes,
                interval_acked_bytes
            )

            last_acked_bytes = total_acked_bytes
            last_sample_time = now

        # Prevent the loop from taking up an entire CPU core ;c
        time.sleep(0.001)

    return {
        "duration_s": time.monotonic() - start,
        "bytes_sent": next_sequence * MSS,
        "packets_sent": next_sequence,
        "packets_acked": state["acked_packets"],
        "losses": state["losses"],
        "final_cwnd": state["cwnd"],
        "final_srtt_ms": (
            None
            if state["srtt"] is None
            else state["srtt"] * 1000
        ),
        "samples": samples,
    }


def write_results(path, result):
    """Write sender measurements as JSON."""
    with open(path, "w") as file:
        json.dump(
            result,
            file,
            indent=2
        )


def main():
    """Connect the sender functions together."""
    args = parse_args()

    destination = (
        args.destination,
        args.port
    )

    sock = create_socket()

    try:
        result = main_loop(
            sock,
            destination,
            args.duration
        )

        write_results(
            args.log,
            result
        )

    finally:
        sock.close()


if __name__ == "__main__":
    main()
