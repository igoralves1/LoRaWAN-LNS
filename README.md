# LoRaWAN End-to-End — Sensor → Gateway → Network Server → Cloud

Learn LoRaWAN from scratch with a **free stack**, then carry the data all the way into
**AWS IoT Core** — with no radio hardware required.

This repository contains two tutorials and the working code behind the second one.

| Version | Covers | Hardware needed | Documents |
| --- | --- | --- | --- |
| **V1** | The Things Stack Cloud (Discovery plan), gateway + device registration, MQTT / Webhooks / Storage, local Grafana stack | Optional | [tutorial-v1.md](docs/tutorial-v1.md) · [DOCX](docs/LoRaWAN-Tutorial-V1.docx) · [PDF](docs/LoRaWAN-Tutorial-V1.pdf) |
| **V2** | The Things Network (free, no credit card), a **fully emulated LoRa sensor**, and a bridge into **AWS IoT Core** | **None** | [tutorial-v2.md](docs/tutorial-v2.md) · [DOCX](docs/LoRaWAN-Tutorial-V2.docx) · [PDF](docs/LoRaWAN-Tutorial-V2.pdf) |
| **V2-PT** | The same V2 tutorial, in Portuguese | **None** | [tutorial-v2-pt.md](docs/tutorial-v2-pt.md) · [DOCX](docs/LoRaWAN-Tutorial-V2-PT.docx) · [PDF](docs/LoRaWAN-Tutorial-V2-PT.pdf) |

All documents are formatted Arial 12 pt, double spaced, justified, with page numbers
and a full reference list.

---

## What V2 builds

```
[1] Simulated sensor        reads 23.34 °C, packs it into 5 bytes
     |   LoRaWAN frame: encrypted with AppSKey, signed with a MIC
     v
[2] Virtual gateway         Semtech UDP packet forwarder, port 1700
     v
[3] The Things Network      verifies the MIC, decrypts, runs the payload formatter
     |   MQTT over TLS, port 8883
     v
[4] Bridge (this repo)      reshapes the JSON
     |   MQTT over mutual TLS, X.509 client certificate
     v
[5] AWS IoT Core            lorawan/<device-id>/uplink
     v
[6] Rules → DynamoDB, Timestream, SNS, dashboards
```

Only steps 1 and 2 are simulated, and only at the radio layer. The LoRaWAN frames are
genuine: real OTAA join, real AES-128 payload encryption, real AES-CMAC message
integrity codes, real Semtech UDP gateway protocol. **The Things Network cannot tell
this device from a physical one.**

---

## Quickstart

```bash
# 1. Install
python3 -m venv .venv
.venv/bin/pip install -r simulator/requirements.txt

# 2. Verify the LoRaWAN crypto offline (no accounts needed)
.venv/bin/python simulator/test_lorawan_crypto.py       # -> 34 passed, 0 failed

# 3. Configure
cp .env.example .env        # then fill in TTN and AWS values

# 4. Verify the AWS leg alone
.venv/bin/python bridge/ttn_to_awsiot.py --self-test

# 5. Run it — two terminals
.venv/bin/python bridge/ttn_to_awsiot.py
.venv/bin/python simulator/run_simulation.py --interval 60
```

Before step 3 you need a free TTN account, a registered (virtual) gateway, an
application and an end device — all covered step by step in
[docs/tutorial-v2.md](docs/tutorial-v2.md), sections 6 to 10.

---

## Repository layout

```
.
├── simulator/
│   ├── lorawan_crypto.py        # LoRaWAN 1.0.x: AES-CMAC MIC, payload encryption, key derivation
│   ├── virtual_gateway.py       # Semtech UDP packet forwarder protocol (PUSH_DATA / PULL_RESP)
│   ├── virtual_device.py        # OTAA join, uplinks, downlinks, simulated sensor
│   ├── run_simulation.py        # the program you run
│   ├── test_lorawan_crypto.py   # 34 self-tests, incl. RFC 4493 AES-CMAC vectors
│   ├── payload_formatter.js     # paste into the TTN console
│   └── requirements.txt
├── bridge/
│   ├── ttn_to_awsiot.py         # TTN MQTT → AWS IoT Core (mutual TLS)
│   └── aws-iot-policy.json      # the IoT policy the certificate needs
├── docs/
│   ├── tutorial-v1.md           # V1 source + built DOCX/PDF
│   ├── tutorial-v2.md           # V2 source (English)
│   ├── tutorial-v2-pt.md        # V2 source (Portuguese)
│   └── build/
│       ├── reference.docx       # Word template: Arial 12, double spaced, justified, page numbers
│       └── build-docs.sh        # rebuilds every DOCX and PDF
├── loraenv.py                   # tiny .env loader shared by both programs
├── .env.example                 # configuration template
└── certificates/                # AWS IoT certificates — git-ignored, never committed
```

---

## The payload

Five bytes, packed by hand — which is the normal discipline in LoRaWAN, where the same
data as JSON would cost about twelve times the airtime.

| Bytes | Field | Encoding | Example `091E370E42` |
| --- | --- | --- | --- |
| 0–1 | temperature | signed 16-bit, hundredths of a degree | `0x091E` = 2334 → 23.34 °C |
| 2 | humidity | unsigned 8-bit, per cent | `0x37` = 55 → 55 % |
| 3–4 | battery | unsigned 16-bit, millivolts | `0x0E42` = 3650 → 3650 mV |

`simulator/payload_formatter.js` decodes it on the TTN Application Server, so every
integration receives named fields instead of base64.

---

## AWS IoT Core

The bridge authenticates with an X.509 client certificate over mutual TLS to:

```
a13bm01k8tg2b8-ats.iot.us-east-1.amazonaws.com:8883
```

**The certificate needs an IoT policy granting `iot:Publish`.** A policy that allows
`iot:Connect` alone produces a confusing failure: AWS accepts the connection, silently
discards the publish, and closes the socket with no error — an endless
connect–disconnect loop that looks exactly like a network fault. Attach
[bridge/aws-iot-policy.json](bridge/aws-iot-policy.json) (replacing `ACCOUNT_ID`) and
verify with `--self-test`.

---

## Security

`.env` and `certificates/` are git-ignored. They hold the LoRaWAN AppKey, the TTN API
key and the AWS private key — any of which is enough to impersonate your device or your
Thing. Verify at any time:

```bash
git check-ignore -v .env certificates/
git status --short
```

Neither should ever appear in `git status`. A secret that reaches the history must be
rotated, not just deleted.

---

## Building the documents

```bash
./docs/build/build-docs.sh          # all versions
./docs/build/build-docs.sh v2-pt    # only matching sources
```

Requires [pandoc](https://pandoc.org/) and LibreOffice. Formatting comes from
`docs/build/reference.docx`.

---

## References

The full, numbered reference lists — The Things Network, The Things Industries, the
LoRa Alliance specification, Semtech's protocol documentation, RFC 4493, and the AWS
IoT Core developer guide — are at the end of each tutorial:
[V1 §18](docs/tutorial-v1.md), [V2 §26](docs/tutorial-v2.md),
[V2-PT §26](docs/tutorial-v2-pt.md).

Key entry points:

* The Things Network console — <https://console.cloud.thethings.network>
* The Things Network LoRaWAN documentation — <https://www.thethingsnetwork.org/docs/lorawan/>
* TTN fair use policy — <https://www.thethingsnetwork.org/docs/lorawan/duty-cycle/>
* LoRaWAN 1.0.3 specification — <https://lora-alliance.org/resource_hub/lorawan-specification-v1-0-3/>
* Semtech UDP packet forwarder protocol — <https://github.com/Lora-net/packet_forwarder/blob/master/PROTOCOL.TXT>
* RFC 4493, AES-CMAC — <https://www.rfc-editor.org/rfc/rfc4493>
* AWS IoT Core developer guide — <https://docs.aws.amazon.com/iot/latest/developerguide/what-is-aws-iot.html>
* AWS IoT policy actions — <https://docs.aws.amazon.com/iot/latest/developerguide/iot-policy-actions.html>
