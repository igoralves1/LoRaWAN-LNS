#!/usr/bin/env python3
"""
Run the emulated LoRa sensor: virtual gateway + virtual device + sensor readings.

    .venv/bin/python simulator/run_simulation.py                # send until stopped
    .venv/bin/python simulator/run_simulation.py --count 5      # send five uplinks
    .venv/bin/python simulator/run_simulation.py --interval 60  # one per minute

Settings come from the .env file at the repository root. The device performs a real
OTAA join against The Things Network and then sends real, encrypted, MIC-protected
uplinks — the only thing being simulated is the radio itself.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import lorawan_crypto as lw                      # noqa: E402
from loraenv import get, load_env, require       # noqa: E402
from virtual_device import JoinFailed, SimulatedSensor, VirtualDevice  # noqa: E402
from virtual_gateway import VirtualGateway       # noqa: E402

# TTN Community Edition regional clusters. Pick the one you registered in.
CLUSTERS = {
    "eu1": "eu1.cloud.thethings.network",
    "nam1": "nam1.cloud.thethings.network",
    "au1": "au1.cloud.thethings.network",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Emulated LoRaWAN sensor for The Things Network",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--interval", type=float, default=None,
                        help="seconds between uplinks (default: UPLINK_INTERVAL or 30)")
    parser.add_argument("--count", type=int, default=0,
                        help="number of uplinks to send (0 = run until interrupted)")
    parser.add_argument("--fport", type=int, default=1, help="LoRaWAN FPort (default 1)")
    parser.add_argument("--confirmed", action="store_true",
                        help="request an acknowledgement for each uplink")
    parser.add_argument("--quiet", action="store_true", help="less output")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_env()

    cluster = get("TTN_CLUSTER", "eu1")
    if cluster not in CLUSTERS:
        raise SystemExit(f"TTN_CLUSTER must be one of {', '.join(CLUSTERS)} (got '{cluster}')")

    plan = get("TTN_FREQUENCY_PLAN", "EU868")
    interval = args.interval if args.interval is not None else float(get("UPLINK_INTERVAL", "30"))

    gateway_eui = lw.hex_to_bytes(require(
        "GATEWAY_EUI", "The EUI you entered when registering the gateway in the console."))
    dev_eui = lw.hex_to_bytes(require(
        "DEV_EUI", "Shown on the end device's Overview page in the console."))
    join_eui = lw.hex_to_bytes(get("JOIN_EUI", "0000000000000000"))
    app_key = lw.hex_to_bytes(require(
        "APP_KEY", "The AppKey generated when you registered the end device."))

    verbose = not args.quiet

    print("=" * 74)
    print("  Emulated LoRaWAN sensor -> The Things Network")
    print("=" * 74)
    print(f"  Cluster        : {cluster} ({CLUSTERS[cluster]}:1700)")
    print(f"  Frequency plan : {plan}")
    print(f"  Gateway EUI    : {gateway_eui.hex().upper()}")
    print(f"  DevEUI         : {dev_eui.hex().upper()}")
    print(f"  JoinEUI        : {join_eui.hex().upper()}")
    print(f"  Interval       : {interval:g} s"
          f"{'' if args.count == 0 else f'   Uplinks: {args.count}'}")
    print("=" * 74 + "\n")

    gateway = VirtualGateway(gateway_eui, CLUSTERS[cluster], 1700, verbose=verbose)
    gateway.start()

    device = VirtualDevice(dev_eui, join_eui, app_key, gateway,
                           frequency_plan=plan, verbose=verbose)
    sensor = SimulatedSensor()

    try:
        try:
            device.join()
        except JoinFailed as exc:
            print(f"\nJoin failed: {exc}\n")
            print("Checklist:")
            print("  1. Is the gateway registered in the console and shown as connected?")
            print("  2. Do DEV_EUI and APP_KEY match the console exactly?")
            print("  3. Does TTN_FREQUENCY_PLAN match the plan chosen for both?")
            print("  4. Is UDP port 1700 open on your network?")
            return 1

        print()
        sent = 0
        while args.count == 0 or sent < args.count:
            reading = sensor.read()
            payload = sensor.encode(reading)

            print(f"[sensor ] {json.dumps(reading)}  ->  {payload.hex().upper()} "
                  f"({len(payload)} bytes)")
            device.send(payload, fport=args.fport, confirmed=args.confirmed)
            sent += 1

            # A queued downlink arrives in the receive window right after an uplink.
            device.check_downlink(timeout=2.0)

            if args.count and sent >= args.count:
                break
            print(f"[sim    ] sleeping {interval:g}s "
                  f"({sent} uplink{'s' if sent != 1 else ''} sent)\n")
            time.sleep(interval)

        print(f"\nDone: {sent} uplinks sent, "
              f"{gateway.downlinks_received} downlinks received.")
        return 0

    except KeyboardInterrupt:
        print(f"\nStopped. {gateway.uplinks_sent} uplinks sent.")
        return 0
    finally:
        gateway.stop()


if __name__ == "__main__":
    sys.exit(main())
