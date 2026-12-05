#!/usr/bin/env python3
"""
E7 UDP receiver.

The receiver accepts numbered UDP packets and sends an ACK for every valid
packet.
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


def parse_args():
    """Read receiver configuration from the command line."""
    parser = argparse.ArgumentParser(
      description="E7 UDP Reciever"
    )

    parser.add_argument(
      "--bind",
      default="0.0.0.0",
      help="IP Address which the receiver listens upon (to?)"
    )

    parser.add_argument(
        "--port",
        type=int,
        default=5000,
        help="UDP port number"
    )

    parser.add_argument(
      "--duration",
      type=float,
      default=70.0,
      help="How long to receive packets (in seconds)"
    )

    parser.add_argument(
      "--log",
      required=True,
      help="Path for the receiver summary JSON file"
    )

    return parser.parse_args()

def create_socket(bind_address, port):
  """Create and bind the UDP socket."""
  sock = socket.socket(
      socket.AF_INET,
      socket.SOCK_DGRAM
  )

  # Allows the program to restart without waiting for the old socket state to clear
  sock.setsockopt(
      socket.SOL_SOCKET,
      socket.SO_REUSEADDR, # Allows the address/port to be reused
      1
  )

  # Prevent recvfrom() from blocking forever. This lets the receiver
  # periodically check whether its duration has expired
  sock.settimeout(0.2)

  # Start listening on the requested IP address and UDP port
  sock.bind((bind_address, port))

  return sock

def parse_data_packet(data):
    """Return (sequence, timestamp) for a valid packet, otherwise None."""

    # Ignore packets that are too short to contain the complete header
    if len(data) < DATA_HEADER.size:
        return None

    # Extract the packet type, seq num, and sender timestamp
    magic, sequence, timestamp = DATA_HEADER.unpack(
      data[:DATA_HEADER.size]
    )

    # Ignore packets that aren't part of the e7 protocol
    if magic != DATA_MAGIC:
        return None

    return sequence, timestamp

def build_ack(sequence):
    """Build an ACK containing one sequence number."""

    # Pack the ACK identifier and the received packet's sequence number
    return ACK_HEADER.pack(
        ACK_MAGIC,
        sequence
    )

def receive_loop(sock, duration):
  """Receive packets, count them, and send acknowledgments"""
  # Record when the receiver starts.
  start_time = time.monotonic()

  # Track total received packets and bytes 
  packets_received = 0
  bytes_received = 0

  # Prevent duplicate seq nums since sets do that
  unique_sequences = set()

  # Continue until duration is done
  while time.monotonic() - start_time < duration:
      try:
          # Receive a UDP packet and the sender's address
          data, sender_address = sock.recvfrom(65535)

      except socket.timeout:
          # The timeout lets us check the passed time again
          continue

      # Validate & unpack the packet
      packet = parse_data_packet(data)

      # Ignore malformed or unrelated packets
      if packet is None:
          continue

      # Extract the seq num and sender timestamp
      sequence, sender_timestamp = packet

      # Record packet data n stuff
      packets_received += 1
      bytes_received += len(data)
      unique_sequences.add(sequence)

      # Send an ACK back to the sender
      acknowledgment = build_ack(sequence)
      sock.sendto(acknowledgment, sender_address)

  # Return the measurements collected during the experiment
  return {
      "packets_received": packets_received,
      "unique_packets": len(unique_sequences),
      "bytes_received": bytes_received,
      "duration_s": time.monotonic() - start_time,
  }

def write_summary(path, summary):
    """Write the receiver summary as readable JSON."""

    # Open the requested output path for writing
    with open(path, "w") as file:

        # save the dict (indenting is easier on the eyes)
        json.dump( 
            summary, 
            file, 
            indent=2
        )

def main():
    """Connect the receiver functions together."""

    # Get the receiver settings from the cmd line
    args = parse_args()

    # Create & bind the UDP socket
    sock = create_socket(
        args.bind,
        args.port
    )

    try:
        # Receive packets & collect data
        summary = receive_loop(
            sock,
            args.duration
        )

        # Save the results to the JSON
        write_summary(
            args.log,
            summary
        )

    finally:
        # Close the socket when the receiver finishes since thats good practice
        sock.close()


if __name__ == "__main__":
    main()
