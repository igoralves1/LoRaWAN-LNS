"""
A virtual LoRaWAN Class A end device.

The device holds its three OTAA credentials (DevEUI, JoinEUI, AppKey), performs a
real join, and then sends real encrypted uplinks through the virtual gateway. It
persists its DevNonce and frame counter between runs, because the network rejects
a repeated DevNonce as a replay attack and will silently drop uplinks whose counter
moves backwards.
"""

from __future__ import annotations

import json
import random
import struct
import time
from pathlib import Path

import lorawan_crypto as lw
from virtual_gateway import VirtualGateway

# Uplink channels per region. Only the frequencies and data rate matter here: the
# plan chosen must match the one selected for the gateway and the device in the
# TTN console, otherwise the network will not accept the traffic.
FREQUENCY_PLANS = {
    "EU868": {
        "channels": [868.1, 868.3, 868.5, 867.1, 867.3, 867.5, 867.7, 867.9],
        "data_rate": "SF7BW125",
    },
    "US915": {
        "channels": [903.9, 904.1, 904.3, 904.5, 904.7, 904.9, 905.1, 905.3],
        "data_rate": "SF7BW125",
    },
    "AU915": {
        "channels": [916.8, 917.0, 917.2, 917.4, 917.6, 917.8, 918.0, 918.2],
        "data_rate": "SF7BW125",
    },
    "AS923": {
        "channels": [923.2, 923.4, 923.6, 923.8, 924.0, 924.2, 924.4, 924.6],
        "data_rate": "SF7BW125",
    },
}


class JoinFailed(Exception):
    """Raised when the network never returns a usable Join-Accept."""


class VirtualDevice:
    def __init__(
        self,
        dev_eui: bytes,
        join_eui: bytes,
        app_key: bytes,
        gateway: VirtualGateway,
        frequency_plan: str = "EU868",
        state_file: str | Path | None = None,
        verbose: bool = True,
    ):
        self.dev_eui = dev_eui
        self.join_eui = join_eui
        self.app_key = app_key
        self.gateway = gateway
        self.plan = FREQUENCY_PLANS[frequency_plan]
        self.plan_name = frequency_plan
        self.verbose = verbose

        self.state_file = Path(state_file) if state_file else \
            Path(__file__).parent / f".state-{dev_eui.hex()}.json"

        self.session: lw.JoinAccept | None = None
        self.fcnt_up = 0
        self.dev_nonce = 0
        self._load_state()

    # -------------------------------------------------------------------- state

    def _load_state(self) -> None:
        if self.state_file.exists():
            state = json.loads(self.state_file.read_text())
            self.dev_nonce = state.get("dev_nonce", 0)
            self.fcnt_up = state.get("fcnt_up", 0)
            self._log(f"resumed state: DevNonce={self.dev_nonce} FCntUp={self.fcnt_up}")

    def _save_state(self) -> None:
        self.state_file.write_text(json.dumps({
            "dev_eui": self.dev_eui.hex().upper(),
            "dev_nonce": self.dev_nonce,
            "fcnt_up": self.fcnt_up,
            "dev_addr": self.session.dev_addr_hex if self.session else None,
        }, indent=2))

    # --------------------------------------------------------------------- join

    def join(self, attempts: int = 3, timeout: float = 12.0) -> None:
        """
        Perform an OTAA join: send a Join-Request, wait for the Join-Accept, and
        derive the session keys from it.

        A failure here almost always means one of three things: the AppKey does not
        match the console, the DevEUI was entered with the wrong byte order, or the
        gateway is not registered and so the Join-Accept cannot be routed back.
        """
        for attempt in range(1, attempts + 1):
            self.dev_nonce += 1
            self._save_state()

            request = lw.build_join_request(
                self.join_eui, self.dev_eui, self.dev_nonce, self.app_key
            )
            self._log(f"join attempt {attempt}/{attempts} (DevNonce={self.dev_nonce})")
            self.gateway.send_uplink(
                request,
                frequency=random.choice(self.plan["channels"]),
                data_rate=self.plan["data_rate"],
            )

            deadline = time.time() + timeout
            while time.time() < deadline:
                downlink = self.gateway.wait_for_downlink(
                    timeout=max(0.1, deadline - time.time())
                )
                if downlink is None:
                    break
                try:
                    self.session = lw.decrypt_join_accept(
                        self.app_key, downlink, self.dev_nonce
                    )
                except ValueError as exc:
                    self._log(f"ignoring downlink: {exc}")
                    continue

                self.fcnt_up = 0
                self._save_state()
                self._log(f"joined. DevAddr={self.session.dev_addr_hex} "
                          f"NetID={self.session.net_id.hex().upper()}")
                self._log(f"  NwkSKey={self.session.nwk_skey.hex().upper()}")
                self._log(f"  AppSKey={self.session.app_skey.hex().upper()}")
                return

            self._log("no Join-Accept received, retrying")

        raise JoinFailed(
            "the network never returned a Join-Accept — check the AppKey, the DevEUI "
            "byte order, and that the gateway is registered and connected"
        )

    # ------------------------------------------------------------------- uplink

    def send(self, payload: bytes, fport: int = 1, confirmed: bool = False) -> None:
        """Encrypt and transmit an application payload."""
        if self.session is None:
            raise RuntimeError("device has not joined yet — call join() first")

        frame = lw.build_uplink(
            dev_addr=self.session.dev_addr,
            nwk_skey=self.session.nwk_skey,
            app_skey=self.session.app_skey,
            fcnt=self.fcnt_up,
            payload=payload,
            fport=fport,
            confirmed=confirmed,
        )
        self._log(f"uplink FCnt={self.fcnt_up} FPort={fport} "
                  f"payload={payload.hex().upper()}")
        self.gateway.send_uplink(
            frame,
            frequency=random.choice(self.plan["channels"]),
            data_rate=self.plan["data_rate"],
            rssi=random.randint(-115, -45),
            snr=round(random.uniform(-8.0, 10.0), 1),
        )
        self.fcnt_up += 1
        self._save_state()

    def check_downlink(self, timeout: float = 3.0) -> dict | None:
        """Look for a downlink queued by the application (e.g. a command)."""
        if self.session is None:
            return None
        raw = self.gateway.wait_for_downlink(timeout=timeout)
        if raw is None:
            return None
        parsed = lw.parse_downlink(raw, self.session.nwk_skey, self.session.app_skey)
        self._log(f"downlink FPort={parsed['fport']} "
                  f"payload={parsed['payload'].hex().upper()} "
                  f"MIC={'ok' if parsed['mic_ok'] else 'BAD'}")
        return parsed

    def _log(self, message: str) -> None:
        if self.verbose:
            print(f"[device ] {message}", flush=True)


# --------------------------------------------------------------------------- #
# Sensor payload
# --------------------------------------------------------------------------- #

class SimulatedSensor:
    """
    A plausible environmental sensor: temperature, humidity and battery voltage.

    The payload is five bytes, packed by hand. This is how real LoRaWAN devices
    work and why a payload formatter is needed on the server side: sending the same
    data as JSON would cost around sixty bytes, roughly twelve times the airtime,
    for no added information.

        byte 0-1  temperature, signed, hundredths of a degree Celsius
        byte 2    relative humidity, whole per cent
        byte 3-4  battery voltage, millivolts
    """

    def __init__(self, base_temperature: float = 22.0, base_humidity: float = 55.0):
        self.temperature = base_temperature
        self.humidity = base_humidity
        self.battery_mv = 3650

    def read(self) -> dict:
        """Take a reading, drifting slowly like a real sensor in a real room."""
        self.temperature = round(
            max(-20.0, min(60.0, self.temperature + random.uniform(-0.4, 0.4))), 2
        )
        self.humidity = round(
            max(0.0, min(100.0, self.humidity + random.uniform(-1.5, 1.5))), 1
        )
        self.battery_mv = max(3000, self.battery_mv - random.randint(0, 2))
        return {
            "temperature": self.temperature,
            "humidity": self.humidity,
            "battery": self.battery_mv,
        }

    def encode(self, reading: dict) -> bytes:
        """Pack a reading into the five-byte binary payload."""
        return (
            struct.pack(">h", int(round(reading["temperature"] * 100)))
            + struct.pack(">B", int(round(reading["humidity"])))
            + struct.pack(">H", reading["battery"])
        )
