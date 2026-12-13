#!/usr/bin/env python3
"""
Bridge: The Things Network  ->  AWS IoT Core.

    .venv/bin/python bridge/ttn_to_awsiot.py
    .venv/bin/python bridge/ttn_to_awsiot.py --dry-run     # print, do not publish
    .venv/bin/python bridge/ttn_to_awsiot.py --self-test   # check the AWS leg only

Two MQTT connections are held open at once:

  * to TTN, authenticated with an application API key over TLS, subscribed to the
    uplink topic of every device in the application;
  * to AWS IoT Core, authenticated with the X.509 certificate and private key of a
    Thing (mutual TLS — AWS verifies our certificate and we verify Amazon's).

Why a bridge instead of a TTN webhook? AWS IoT Core authenticates MQTT clients with
client certificates, and HTTP clients with SigV4 request signatures. A TTN webhook
can do neither, so something must translate. This script is that something: it runs
on your laptop while you learn, and the same logic later moves to a container, an
EC2 instance or a Lambda behind API Gateway without changing shape.

Uplinks are republished as JSON on   {AWS_IOT_TOPIC_PREFIX}/{device_id}/uplink
Downlinks may be queued by publishing {AWS_IOT_TOPIC_PREFIX}/{device_id}/downlink
"""

from __future__ import annotations

import argparse
import base64
import json
import signal
import ssl
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from loraenv import REPO_ROOT, get, load_env, require  # noqa: E402

CLUSTERS = {
    "eu1": "eu1.cloud.thethings.network",
    "nam1": "nam1.cloud.thethings.network",
    "au1": "au1.cloud.thethings.network",
}


def timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


def log(source: str, message: str) -> None:
    print(f"{timestamp()} [{source:<7}] {message}", flush=True)


# --------------------------------------------------------------------------- #
# AWS IoT Core
# --------------------------------------------------------------------------- #

class AwsIotClient:
    """MQTT client authenticated with an X.509 certificate (mutual TLS)."""

    def __init__(self, endpoint: str, client_id: str,
                 ca_file: Path, cert_file: Path, key_file: Path):
        self.endpoint = endpoint
        self.client_id = client_id
        self.connected = False
        self.published = 0
        self.disconnects = 0
        self.on_downlink = None          # set by the bridge if downlinks are enabled

        for label, path in (("root CA", ca_file), ("certificate", cert_file),
                            ("private key", key_file)):
            if not path.exists():
                raise SystemExit(f"AWS IoT {label} not found: {path}")

        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            protocol=mqtt.MQTTv311,
        )
        # AWS IoT requires TLS 1.2 with ALPN 'x-amzn-mqtt-ca' on port 443, or plain
        # mutual TLS on 8883. Port 8883 is used here: fewer moving parts.
        self.client.tls_set(
            ca_certs=str(ca_file),
            certfile=str(cert_file),
            keyfile=str(key_file),
            tls_version=ssl.PROTOCOL_TLSv1_2,
        )
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code == 0:
            self.connected = True
            log("aws", f"connected to {self.endpoint} as '{self.client_id}'")
        else:
            log("aws", f"connection refused: {reason_code}")
            log("aws", "  usually the IoT policy does not allow iot:Connect for this "
                       "client ID, or the certificate is not ACTIVE / not attached")

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        self.connected = False
        self.disconnects += 1
        log("aws", f"disconnected ({reason_code})")

    def _on_message(self, client, userdata, message):
        if self.on_downlink:
            self.on_downlink(message.topic, message.payload)

    def connect(self, timeout: float = 15.0) -> None:
        log("aws", f"connecting to {self.endpoint}:8883 (mutual TLS)")
        self.client.connect(self.endpoint, 8883, keepalive=60)
        self.client.loop_start()

        deadline = time.time() + timeout
        while not self.connected and time.time() < deadline:
            time.sleep(0.1)
        if not self.connected:
            raise SystemExit(
                f"could not connect to AWS IoT Core within {timeout:g}s.\n"
                "  Check: certificate ACTIVE, policy attached, endpoint and region correct."
            )

    def publish(self, topic: str, payload: dict, qos: int = 1) -> None:
        result = self.client.publish(topic, json.dumps(payload), qos=qos)
        if result.rc == mqtt.MQTT_ERR_SUCCESS:
            self.published += 1
            log("aws", f"published -> {topic}")
        else:
            log("aws", f"publish failed ({result.rc}) -> {topic}")

    def subscribe(self, topic: str) -> None:
        self.client.subscribe(topic, qos=1)
        log("aws", f"subscribed <- {topic}")

    def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()


# --------------------------------------------------------------------------- #
# The Things Network
# --------------------------------------------------------------------------- #

class TtnClient:
    """MQTT client for the TTN Application Server."""

    def __init__(self, cluster: str, app_id: str, api_key: str, tenant: str = "ttn"):
        self.host = CLUSTERS[cluster]
        self.app_id = app_id
        self.username = f"{app_id}@{tenant}"
        self.connected = False
        self.uplinks = 0
        self.on_uplink = None

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv311)
        self.client.username_pw_set(self.username, api_key)
        self.client.tls_set(tls_version=ssl.PROTOCOL_TLSv1_2)   # public CA, server-auth only
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code == 0:
            self.connected = True
            log("ttn", f"connected to {self.host} as '{self.username}'")
            topic = f"v3/{self.username}/devices/+/up"
            client.subscribe(topic, qos=0)
            log("ttn", f"subscribed <- {topic}")
        else:
            log("ttn", f"connection refused: {reason_code}")
            log("ttn", "  check TTN_APP_ID and TTN_API_KEY (the key must have "
                       "'read application traffic' rights)")

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        self.connected = False
        log("ttn", f"disconnected ({reason_code})")

    def _on_message(self, client, userdata, message):
        try:
            event = json.loads(message.payload.decode())
        except ValueError:
            log("ttn", "dropped a message that was not JSON")
            return
        self.uplinks += 1
        if self.on_uplink:
            self.on_uplink(event)

    def connect(self, timeout: float = 15.0) -> None:
        log("ttn", f"connecting to {self.host}:8883 (TLS)")
        self.client.connect(self.host, 8883, keepalive=60)
        self.client.loop_start()
        deadline = time.time() + timeout
        while not self.connected and time.time() < deadline:
            time.sleep(0.1)
        if not self.connected:
            raise SystemExit(f"could not connect to TTN within {timeout:g}s")

    def queue_downlink(self, device_id: str, payload_bytes: bytes, fport: int = 1) -> None:
        topic = f"v3/{self.username}/devices/{device_id}/down/push"
        body = {"downlinks": [{
            "f_port": fport,
            "frm_payload": base64.b64encode(payload_bytes).decode(),
            "priority": "NORMAL",
        }]}
        self.client.publish(topic, json.dumps(body), qos=0)
        log("ttn", f"queued downlink -> {device_id} ({payload_bytes.hex().upper()})")

    def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()


# --------------------------------------------------------------------------- #
# Translation
# --------------------------------------------------------------------------- #

def transform(event: dict) -> tuple[str, dict]:
    """
    Turn a TTN uplink event into a flat message suited to AWS IoT rules.

    TTN's envelope is deeply nested, which makes SQL statements in AWS IoT rules
    awkward. Flattening here keeps the rules readable, for example:

        SELECT device_id, temperature, rssi FROM 'lorawan/+/uplink' WHERE temperature > 30
    """
    ids = event.get("end_device_ids", {})
    uplink = event.get("uplink_message", {})
    device_id = ids.get("device_id", "unknown")

    metadata = uplink.get("rx_metadata", [{}])
    best = metadata[0] if metadata else {}
    settings = uplink.get("settings", {}).get("data_rate", {}).get("lora", {})

    message = {
        "device_id": device_id,
        "application_id": ids.get("application_ids", {}).get("application_id"),
        "dev_eui": ids.get("dev_eui"),
        "dev_addr": ids.get("dev_addr"),
        "received_at": event.get("received_at"),
        "f_port": uplink.get("f_port"),
        "f_cnt": uplink.get("f_cnt", 0),
        "frm_payload_b64": uplink.get("frm_payload"),
        "rssi": best.get("rssi"),
        "snr": best.get("snr"),
        "gateway_id": best.get("gateway_ids", {}).get("gateway_id"),
        "spreading_factor": settings.get("spreading_factor"),
        "bandwidth": settings.get("bandwidth"),
        "consumed_airtime": uplink.get("consumed_airtime"),
        "bridge_received_at": datetime.now(timezone.utc).isoformat(),
    }

    # The decoded payload is merged in at the top level so rules can address the
    # measurements directly. It is absent if no payload formatter is configured.
    decoded = uplink.get("decoded_payload") or {}
    for key, value in decoded.items():
        message.setdefault(key, value)
    message["decoded_payload"] = decoded

    return device_id, message


# --------------------------------------------------------------------------- #
# Self-test
# --------------------------------------------------------------------------- #

def self_test(aws: AwsIotClient, topic_prefix: str) -> int:
    """
    Publish one synthetic message so the AWS leg can be verified on its own.

    AWS IoT reports an unauthorised publish by closing the connection rather than
    returning an error, so the check that matters is whether we are still connected
    a moment after publishing.
    """
    device_id = "simulated-sensor-selftest"
    payload = {
        "device_id": device_id,
        "temperature": 23.45,
        "humidity": 56,
        "battery": 3650,
        "source": "bridge self-test",
        "bridge_received_at": datetime.now(timezone.utc).isoformat(),
    }
    topic = f"{topic_prefix}/{device_id}/uplink"

    log("test", "publishing one synthetic uplink to AWS IoT Core")
    log("test", f"  subscribe to '{topic_prefix}/#' in the AWS IoT MQTT test client")

    disconnects_before = aws.disconnects
    aws.publish(topic, payload)
    time.sleep(3.0)

    if aws.disconnects > disconnects_before:
        print()
        log("test", "FAILED — AWS closed the connection immediately after the publish.")
        log("test", "  This is how AWS IoT reports an unauthorised publish: no error,")
        log("test", "  just a disconnection. The policy attached to the certificate")
        log("test", f"  must allow iot:Publish on 'topic/{topic_prefix}/*'.")
        log("test", "  Use bridge/aws-iot-policy.json — see tutorial V2, section 16.3.")
        return 1

    log("test", f"OK — {aws.published} message published, connection still open.")
    return 0


# --------------------------------------------------------------------------- #

def main() -> int:
    parser = argparse.ArgumentParser(description="Bridge TTN uplinks to AWS IoT Core")
    parser.add_argument("--dry-run", action="store_true",
                        help="print transformed messages without publishing to AWS")
    parser.add_argument("--self-test", action="store_true",
                        help="publish one synthetic message to AWS and exit")
    parser.add_argument("--downlinks", action="store_true",
                        help="also relay AWS downlink commands back to TTN")
    args = parser.parse_args()

    load_env()

    endpoint = require("AWS_IOT_ENDPOINT", "e.g. xxxx-ats.iot.us-east-1.amazonaws.com")
    client_id = get("AWS_IOT_CLIENT_ID", "lorawan-bridge")
    topic_prefix = get("AWS_IOT_TOPIC_PREFIX", "lorawan")
    # CERT_DIR may be relative (to the repository root) or absolute.
    cert_dir = Path(get("CERT_DIR", "certificates"))
    if not cert_dir.is_absolute():
        cert_dir = REPO_ROOT / cert_dir

    aws = AwsIotClient(
        endpoint=endpoint,
        client_id=client_id,
        ca_file=cert_dir / get("AWS_IOT_CA_FILE", "AmazonRootCA1.pem"),
        cert_file=cert_dir / require("AWS_IOT_CERT_FILE"),
        key_file=cert_dir / require("AWS_IOT_KEY_FILE"),
    )

    print("=" * 74)
    print("  The Things Network  ->  AWS IoT Core bridge")
    print("=" * 74)
    print(f"  AWS endpoint : {endpoint}")
    print(f"  Client ID    : {client_id}")
    print(f"  Topic prefix : {topic_prefix}/<device-id>/uplink")
    print("=" * 74 + "\n")

    if args.dry_run and args.self_test:
        raise SystemExit(
            "--dry-run and --self-test are mutually exclusive: the self-test exists "
            "to publish to AWS, which --dry-run suppresses."
        )

    if not args.dry_run:
        aws.connect()

    if args.self_test:
        code = self_test(aws, topic_prefix)
        aws.stop()
        return code

    cluster = get("TTN_CLUSTER", "eu1")
    ttn = TtnClient(
        cluster=cluster,
        app_id=require("TTN_APP_ID", "the Application ID from the TTN console"),
        api_key=require("TTN_API_KEY", "Applications > Integrations > MQTT > new API key"),
        tenant=get("TTN_TENANT", "ttn"),
    )

    def handle_uplink(event: dict) -> None:
        device_id, message = transform(event)
        decoded = message.get("decoded_payload") or {}
        summary = ", ".join(f"{k}={v}" for k, v in decoded.items()) or "no decoded payload"
        log("ttn", f"uplink from {device_id}  FCnt={message['f_cnt']}  "
                   f"RSSI={message['rssi']}  {summary}")

        if args.dry_run:
            print(json.dumps(message, indent=2))
            return
        aws.publish(f"{topic_prefix}/{device_id}/uplink", message)

    ttn.on_uplink = handle_uplink
    ttn.connect()

    if args.downlinks and not args.dry_run:
        def handle_downlink(topic: str, raw: bytes) -> None:
            # Expected: {"payload_hex": "01", "f_port": 1} on <prefix>/<device>/downlink
            parts = topic.split("/")
            device_id = parts[1] if len(parts) > 2 else None
            try:
                body = json.loads(raw.decode())
                payload = bytes.fromhex(body.get("payload_hex", ""))
            except ValueError as exc:
                log("aws", f"bad downlink command on {topic}: {exc}")
                return
            if device_id and payload:
                ttn.queue_downlink(device_id, payload, int(body.get("f_port", 1)))

        aws.on_downlink = handle_downlink
        aws.subscribe(f"{topic_prefix}/+/downlink")

    stopping = False

    def shutdown(signum, frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    log("bridge", "running — press Ctrl-C to stop")
    while not stopping:
        time.sleep(0.5)

    print()
    log("bridge", f"stopping: {ttn.uplinks} uplinks received, {aws.published} published")
    ttn.stop()
    if not args.dry_run:
        aws.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
