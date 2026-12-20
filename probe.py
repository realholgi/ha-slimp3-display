"""Test the SLIMP3 display over UDP. The probe does not send audio or firmware."""

import argparse
import ipaddress
import os
import select
import socket
import sys
import time

HEADER_SIZE = 18
HELLO = b"h".ljust(HEADER_SIZE, b"\x00")
ZERO_MAC = bytes(6)
PORT = 3483


def display_frame(brightness):
    # Noritake VFD initialization and brightness (0 = full, 3 = dim).
    frame = b"l".ljust(HEADER_SIZE) + bytes.fromhex("02 33 02 00 02 30 03")
    frame += bytes([3 if brightness is None else brightness])
    if brightness is None:
        return frame + b"\x02\x08"  # Display off, not just spaces.

    words = bytearray(b"\x03" * 80)
    for index, row in enumerate((b"SLIMP3 UDP display test", b"Second row - no LMS")):
        words[1::2] = row.ljust(40)
        frame += (b"\x02\x06\x02\x02\x02\x0c" if index == 0 else b"\x02\xc0") + words
    return frame


def run(sock, player_ip, mac):
    port = sock.getsockname()[1]
    discovery = b"D\x00" + bytes(4) + port.to_bytes(2, "big") + bytes(10)
    frames = {"show": display_frame(0), "dim": display_frame(3), "blank": display_frame(None)}
    frame = frames["show"]
    stdin = sys.stdin.fileno()
    commands = b""
    peer = None
    next_hello = time.monotonic()
    print(f"Listening on UDP {port} for {player_ip} ({mac.hex(':')}). Commands: show, dim, blank, quit.", flush=True)

    while True:
        now = time.monotonic()
        if now >= next_hello:
            sock.sendto(HELLO, peer or (player_ip, port))
            next_hello = now + (10 if peer else 3)

        readable, _, _ = select.select([sock, stdin], [], [], next_hello - now)
        if stdin in readable:
            chunk = os.read(stdin, 4096)
            if not chunk:
                return
            commands += chunk
            while b"\n" in commands:
                command, _, commands = commands.partition(b"\n")
                command = command.decode(errors="replace").strip().lower()
                if command == "quit":
                    return
                if command not in frames:
                    print("Commands: show, dim, blank, quit.", flush=True)
                    continue
                frame = frames[command]
                if peer:
                    sock.sendto(frame, peer)
                print(f"Display: {command}{'' if peer else ' (waiting for hello)'}", flush=True)

        if sock in readable:
            data, addr = sock.recvfrom(1024)
            if len(data) != HEADER_SIZE:
                continue
            sender_mac = data[12:18]
            if data[0] == ord("d") and (
                sender_mac == mac
                or (sender_mac == ZERO_MAC and addr[0] == (peer[0] if peer else player_ip))
            ):
                print(f"Discovery from {addr[0]}:{addr[1]} on UDP {port}", flush=True)
                sock.sendto(discovery, addr)
                sock.sendto(HELLO, addr)
            elif data[0] == ord("h") and sender_mac == mac:
                if addr != peer:
                    print(f"Hello from {addr[0]}:{addr[1]}, revision byte 0x{data[2]:02x}", flush=True)
                peer = addr
                sock.sendto(frame, peer)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "player_ip", type=ipaddress.IPv4Address, help="IPv4 address of the player"
    )
    parser.add_argument(
        "mac", help="MAC address of the player, such as 00:04:20:04:14:4b"
    )
    parser.add_argument(
        "--port",
        type=int,
        choices=range(1, 65536),
        metavar="PORT",
        default=PORT,
        help="UDP port (default: %(default)s)",
    )
    args = parser.parse_args()
    try:
        mac = bytes.fromhex(args.mac.replace(":", ""))
    except ValueError:
        mac = b""
    if len(mac) != 6 or mac == ZERO_MAC:
        parser.error("the player MAC address must contain six octets and cannot be all zero")

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(("0.0.0.0", args.port))
            run(sock, str(args.player_ip), mac)
    except KeyboardInterrupt:
        pass
    except OSError as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
