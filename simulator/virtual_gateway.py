"""
A virtual LoRaWAN gateway speaking the Semtech UDP packet forwarder protocol.

A real gateway does two jobs: it demodulates LoRa radio frames and wraps them in
JSON sent over UDP to the network server, and it listens for downlinks to transmit.
This class does the second half only — the radio is replaced by frames handed to it
by the virtual device. As far as The Things Stack is concerned, the traffic is
indistinguishable from a physical gateway's.

Protocol (Semtech GWMP, protocol version 2), every packet starts with
version(1) | token(2) | identifier(1):

    0x00 PUSH_DATA   gateway -> server   uplinks and statistics (+ 8-byte gateway EUI)
    0x01 PUSH_ACK    server  -> gateway
    0x02 PULL_DATA   gateway -> server   keeps the NAT pinhole open (+ 8-byte EUI)
    0x04 PULL_ACK    server  -> gateway
    0x03 PULL_RESP   server  -> gateway   a downlink to transmit
    0x05 TX_ACK      gateway -> server

PULL_DATA is what makes downlinks possible at all: the gateway sits behind NAT, so
the server can only reply to an address it has recently seen. Stop sending
PULL_DATA and joins will fail, because the Join-Accept can never get back.
"""

from __future__ import annotations

import base64
import json
import os
import queue
import random
import socket
import struct
import threading
import time

PUSH_DATA = 0x00
PUSH_ACK = 0x01
PULL_DATA = 0x02
PULL_RESP = 0x03
PULL_ACK = 0x04
TX_ACK = 0x05

PROTOCOL_VERSION = 2


class VirtualGateway:
    """A packet forwarder without a radio."""

    def __init__(
        self,
        gateway_eui: bytes,
        server_host: str,
        server_port: int = 1700,
        verbose: bool = True,
    ):
        self.gateway_eui = gateway_eui
        self.server = (server_host, server_port)
        self.verbose = verbose

        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.settimeout(1.0)

        self.downlinks: queue.Queue[bytes] = queue.Queue()
        self._running = False
        self._threads: list[threading.Thread] = []
        self._boot_time = time.time()

        self.uplinks_sent = 0
        self.downlinks_received = 0
        self.acks_received = 0

    # ---------------------------------------------------------------- lifecycle

    def start(self) -> None:
        """Start the receive loop and the PULL_DATA keep-alive."""
        self._running = True
        for target in (self._receive_loop, self._keepalive_loop):
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            self._threads.append(thread)
        self._log(f"gateway {self.gateway_eui.hex().upper()} -> "
                  f"{self.server[0]}:{self.server[1]} (UDP)")
        # Announce ourselves immediately so the server can route downlinks to us.
        self._send_pull_data()
        time.sleep(0.5)

    def stop(self) -> None:
        self._running = False
        for thread in self._threads:
            thread.join(timeout=2.0)
        self.socket.close()

    # ------------------------------------------------------------------ uplink

    def send_uplink(
        self,
        phy_payload: bytes,
        frequency: float = 868.1,
        data_rate: str = "SF7BW125",
        rssi: int = -60,
        snr: float = 9.5,
    ) -> None:
        """
        Wrap a PHYPayload in an `rxpk` object and PUSH_DATA it to the server.

        The radio metadata below is invented, but it must be plausible: the network
        server uses `freq`, `datr` and `tmst` to decide when and where to schedule
        the matching downlink window.
        """
        rxpk = {
            "rxpk": [{
                "tmst": self._timestamp_us(),      # gateway internal clock, microseconds
                "time": time.strftime("%Y-%m-%dT%H:%M:%S.000000Z", time.gmtime()),
                "chan": 0,
                "rfch": 0,
                "freq": frequency,
                "stat": 1,                          # 1 = CRC OK
                "modu": "LORA",
                "datr": data_rate,
                "codr": "4/5",
                "lsnr": snr,
                "rssi": rssi,
                "size": len(phy_payload),
                "data": base64.b64encode(phy_payload).decode(),
            }]
        }
        self._send_push_data(json.dumps(rxpk).encode())
        self.uplinks_sent += 1
        self._log(f"uplink  {len(phy_payload):>3} bytes  {frequency} MHz  {data_rate}  "
                  f"{phy_payload.hex().upper()[:32]}...")

    def send_status(self) -> None:
        """Send a `stat` report so the console shows the gateway as connected."""
        stat = {
            "stat": {
                "time": time.strftime("%Y-%m-%d %H:%M:%S GMT", time.gmtime()),
                "rxnb": self.uplinks_sent,
                "rxok": self.uplinks_sent,
                "rxfw": self.uplinks_sent,
                "ackr": 100.0,
                "dwnb": self.downlinks_received,
                "txnb": self.downlinks_received,
            }
        }
        self._send_push_data(json.dumps(stat).encode())

    # ---------------------------------------------------------------- downlink

    def wait_for_downlink(self, timeout: float = 10.0) -> bytes | None:
        """
        Block until the server sends a downlink, or the timeout expires.

        A real device would only listen during its RX1 and RX2 windows, one and two
        seconds after the uplink (five and six for a join). The simulator ignores
        that timing and accepts whatever arrives, which is the one place where it is
        deliberately more forgiving than real hardware.
        """
        try:
            return self.downlinks.get(timeout=timeout)
        except queue.Empty:
            return None

    # ----------------------------------------------------------------- internals

    def _timestamp_us(self) -> int:
        return int((time.time() - self._boot_time) * 1_000_000) & 0xFFFFFFFF

    def _send_push_data(self, payload: bytes) -> None:
        token = os.urandom(2)
        packet = (bytes([PROTOCOL_VERSION]) + token + bytes([PUSH_DATA])
                  + self.gateway_eui + payload)
        self.socket.sendto(packet, self.server)

    def _send_pull_data(self) -> None:
        token = os.urandom(2)
        packet = (bytes([PROTOCOL_VERSION]) + token + bytes([PULL_DATA])
                  + self.gateway_eui)
        self.socket.sendto(packet, self.server)

    def _send_tx_ack(self, token: bytes) -> None:
        packet = (bytes([PROTOCOL_VERSION]) + token + bytes([TX_ACK])
                  + self.gateway_eui + b'{"txpk_ack":{"error":"NONE"}}')
        self.socket.sendto(packet, self.server)

    def _keepalive_loop(self) -> None:
        """PULL_DATA every 5 seconds, plus a status report every 30."""
        last_status = 0.0
        while self._running:
            self._send_pull_data()
            if time.time() - last_status > 30:
                self.send_status()
                last_status = time.time()
            time.sleep(5.0)

    def _receive_loop(self) -> None:
        while self._running:
            try:
                data, _ = self.socket.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break

            if len(data) < 4:
                continue

            token, identifier = data[1:3], data[3]

            if identifier == PUSH_ACK:
                self.acks_received += 1
            elif identifier == PULL_ACK:
                self.acks_received += 1
            elif identifier == PULL_RESP:
                self._handle_pull_resp(token, data[4:])

    def _handle_pull_resp(self, token: bytes, body: bytes) -> None:
        try:
            txpk = json.loads(body.decode())["txpk"]
            phy_payload = base64.b64decode(txpk["data"])
        except (ValueError, KeyError) as exc:
            self._log(f"malformed PULL_RESP: {exc}")
            return

        self.downlinks_received += 1
        self._send_tx_ack(token)          # tell the server we transmitted it
        self.downlinks.put(phy_payload)
        self._log(f"downlink {len(phy_payload):>3} bytes  "
                  f"{txpk.get('freq')} MHz  {txpk.get('datr')}")

    def _log(self, message: str) -> None:
        if self.verbose:
            print(f"[gateway] {message}", flush=True)


def random_gateway_eui() -> bytes:
    """
    Generate a gateway EUI for simulation.

    Real gateways derive their EUI from a MAC address. A simulated gateway just
    needs a value that is unique on the network and that you also enter in the
    console when registering it.
    """
    return bytes([0xB8, 0x27, 0xEB]) + bytes(random.getrandbits(8) for _ in range(5))
