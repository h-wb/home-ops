#!/usr/bin/env python3
"""Exit 0 when Zigbee2MQTT reports its bridge online on the given MQTT broker.

Reads the retained zigbee2mqtt/bridge/state message with a bare MQTT 3.1.1
client (macOS's Python has no MQTT library): `zigbee-online.py <host>`.
"""
import socket
import struct
import sys
import time

TOPIC = "zigbee2mqtt/bridge/state"


def string(value):
    data = value.encode()
    return struct.pack("!H", len(data)) + data


def length(n):
    out = b""
    while True:
        digit, n = n % 128, n // 128
        out += bytes([digit | (0x80 if n else 0)])
        if not n:
            return out


def main(host):
    sock = socket.create_connection((host, 1883), timeout=5)
    connect = string("MQTT") + bytes([4, 2]) + struct.pack("!H", 30) + string("edge-mac-%d" % time.time())
    sock.sendall(bytes([0x10]) + length(len(connect)) + connect)
    sock.recv(4)
    subscribe = struct.pack("!H", 1) + string(TOPIC) + b"\x00"
    sock.sendall(bytes([0x82]) + length(len(subscribe)) + subscribe)
    received = b""
    deadline = time.time() + 5
    while time.time() < deadline and b'"state"' not in received:
        try:
            received += sock.recv(4096)
        except socket.timeout:
            break
    start = received.find(TOPIC.encode())
    state = received[start + len(TOPIC):].decode(errors="replace") if start >= 0 else "no retained state"
    print("bridge:", state.strip())
    return 0 if '"online"' in state else 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1]))
    except OSError as error:
        print("bridge: unreachable (%s)" % error)
        sys.exit(1)
