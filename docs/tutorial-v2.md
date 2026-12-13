---
title: "LoRaWAN End-to-End with The Things Network and AWS IoT Core"
subtitle: "From an Emulated Sensor to the Cloud — A Complete Beginner's Tutorial — Version 2 (V2)"
author: "Igor Alves"
date: "Version 2 (V2) — 3 August 2026"
lang: en
---

# Contents

**Part I — Understanding**

1. What You Will Build
2. LoRaWAN Explained from Zero
3. The Four Roles in Every LoRaWAN Network
4. Keys, Identifiers and the Join Procedure
5. What Is Real and What Is Simulated Here

**Part II — The Things Network**

6. Creating Your Free TTN Account
7. Registering the Virtual Gateway
8. Creating the Application
9. Registering the Simulated End Device
10. Writing the Payload Formatter

**Part III — The Emulated Sensor**

11. Installing the Simulator
12. Running Your First Uplink
13. Reading the Live Data Tab
14. Anatomy of the Frames You Just Sent

**Part IV — AWS IoT Core**

15. How TTN and AWS IoT Core Are Connected
16. Preparing AWS IoT Core
17. Creating the TTN MQTT API Key
18. Running the Bridge
19. Verifying Data in AWS IoT Core
20. Doing Something With the Data

**Part V — Going Further**

21. Downlinks: Sending Commands Back to the Device
22. Troubleshooting
23. Fair Use and Security
24. Command Reference
25. Glossary
26. References

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Part I — Understanding

# 1. What You Will Build

By the end of this tutorial a simulated temperature sensor on your computer will be
sending encrypted LoRaWAN frames to The Things Network, and those measurements will
arrive in your AWS IoT Core account, where you can route them to a database, a
dashboard or an alarm.

You need no radio hardware, no gateway and no sensor. You need a computer, a free
account on The Things Network, and an AWS account. Everything else in this tutorial
is software you will run locally.

The complete path a measurement travels is this:

    [1] Simulated sensor           reads 23.34 °C, packs it into 5 bytes
         |
         |  LoRaWAN frame: encrypted with AppSKey, signed with a MIC
         v
    [2] Virtual gateway            wraps the frame in JSON
         |
         |  Semtech UDP packet forwarder protocol, port 1700
         v
    [3] The Things Network         checks the MIC, decrypts the payload,
         |                         runs the payload formatter
         |  MQTT over TLS, port 8883
         v
    [4] Bridge on your computer    reshapes the JSON, re-publishes it
         |
         |  MQTT over mutual TLS, port 8883, X.509 client certificate
         v
    [5] AWS IoT Core               topic lorawan/<device-id>/uplink
         |
         v
    [6] Rules, databases, alarms, dashboards

Steps 1 and 2 are simulated. Steps 3, 4, 5 and 6 are exactly what a commercial
deployment uses. That is the point of this tutorial: everything above the radio is
real, so what you learn transfers directly to physical hardware later.

**A note on the difference from Version 1.** V1 of this guide covered The Things
Stack Cloud, which requires a credit card, and stopped at the network server. V2
uses The Things Network Community Edition, which is free and needs no card, uses a
fully emulated device instead of hardware, and continues all the way into AWS IoT
Core.

# 2. LoRaWAN Explained from Zero

## 2.1 The problem LoRaWAN solves

Imagine a water meter in a basement, a soil probe in a field, or a parking sensor
under asphalt. Each one must run for years on a small battery, send a few bytes now
and then, and cost almost nothing. Wi-Fi is far too power-hungry. A cellular modem
costs too much and drains the battery. Bluetooth does not reach far enough.

LoRaWAN was designed for exactly this: very small amounts of data, sent very
infrequently, over several kilometres, by devices that sleep almost all the time
and cost a few dollars.

The trade-off is severe and must be understood before anything else. A LoRaWAN
device typically sends **ten to fifty bytes**, perhaps **once every fifteen
minutes**, at a data rate between **250 bits and 50 kilobits per second**. That is
not a typing error: a single uplink can occupy the airwaves for over a second, and
a photograph would take days to transmit. LoRaWAN is not slow internet. It is a
telemetry system for numbers.

## 2.2 LoRa is not LoRaWAN

These two names are constantly confused, and keeping them apart makes everything
else clearer.

**LoRa** is a radio modulation technique, owned by Semtech. It is the physical
layer: how bits become radio waves. Its trick is *chirp spread spectrum*, where each
symbol is a tone sweeping across the band. A receiver can recover such a chirp even
when it is weaker than the background noise, which is why LoRa reaches so far.

**LoRaWAN** is the protocol built on top of LoRa, specified by the LoRa Alliance. It
defines addressing, encryption, acknowledgements, the join procedure, and how
gateways and servers cooperate.

An analogy: LoRa is the electrical signalling on an Ethernet cable, while LoRaWAN is
TCP/IP. This tutorial simulates the LoRa part and implements the LoRaWAN part
faithfully.

## 2.3 Spreading factor, or why range costs time

LoRa lets a device choose a **spreading factor** between SF7 and SF12. A higher
spreading factor spreads each bit over more chirps, making the signal easier to
recover from noise, so the range grows — and the transmission takes longer.

| Spreading factor | Relative range | Time to send 12 bytes | Bit rate (125 kHz) |
| --- | --- | --- | --- |
| SF7 | shortest | about 60 ms | 5470 bit/s |
| SF9 | medium | about 200 ms | 1760 bit/s |
| SF12 | longest | about 1400 ms | 250 bit/s |

A device at SF12 uses roughly twenty times more airtime, and therefore roughly
twenty times more battery, than the same device at SF7. This is why LoRaWAN networks
run **Adaptive Data Rate (ADR)**: the network watches the signal quality of your
uplinks and tells the device to use the fastest spreading factor that still works
reliably. Our simulator claims SF7, which is what a device close to a gateway
would use.

## 2.4 Frequencies, regions and the duty cycle

LoRaWAN uses licence-free sub-GHz bands, and those differ by country. You must pick
the right **frequency plan**, and the same one must be configured on the device, on
the gateway and on the network server.

| Region | Frequency plan | TTN cluster |
| --- | --- | --- |
| Europe | EU868 (863–870 MHz) | eu1 |
| United States, Canada | US915, sub-band 2 | nam1 |
| Brazil, Australia | AU915, sub-band 2 | nam1 (Brazil) or au1 |
| Most of Asia | AS923 | au1 or eu1 |

Because these bands are shared with everyone, regulators cap how long a transmitter
may occupy them. In Europe the rule is a **1 % duty cycle**: after a transmission of
one second, the device must stay silent on that sub-band for 99 seconds. This is
enforced by law and by the network. It is the reason LoRaWAN devices send rarely,
and the reason downlinks are precious: the *gateway* is also duty-cycle limited, so
a network that sends many commands quickly runs out of permitted airtime.

## 2.5 Device classes

| Class | Listening behaviour | Battery | Typical use |
| --- | --- | --- | --- |
| **A** | Opens two short receive windows, 1 s and 2 s after each uplink, and is otherwise deaf | Years | Almost everything |
| **B** | Class A plus scheduled receive slots synchronised by beacons | Months | Devices needing predictable commands |
| **C** | Listens continuously except while transmitting | Mains power | Actuators, streetlights |

Almost all real devices are Class A, including the one you will simulate. The
consequence is important and often surprising to beginners: **you cannot send a
command to a Class A device whenever you like.** The server must wait for the device
to speak first, then answer within a one-second window. A downlink queued now might
be delivered fifteen minutes from now.

# 3. The Four Roles in Every LoRaWAN Network

Every LoRaWAN system, from a hobby project to a national utility rollout, contains
the same four roles.

**The end device** is the sensor. It holds the cryptographic keys, reads a
measurement, packs it into bytes and transmits. It has no IP address, no idea which
gateway will hear it, and no permanent connection to anything.

**The gateway** is a listening post. It demodulates whatever LoRa frames it hears,
timestamps them, and forwards them over the internet to the network server. A
gateway does not decrypt anything and does not know which application a frame
belongs to. It is deliberately dumb, which is why gateways are cheap and why a
device is not tied to any particular one.

**The Network Server (LNS)** is the brain. It receives frames from every gateway,
discards duplicates when several gateways heard the same transmission, verifies the
MIC to confirm the frame is authentic, manages frame counters to block replays,
runs ADR, handles the join procedure, and decides when and through which gateway to
send a downlink.

**The Application Server** decrypts the application payload, runs your payload
formatter to turn bytes into JSON, and delivers the result over MQTT, webhooks or
storage. In The Things Network, the Network Server and the Application Server are
parts of the same product, The Things Stack, which is why the console shows them
together.

This division explains a fact that confuses many beginners: **the gateway owner
cannot read your data.** Payload encryption is end-to-end between the device and the
Application Server. Running your device through a stranger's gateway is safe, and
that is precisely what the community network is built on.

# 4. Keys, Identifiers and the Join Procedure

## 4.1 The three things a device is born with

An OTAA device is provisioned with exactly three values.

| Value | Size | What it is |
| --- | --- | --- |
| **DevEUI** | 8 bytes | A globally unique serial number for this device, like a MAC address |
| **JoinEUI** (older name: AppEUI) | 8 bytes | Identifies the join server that owns the device. On TTN, all-zeros is fine |
| **AppKey** | 16 bytes | The root secret. Everything else is derived from it. It must never leave the device or the network server |

## 4.2 What happens during a join

1. The device sends a **Join-Request**, containing the JoinEUI, the DevEUI and a
   **DevNonce** — a counter that increases with every attempt. The message is signed
   with the AppKey, but not encrypted; anyone listening can see the DevEUI.
2. The network looks up the DevEUI, finds the matching AppKey, and verifies the
   signature. A wrong AppKey stops the process here, silently.
3. The network checks the DevNonce has never been used before. This blocks an
   attacker from recording a join and replaying it later. It also explains a
   frequent beginner error: if you restart a simulator that resets its DevNonce to
   zero, the network rejects the join as a replay.
4. The network replies with a **Join-Accept**, containing its own **AppNonce**, a
   **NetID**, and a freshly allocated **DevAddr** — a short 4-byte address used from
   now on instead of the long DevEUI.
5. Both sides now derive two session keys from the AppKey and the two nonces:
   * **NwkSKey**, shared with the network server, used to sign every frame;
   * **AppSKey**, shared with the application server, used to encrypt the payload.

The AppKey itself is never transmitted. Because a new DevNonce produces new session
keys, every join creates a fresh session. That is the security advantage of OTAA
over ABP, where the session keys are burned in at manufacture and never change.

## 4.3 What travels in a normal uplink

After joining, a data frame looks like this:

    MHDR | DevAddr | FCtrl | FCnt | FPort | FRMPayload (encrypted) | MIC
     1B  |   4B    |  1B   |  2B  |  1B   |      0-242 bytes       | 4B

* **DevAddr** — the short session address, not the DevEUI. Uplinks do not reveal the
  device's permanent identity.
* **FCnt** — the frame counter, incremented on every uplink. The network rejects a
  counter that repeats or moves backwards, which is what defeats replay attacks.
* **FPort** — an application-level port number from 1 to 223, letting one device
  send several kinds of message. Port 0 is reserved for network MAC commands.
* **FRMPayload** — your data, encrypted with the AppSKey.
* **MIC** — four bytes of AES-CMAC over the whole frame, keyed with the NwkSKey. It
  proves the frame is authentic and unmodified.

Notice how little overhead there is: thirteen bytes of header and signature. That
frugality is the whole design.

# 5. What Is Real and What Is Simulated Here

Beginners are often told to "simulate an uplink" from the TTN console. That button
exists and is useful, but it injects a payload directly into the Application Server,
skipping the radio, the join, the encryption and the network server entirely. You
see data appear, but you learn nothing about LoRaWAN.

This tutorial takes the harder and far more instructive path.

| Layer | In this tutorial | Notes |
| --- | --- | --- |
| Radio modulation | **Simulated** | No LoRa chip; frames are handed to the gateway in software |
| Radio metadata (RSSI, SNR, frequency) | **Simulated** | Plausible values are generated |
| LoRaWAN frame construction | **Real** | Genuine MHDR, FCnt, FPort, encrypted payload |
| MIC and payload encryption | **Real** | AES-128 exactly as the specification requires |
| OTAA join and key derivation | **Real** | A true Join-Request and Join-Accept exchange |
| Gateway protocol | **Real** | Semtech UDP packet forwarder, the same one physical gateways use |
| Network server | **Real** | The Things Network, production infrastructure |
| Payload formatter | **Real** | Runs on TTN's servers |
| MQTT integration | **Real** | The public TTN MQTT broker |
| AWS IoT Core | **Real** | Your own AWS account, mutual TLS |

In other words: The Things Network cannot tell your simulated device from a physical
one. It verifies real MICs and decrypts real ciphertext. If you later buy a physical
sensor, you will change nothing in Parts II, IV and V of this tutorial.

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Part II — The Things Network

# 6. Creating Your Free TTN Account

The Things Network Community Edition is free, requires no credit card, and runs the
same software as the commercial product. It is funded by The Things Industries and
governed by a fair use policy described in Section 23.

**Step 1.** Open <https://www.thethingsnetwork.org/> and choose **Sign up**, or go
directly to the account service at <https://account.thethingsnetwork.org/>.

**Step 2.** Create a *The Things ID* account with your e-mail address, a username
and a password. The username becomes part of your identity across the network, so
choose something durable.

**Step 3.** Confirm your e-mail address by clicking the link that arrives in your
inbox. Until you do, the console will refuse to create gateways or applications.

**Step 4.** Open the console at <https://console.cloud.thethings.network> and choose
your **cluster**. This is the regional deployment that will host your data:

| Cluster | Region served | Host name |
| --- | --- | --- |
| **eu1** | Europe, Africa, most of Asia | eu1.cloud.thethings.network |
| **nam1** | North and South America | nam1.cloud.thethings.network |
| **au1** | Australia, New Zealand, parts of Asia | au1.cloud.thethings.network |

Your login works on all three, but gateways, applications and devices belong to one
cluster only. **Write down which cluster you chose** — it appears in every host name
and every MQTT topic for the rest of this tutorial. If you are unsure, `eu1` works
from anywhere, since this device is simulated and no radio regulation applies.

**Step 5.** Accept the terms of the Community Edition when prompted. You now have a
free, production-grade LoRaWAN network server.

# 7. Registering the Virtual Gateway

Even though our gateway has no radio, it must be registered. Two reasons: the
network will only route downlinks — including the Join-Accept, without which nothing
works — to a gateway it recognises, and the console gives you a live view of the
traffic your simulator produces.

**Step 1.** In the console, open **Gateways**, then **Register gateway**.

**Step 2.** Fill in the form:

| Field | Value | Explanation |
| --- | --- | --- |
| **Gateway EUI** | `B827EBFFFE000001` | Any 16 hexadecimal digits you like. Real gateways derive this from their Ethernet MAC address; the `B827EB` prefix belongs to Raspberry Pi, which is what most hobby gateways are built on. If the console says the EUI is taken, change the last digits |
| **Gateway ID** | filled automatically | A lowercase name, unique across the whole network |
| **Gateway name** | `Virtual Gateway` | Free text, for your own benefit |
| **Frequency plan** | e.g. *Europe 863-870 MHz (SF9 for RX2 - recommended)* | Must match `TTN_FREQUENCY_PLAN` in your configuration file later |
| **Require authenticated connection** | **leave unticked** | Our simulator uses the plain UDP protocol, which has no authentication. Ticking this would refuse its traffic |
| **Generate API key** | not needed | Only used by LoRa Basics Station gateways |

**Step 3.** Click **Register gateway**. Note the EUI you chose: it goes into
`GATEWAY_EUI` in Section 11.

> **Why unauthenticated UDP is acceptable here.** The Semtech UDP protocol predates
> modern security practice and identifies a gateway only by its EUI. Real
> deployments should prefer LoRa Basics Station, which uses TLS and an API key. For
> a simulated gateway carrying simulated measurements, UDP is the right level of
> complexity — but do not carry real business data over it.

# 8. Creating the Application

An **application** groups devices that belong together and owns the integrations
that deliver their data. One application can hold thousands of devices.

**Step 1.** Open **Applications**, then **Create application**.

**Step 2.** Set the **Application ID**, for example `lorawan-aws-tutorial`. It must
be lowercase, may contain dashes, and must be unique across the entire community
network — so `test` or `demo` will be rejected. This ID becomes part of your MQTT
username later, so choose it deliberately.

**Step 3.** Optionally add a name and description, then click **Create
application**.

# 9. Registering the Simulated End Device

**Step 1.** Inside your application, open **End devices**, then **Register end
device**.

**Step 2.** Choose **Enter end device specifics manually**. The device repository
option is for real commercial hardware, which ours is not.

**Step 3.** Fill in the activation and profile settings:

| Field | Value | Why |
| --- | --- | --- |
| **Frequency plan** | the same one you gave the gateway | Device, gateway and server must agree |
| **LoRaWAN version** | **LoRaWAN Specification 1.0.3** | The version our simulator implements |
| **Regional Parameters version** | **RP001 Regional Parameters 1.0.3 revision A** | Matches the MAC version |
| **Activation mode** | **Over the air activation (OTAA)** | Gives fresh session keys on every join |
| **Additional settings → Class** | Class A | The default |

**Step 4.** Provide the identifiers:

* **JoinEUI**: enter `0000000000000000` and click **Confirm**. All-zeros is
  acceptable on TTN and means "no external join server".
* **DevEUI**: click **Generate** to have TTN allocate one from its own block. Using
  a generated DevEUI avoids colliding with a real device.
* **AppKey**: click **Generate**. This is the root secret; treat it like a password.
* **End device ID**: a lowercase name such as `simulated-sensor-01`. This is the
  name that will appear in your AWS IoT topic.

**Step 5.** Click **Register end device**.

**Step 6.** On the device's **Overview** page, copy the **DevEUI**, **JoinEUI** and
**AppKey**. Use the copy buttons rather than retyping: a single wrong hexadecimal
digit produces a join failure with no useful error message anywhere.

> **The most common beginner mistake.** The console shows these values
> most-significant byte first, but they travel over the air least-significant byte
> first. Our simulator performs that reversal for you, so paste exactly what the
> console displays and change nothing.

# 10. Writing the Payload Formatter

Our sensor sends five bytes. Without help, the console and every integration will
show only base64 such as `CR43DkI=`. A **payload formatter** is a small JavaScript
function, running on TTN's servers, that turns those bytes into named fields.

**Step 1.** In your application, open **Payload formatters**, then **Uplink**.

**Step 2.** Choose **Custom JavaScript formatter**.

**Step 3.** Paste the contents of `simulator/payload_formatter.js` from this
repository. Its core is:

```javascript
function decodeUplink(input) {
  var bytes = input.bytes;

  // Two's complement: values above 0x7FFF are negative temperatures.
  var rawTemperature = (bytes[0] << 8) | bytes[1];
  if (rawTemperature & 0x8000) { rawTemperature -= 0x10000; }

  return {
    data: {
      temperature: rawTemperature / 100,        // degrees Celsius
      humidity: bytes[2],                       // per cent
      battery: (bytes[3] << 8) | bytes[4]       // millivolts
    },
    warnings: [],
    errors: []
  };
}
```

The five bytes are laid out as follows:

| Bytes | Field | Encoding | Example `091E370E42` |
| --- | --- | --- | --- |
| 0–1 | temperature | signed 16-bit, hundredths of a degree | `0x091E` = 2334 → 23.34 °C |
| 2 | humidity | unsigned 8-bit, per cent | `0x37` = 55 → 55 % |
| 3–4 | battery | unsigned 16-bit, millivolts | `0x0E42` = 3650 → 3650 mV |

**Step 4.** Use the **Test** panel: enter the byte string `09 1E 37 0E 42` and
confirm the output shows 23.34, 55 and 3650. Testing here, before any device is
running, saves a great deal of confusion later.

**Step 5.** Click **Save changes**.

> **Why not just send JSON?** `{"temperature":23.34,"humidity":55,"battery":3650}`
> is 48 bytes against our 5. At SF12 those 48 bytes take about 2.6 seconds of
> airtime instead of 0.4, exhausting the legal duty cycle roughly six times faster
> and draining the battery accordingly. Packing bytes by hand is not premature
> optimisation in LoRaWAN; it is the basic discipline of the technology.

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Part III — The Emulated Sensor

# 11. Installing the Simulator

The simulator is written in Python and needs two libraries: `pycryptodome` for
AES-128 and AES-CMAC, and `paho-mqtt` for the bridge in Part IV.

**Step 1.** Open a terminal in the repository directory and create an isolated
environment:

```bash
cd ~/Documents/LoRaWAN-LNS
python3 -m venv .venv
.venv/bin/pip install -r simulator/requirements.txt
```

**Step 2.** Verify that the cryptography is correct before trusting it:

```bash
.venv/bin/python simulator/test_lorawan_crypto.py
```

You should see `34 passed, 0 failed`. Four of those tests are the official AES-CMAC
vectors from RFC 4493, so a pass proves the MIC calculation matches the standard
rather than merely being self-consistent.

**Step 3.** Create your configuration file:

```bash
cp .env.example .env
```

**Step 4.** Edit `.env` and fill in the values from Sections 6 to 9:

```bash
TTN_CLUSTER=eu1                      # the cluster you chose
TTN_FREQUENCY_PLAN=EU868             # must match gateway and device
GATEWAY_EUI=B827EBFFFE000001         # the EUI you registered
DEV_EUI=70B3D57ED0060000             # from the device Overview page
JOIN_EUI=0000000000000000
APP_KEY=0123456789ABCDEF0123456789ABCDEF
UPLINK_INTERVAL=30
```

`.env` is listed in `.gitignore`. Never commit it: it contains the AppKey, which is
the root secret of your device.

# 12. Running Your First Uplink

Start the simulator:

```bash
.venv/bin/python simulator/run_simulation.py --count 3
```

A successful run looks like this:

```
==========================================================================
  Emulated LoRaWAN sensor -> The Things Network
==========================================================================
  Cluster        : eu1 (eu1.cloud.thethings.network:1700)
  Frequency plan : EU868
  Gateway EUI    : B827EBFFFE000001
  DevEUI         : 70B3D57ED0060000
==========================================================================

[gateway] gateway B827EBFFFE000001 -> eu1.cloud.thethings.network:1700 (UDP)
[device ] join attempt 1/3 (DevNonce=1)
[gateway] uplink   23 bytes  868.3 MHz  SF7BW125  00D3AD1F...
[gateway] downlink  33 bytes  868.3 MHz  SF7BW125
[device ] joined. DevAddr=260BXXXX NetID=000013
[device ]   NwkSKey=...
[device ]   AppSKey=...

[sensor ] {"temperature": 22.31, "humidity": 54.8, "battery": 3650}
[sensor ] -> 08B7370E42 (5 bytes)
[device ] uplink FCnt=0 FPort=1 payload=08B7370E42
[gateway] uplink   18 bytes  868.1 MHz  SF7BW125  40CDAB0B26...
```

Read that carefully, because every line corresponds to something you studied in
Part I. The 23-byte uplink is the Join-Request from Section 4.2. The 33-byte
downlink is the Join-Accept. The `DevAddr` is the short session address the network
allocated. The 18-byte uplink is 13 bytes of header and MIC plus your 5 bytes of
measurement.

**Useful options:**

```bash
SIM=".venv/bin/python simulator/run_simulation.py"

$SIM                 # run until Ctrl-C
$SIM --count 10      # send ten uplinks
$SIM --interval 60   # one per minute
$SIM --confirmed     # request acknowledgements
```

The simulator stores its DevNonce and frame counter in
`simulator/.state-<deveui>.json` so that stopping and restarting does not produce a
replay that the network would reject. Delete that file only if you also delete and
re-register the device in the console.

# 13. Reading the Live Data Tab

Open your application in the console and watch **Live data**. This view is the most
valuable debugging tool in LoRaWAN, and learning to read it is worth more than any
amount of guesswork.

A healthy first run shows, in order:

| Event | Meaning |
| --- | --- |
| **Accept join-request** | The MIC was valid: your AppKey and DevEUI are correct |
| **Successfully processed join-request** | Session keys derived, DevAddr allocated |
| **Forward uplink data message** | A data frame arrived, the MIC checked out, the payload decrypted |

Click any uplink to expand it. You will see:

* `f_cnt` — the frame counter, incrementing by one each time;
* `f_port` — 1, as our device sets;
* `frm_payload` — the base64 of your five bytes;
* `decoded_payload` — temperature, humidity and battery, produced by your formatter;
* `rx_metadata` — RSSI, SNR and the gateway that heard it, invented by our simulator;
* `consumed_airtime` — how long the transmission occupied the band.

If `decoded_payload` is missing, the payload formatter is not saved or has an error.
If nothing appears at all, go to Section 22.

# 14. Anatomy of the Frames You Just Sent

It is worth pausing to see exactly what the simulator built, because this is what a
real device puts on the air.

**The Join-Request** — 23 bytes:

    00                      MHDR: join-request
    0000000000000000        JoinEUI, byte-reversed
    0000 06D0 7ED5 B370     DevEUI, byte-reversed
    0100                    DevNonce = 1, little-endian
    A1B2C3D4                MIC: AES-CMAC over everything above, keyed with AppKey

**The uplink** — 18 bytes for a 5-byte measurement:

    40                      MHDR: unconfirmed data up
    CDAB0B26                DevAddr, byte-reversed
    80                      FCtrl: ADR enabled
    0000                    FCnt = 0, little-endian
    01                      FPort = 1
    3F7A19C2E8              FRMPayload: your 5 bytes, encrypted with AppSKey
    9E4C1A77                MIC: AES-CMAC over the frame, keyed with NwkSKey

Three details deserve attention. First, the payload is encrypted, so the gateway
owner and anyone listening on the radio see only ciphertext. Second, the MIC is
computed over a pseudo-header containing the DevAddr and the *full* 32-bit frame
counter, even though only its lower 16 bits are transmitted — which binds each frame
to one device at one point in a sequence. Third, the DevEUI appears only in the
join; ordinary uplinks use the short DevAddr, so a passive listener cannot trivially
track a device across sessions.

The implementation is in `simulator/lorawan_crypto.py`, written to be read: every
function corresponds to a numbered section of the LoRaWAN specification.

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Part IV — AWS IoT Core

# 15. How TTN and AWS IoT Core Are Connected

Your measurements are now in The Things Network. Getting them into AWS IoT Core
requires understanding one obstacle.

AWS IoT Core accepts two kinds of client: MQTT clients that present an **X.509
client certificate**, and HTTP clients that sign each request with **AWS SigV4**
credentials. A TTN webhook can do neither — it sends a plain HTTPS POST with
optional static headers. So the two systems cannot be wired together directly.

Something must sit between them and translate. The options are:

| Approach | How it works | Verdict |
| --- | --- | --- |
| **MQTT bridge** (used here) | A small program subscribes to TTN's MQTT broker and republishes to AWS IoT Core using the certificate | Simplest to understand, no AWS charges, runs anywhere |
| Webhook → API Gateway → Lambda | TTN posts to API Gateway; a Lambda publishes to IoT Core | Serverless, but three more services to configure and debug |
| AWS IoT Core for LoRaWAN | AWS runs its own network server; gateways connect to AWS directly | A different architecture entirely — it replaces TTN rather than integrating with it |

We use the bridge. It is 300 lines of readable Python, it costs nothing, and it
makes the data flow visible while you are learning. The same logic later moves into
a container or a Lambda without changing shape.

The bridge holds two MQTT connections open at once:

    TTN broker                          AWS IoT Core
    eu1.cloud.thethings.network:8883    a13bm01k8tg2b8-ats.iot.us-east-1.amazonaws.com:8883
    TLS + username/API key              mutual TLS + X.509 client certificate
              \                                    /
               \                                  /
                +--- bridge/ttn_to_awsiot.py ----+
                      subscribe v3/.../up
                      reshape the JSON
                      publish lorawan/<device>/uplink

# 16. Preparing AWS IoT Core

You need three things in AWS: a **Thing** (the cloud's record of a device), a
**certificate** (its identity), and a **policy** (what that identity may do). This
tutorial assumes the first two already exist — the certificates in the
`certificates/` directory of this repository belong to a Thing named
**Kurc-Building-Central** — and concentrates on the third, because the policy is
where almost every AWS IoT problem originates.

## 16.1 Find your endpoint

Each AWS account has its own IoT endpoint. In the console it is under **Settings**;
from the command line:

```bash
aws iot describe-endpoint --endpoint-type iot:Data-ATS --region us-east-1
```

The endpoint used throughout this tutorial is:

    a13bm01k8tg2b8-ats.iot.us-east-1.amazonaws.com

The `-ats` suffix matters: it means the endpoint presents a certificate chained to
the Amazon Trust Services root, which is the `AmazonRootCA1.pem` file in the
`certificates/` directory. An older endpoint without `-ats` would need a different
root certificate.

## 16.2 The four files

| File | Role |
| --- | --- |
| `AmazonRootCA1.pem` | Amazon's root certificate. Your client uses it to verify that it is really talking to AWS |
| `Kurc-Building-Central-certificate.pem.crt` | Your client certificate. AWS uses it to identify you |
| `Kurc-Building-Central-private.pem.key` | The matching private key. **This is a secret.** Anyone holding it can act as this Thing |
| `Kurc-Building-Central-public.pem.key` | The public key. Not needed by the bridge; keep it for reference |

The `certificates/` directory is listed in `.gitignore`. Private keys must never be
committed to a repository, and AWS cannot reissue a private key — if it leaks, the
only remedy is to revoke the certificate and create a new one.

## 16.3 The policy — the step that catches everyone

An AWS IoT policy is attached to the *certificate* and lists the MQTT operations it
may perform. There are four, and they are separate:

| Action | Grants | Resource format |
| --- | --- | --- |
| `iot:Connect` | Opening a connection with a given client ID | `client/<client-id>` |
| `iot:Publish` | Sending on a topic | `topic/<topic>` |
| `iot:Subscribe` | Requesting a subscription | `topicfilter/<filter>` |
| `iot:Receive` | Actually receiving on a subscribed topic | `topic/<topic>` |

Attach the following policy to your certificate, replacing `ACCOUNT_ID` with your
12-digit AWS account number and adjusting the region if needed. It is also saved as
`bridge/aws-iot-policy.json`.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "iot:Connect",
      "Resource": "arn:aws:iot:us-east-1:ACCOUNT_ID:client/Kurc-Building-Central"
    },
    {
      "Effect": "Allow",
      "Action": "iot:Publish",
      "Resource": "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/lorawan/*"
    },
    {
      "Effect": "Allow",
      "Action": "iot:Subscribe",
      "Resource": "arn:aws:iot:us-east-1:ACCOUNT_ID:topicfilter/lorawan/*"
    },
    {
      "Effect": "Allow",
      "Action": "iot:Receive",
      "Resource": "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/lorawan/*"
    }
  ]
}
```

To attach it in the console: **AWS IoT Core → Security → Policies → Create policy**,
paste the JSON, then **Security → Certificates → your certificate → Actions →
Attach policy**.

> **Read this before you debug anything.** When a policy allows `iot:Connect` but
> not `iot:Publish`, AWS IoT does not return an error. It accepts the connection,
> silently discards the offending publish, and closes the socket. The client library
> reports only a generic disconnection and then reconnects, producing an endless
> connect–disconnect loop that looks exactly like a network fault. The certificates
> shipped with this repository were verified against the endpoint above and behave
> precisely this way: the connection is accepted and held indefinitely, and any
> publish causes an immediate disconnection. **Attaching a policy with `iot:Publish`
> is a required step, not an optional one.**

## 16.4 Verify the AWS side on its own

Before involving TTN, prove the AWS leg works:

```bash
.venv/bin/python bridge/ttn_to_awsiot.py --self-test
```

This connects with the certificate and publishes one synthetic message to
`lorawan/simulated-sensor-selftest/uplink`. In another window, open the AWS console:
**AWS IoT Core → Test → MQTT test client**, subscribe to `lorawan/#`, and re-run the
command. The message should appear, and the program should end with:

```
[test   ] OK — 1 message published, connection still open.
```

If the policy is missing `iot:Publish`, the self-test detects the tell-tale
disconnection and says so explicitly, exiting with status 1:

```
[test   ] FAILED — AWS closed the connection immediately after the publish.
[test   ]   This is how AWS IoT reports an unauthorised publish: no error,
[test   ]   just a disconnection. The policy attached to the certificate
[test   ]   must allow iot:Publish on 'topic/lorawan/*'.
```

In that case, return to Section 16.3.

# 17. Creating the TTN MQTT API Key

**Step 1.** In the TTN console, open your application, then **Integrations**, then
**MQTT**.

**Step 2.** Note the **Public address** (`eu1.cloud.thethings.network`) and the
**Username**, which has the form `<application-id>@ttn`. The `@ttn` suffix is the
tenant name of the Community Edition; on The Things Stack Cloud it would be your own
tenant ID.

**Step 3.** Click **Generate new API key**. **Copy it immediately** — it is shown
once and cannot be retrieved afterwards. The key starts with `NNSXS.`.

**Step 4.** Add both values to `.env`:

```bash
TTN_APP_ID=lorawan-aws-tutorial
TTN_API_KEY=NNSXS.XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
TTN_TENANT=ttn

AWS_IOT_ENDPOINT=a13bm01k8tg2b8-ats.iot.us-east-1.amazonaws.com
AWS_IOT_CLIENT_ID=Kurc-Building-Central
AWS_IOT_TOPIC_PREFIX=lorawan
CERT_DIR=certificates
AWS_IOT_CERT_FILE=Kurc-Building-Central-certificate.pem.crt
AWS_IOT_KEY_FILE=Kurc-Building-Central-private.pem.key
```

# 18. Running the Bridge

You now need two terminals: one for the sensor, one for the bridge.

**Terminal 1 — the bridge:**

```bash
.venv/bin/python bridge/ttn_to_awsiot.py
```

```
17:42:10 [aws    ] connecting to a13bm01k8tg2b8-ats.iot....:8883 (mutual TLS)
17:42:10 [aws    ] connected as 'Kurc-Building-Central'
17:42:11 [ttn    ] connected as 'lorawan-aws-tutorial@ttn'
17:42:11 [ttn    ] subscribed <- v3/lorawan-aws-tutorial@ttn/devices/+/up
17:42:11 [bridge ] running — press Ctrl-C to stop
```

**Terminal 2 — the sensor:**

```bash
.venv/bin/python simulator/run_simulation.py --interval 30
```

Within a second of each uplink, the bridge reports:

```
17:42:45 [ttn    ] uplink from simulated-sensor-01  FCnt=0  RSSI=-97
                   temperature=22.31, humidity=54.8, battery=3650
17:42:45 [aws    ] published -> lorawan/simulated-sensor-01/uplink
```

That line is the whole tutorial in one place: a measurement invented by a Python
object, wrapped in a genuine LoRaWAN frame, routed through a real network server on
another continent, and delivered into your own AWS account.

**Useful options:**

```bash
BRIDGE=".venv/bin/python bridge/ttn_to_awsiot.py"

$BRIDGE --dry-run     # print the JSON, publish nothing
$BRIDGE --self-test   # test the AWS leg alone
$BRIDGE --downlinks   # also relay commands back to TTN
```

# 19. Verifying Data in AWS IoT Core

Open **AWS IoT Core → Test → MQTT test client** and subscribe to `lorawan/#`. Each
uplink arrives as a flat JSON document:

```json
{
  "device_id": "simulated-sensor-01",
  "application_id": "lorawan-aws-tutorial",
  "dev_eui": "70B3D57ED0060000",
  "dev_addr": "260BXXXX",
  "received_at": "2026-08-03T17:42:45.123456789Z",
  "f_port": 1,
  "f_cnt": 0,
  "frm_payload_b64": "CLc3DkI=",
  "rssi": -97,
  "snr": 7.2,
  "gateway_id": "virtual-gateway",
  "spreading_factor": 7,
  "bandwidth": 125000,
  "consumed_airtime": "0.056576s",
  "temperature": 22.31,
  "humidity": 54.8,
  "battery": 3650,
  "decoded_payload": { "temperature": 22.31, "humidity": 54.8, "battery": 3650 }
}
```

The decoded measurements appear twice: nested under `decoded_payload`, as TTN sends
them, and flattened at the top level. The flattening is done by the `transform`
function in the bridge, and its purpose is to make AWS IoT rule SQL readable — you
can write `SELECT temperature FROM ...` instead of navigating three levels of
nesting.

# 20. Doing Something With the Data

Data sitting in an MQTT topic is not yet useful. **AWS IoT Rules** subscribe to a
topic filter, run a SQL statement over each message, and forward the result to
another AWS service.

Create one under **AWS IoT Core → Message routing → Rules → Create rule**.

**Example 1 — store every reading in DynamoDB.**

```sql
SELECT device_id, f_cnt, temperature, humidity, battery, rssi, snr,
       timestamp() AS ts
FROM 'lorawan/+/uplink'
```

Action: *DynamoDB v2*, with `device_id` as partition key and `ts` as sort key.

**Example 2 — alert when a room gets too hot.**

```sql
SELECT device_id, temperature, timestamp() AS ts
FROM 'lorawan/+/uplink'
WHERE temperature > 30
```

Action: *SNS*, publishing to a topic with your e-mail subscribed.

**Example 3 — flag devices whose battery is failing.**

```sql
SELECT device_id, battery
FROM 'lorawan/+/uplink'
WHERE battery < 3200
```

**Example 4 — a time series for dashboards.** Send the same selection to *Amazon
Timestream*, then visualise it with Amazon Managed Grafana or a local Grafana
instance.

A word on cost: AWS IoT Core's free tier covers far more messages than this tutorial
generates, and one device sending every thirty seconds produces about 2,880 messages
a day. The services you route *into* — DynamoDB, Timestream, SNS — have their own
pricing, so create them deliberately and delete them when you have finished
experimenting.

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Part V — Going Further

# 21. Downlinks: Sending Commands Back to the Device

A downlink travels the reverse path: AWS → bridge → TTN → gateway → device. Recall
from Section 2.5 that a Class A device listens only in the two short windows
following its own uplink, so a downlink queued now is delivered after the device
next transmits — up to `UPLINK_INTERVAL` seconds later.

**Step 1.** Start the bridge with downlink relaying enabled:

```bash
.venv/bin/python bridge/ttn_to_awsiot.py --downlinks
```

It subscribes to `lorawan/+/downlink` on AWS IoT Core.

**Step 2.** In the AWS MQTT test client, publish to
`lorawan/simulated-sensor-01/downlink`:

```json
{ "payload_hex": "003C", "f_port": 2 }
```

**Step 3.** The bridge converts the hexadecimal to base64 and publishes to TTN's
`down/push` topic. TTN queues it. At the device's next uplink, the network server
schedules the transmission, and the simulator prints:

```
[device ] downlink FPort=2 payload=003C MIC=ok
```

`003C` is 60 in two bytes — by the convention in `payload_formatter.js`, an
instruction to switch to a sixty-second reporting interval. A real device would
parse those bytes and change its behaviour; extending `virtual_device.py` to act on
them is an excellent exercise.

Downlinks are scarce. The gateway is bound by the same duty-cycle limits as the
device, and every downlink blocks the gateway from receiving while it transmits.
Send configuration changes, not a stream of commands.

# 22. Troubleshooting

## 22.1 Nothing appears in the TTN console

| Check | How |
| --- | --- |
| Is the gateway registered? | Console → Gateways. The EUI must match `GATEWAY_EUI` exactly |
| Is UDP port 1700 outbound open? | Corporate and campus networks often block it. Try a phone hotspot |
| Is the cluster right? | A gateway registered on `eu1` will never see traffic sent to `nam1` |
| Is the gateway "connected"? | The gateway's Live data tab should show status messages every 30 seconds |

## 22.2 The join never succeeds

This is the most common failure, and it has four causes.

| Symptom | Cause | Fix |
| --- | --- | --- |
| No join-request in the console | Traffic is not reaching TTN | See 22.1 |
| "Join-request received" then nothing | The DevEUI is not registered in this application | Re-check the DevEUI, character by character |
| MIC error on the join-request | The AppKey does not match | Copy the AppKey again from the console |
| "DevNonce has already been used" | The simulator's state file was deleted, or the device was re-registered | Delete `simulator/.state-*.json` **and** reset the device's join nonces in the console (End device → General settings → Join settings → Resets join nonces) |
| Join-request accepted but no Join-Accept arrives | The gateway is not registered, so the network has nowhere to send the downlink | Register the gateway (Section 7) |

## 22.3 Uplinks arrive but `decoded_payload` is missing

The payload formatter is not saved, is on the wrong application, or throws an error.
Open **Payload formatters → Uplink**, use the **Test** panel with `09 1E 37 0E 42`,
and read the `errors` array.

## 22.4 The bridge connects to AWS and immediately disconnects

The IoT policy is missing `iot:Publish`, or the topic in the policy does not match
the topic being used. See Section 16.3. This produces no error message from AWS —
only a disconnection — so it is easy to mistake for a network problem.

## 22.5 The bridge cannot connect to AWS at all

| Message | Cause |
| --- | --- |
| `certificate verify failed` | Wrong root CA. Use `AmazonRootCA1.pem` with an `-ats` endpoint |
| `Connection refused` / timeout | Wrong endpoint or region, or port 8883 blocked |
| Connects then drops with no publish | Another client is using the same client ID. AWS allows only one connection per client ID and disconnects the older one |

## 22.6 The bridge connects but no uplinks arrive from TTN

Check the API key rights: it needs **read application traffic**. Confirm
`TTN_APP_ID` matches the console exactly, and that `TTN_TENANT` is `ttn` for the
Community Edition. Confirm the simulator is actually running and its uplinks are
visible in the console's Live data.

## 22.7 Uplinks are rejected after a restart

The frame counter moved backwards. The simulator persists it in
`simulator/.state-<deveui>.json`; if that file is lost, rejoin by deleting it and
letting the device perform a fresh join, which resets the counter legitimately.

# 23. Fair Use and Security

## 23.1 The Things Network fair use policy

The Community Edition is free because everyone keeps their usage modest. The
published guidance is:

* an average of **30 seconds of uplink airtime per device per day** — roughly
  20–30 messages a day at SF12, or several hundred at SF7;
* at most **10 downlink messages per device per day**, including acknowledgements;
* gateways should be open to all community traffic.

Our default of one uplink every thirty seconds at SF7 uses about 160 seconds of
airtime a day, which exceeds the guidance. That is acceptable for a short learning
session, but **do not leave the simulator running for days**. Use `--count` while
experimenting, and raise `UPLINK_INTERVAL` to 300 seconds or more for anything
long-running. This matters: the community network is a shared resource paid for by
other people's gateways.

## 23.2 Protecting your keys

| Secret | Where it lives | If it leaks |
| --- | --- | --- |
| **AppKey** | `.env`, TTN console | Anyone can impersonate your device. Regenerate it and rejoin |
| **TTN API key** | `.env` | Anyone can read your data and queue downlinks. Revoke it in the console |
| **AWS private key** | `certificates/` | Anyone can act as your Thing. Deactivate the certificate in AWS and issue a new one |

Both `.env` and `certificates/` are in `.gitignore`. Verify with:

```bash
git check-ignore -v .env certificates/
git status --short
```

Neither should appear in the output of `git status`. If a secret has ever been
committed, removing it in a later commit is not enough — it remains in the history,
and it must be rotated.

## 23.3 What LoRaWAN protects, and what it does not

Payloads are encrypted end-to-end from the device to the Application Server, so
gateway operators cannot read them. Frames are signed, so they cannot be forged or
modified. Frame counters block replays.

But metadata is not secret. A passive listener can see the DevAddr, the frame
counter, the payload length and the transmission timing. Traffic analysis on a
device that transmits only when a door opens still reveals when the door opened.
Encrypt the meaning, not just the bytes, when that matters.

# 24. Command Reference

```bash
# Setup, once
python3 -m venv .venv
.venv/bin/pip install -r simulator/requirements.txt
cp .env.example .env                       # then edit .env

# Verify the LoRaWAN crypto (offline, no account needed)
.venv/bin/python simulator/test_lorawan_crypto.py

# Verify the AWS leg alone
.venv/bin/python bridge/ttn_to_awsiot.py --self-test

# Normal operation, two terminals
.venv/bin/python bridge/ttn_to_awsiot.py
.venv/bin/python simulator/run_simulation.py --interval 60

# Watch TTN directly, without AWS
mosquitto_sub -h eu1.cloud.thethings.network -p 8883 --capath /etc/ssl/certs/ \
  -u "lorawan-aws-tutorial@ttn" -P "NNSXS.YOUR_KEY" \
  -t "v3/+/devices/+/up" -v

# Confirm no secret is tracked by git
git check-ignore -v .env certificates/
```

**Repository layout**

| Path | Purpose |
| --- | --- |
| `simulator/lorawan_crypto.py` | LoRaWAN 1.0.x AES-CMAC, encryption, key derivation |
| `simulator/virtual_gateway.py` | Semtech UDP packet forwarder protocol |
| `simulator/virtual_device.py` | OTAA join, uplinks, the simulated sensor |
| `simulator/run_simulation.py` | The program you run |
| `simulator/test_lorawan_crypto.py` | 34 self-tests, including RFC 4493 vectors |
| `simulator/payload_formatter.js` | Paste into the TTN console |
| `bridge/ttn_to_awsiot.py` | TTN MQTT → AWS IoT Core |
| `bridge/aws-iot-policy.json` | The IoT policy the certificate needs |
| `.env.example` | Configuration template |

# 25. Glossary

**ABP** — Activation By Personalisation. Session keys are burned into the device
instead of being negotiated. Simpler and weaker than OTAA.

**ADR** — Adaptive Data Rate. The network instructs a device to use the fastest
spreading factor that still works reliably.

**AppKey** — The 16-byte root secret of an OTAA device. All session keys derive
from it.

**AppSKey** — Application Session Key. Encrypts the payload between the device and
the Application Server.

**Application Server** — Decrypts payloads, runs formatters, delivers data to
integrations.

**Class A / B / C** — How often a device listens for downlinks. See Section 2.5.

**DevAddr** — The 4-byte short address assigned during the join, used in every
subsequent frame.

**DevEUI** — The 8-byte permanent serial number of a device.

**DevNonce** — A counter included in each Join-Request, which the network remembers
to block replays.

**Downlink** — A message from the network to the device.

**Duty cycle** — The legal limit on how long a transmitter may occupy a frequency
band.

**FCnt** — Frame counter. Increments with every uplink; the network rejects repeats.

**FPort** — An application port number, 1 to 223, distinguishing message types.
Port 0 carries MAC commands.

**FRMPayload** — The encrypted application payload inside a frame.

**Gateway** — A receiver that forwards LoRa frames to the network server. Cannot
decrypt payloads.

**JoinEUI (AppEUI)** — An 8-byte identifier of the join server. Usually all zeros
on TTN.

**LNS** — LoRaWAN Network Server. Handles MICs, deduplication, ADR and scheduling.

**LoRa** — The radio modulation. **LoRaWAN** — The protocol above it.

**MIC** — Message Integrity Code. Four bytes of AES-CMAC proving a frame is
authentic.

**mutual TLS (mTLS)** — Both sides present certificates. AWS IoT Core requires it
for MQTT.

**NwkSKey** — Network Session Key. Signs and verifies frames between the device and
the network server.

**OTAA** — Over-The-Air Activation. The device joins and receives fresh session
keys. Recommended.

**Payload formatter** — JavaScript running on the Application Server that converts
raw bytes into named fields.

**RSSI / SNR** — Received signal strength and signal-to-noise ratio. LoRa decodes
successfully at negative SNR.

**Semtech UDP packet forwarder** — The original, unauthenticated protocol between a
gateway and a network server, on UDP port 1700.

**Spreading factor (SF7–SF12)** — Trades data rate for range. See Section 2.3.

**Thing** — In AWS IoT Core, the cloud's record of a device, to which certificates
and policies attach.

**Uplink** — A message from the device to the network.

# 26. References

1. The Things Network. *Community Edition console*.
   <https://console.cloud.thethings.network>
2. The Things Network. *Account registration (The Things ID)*.
   <https://account.thethingsnetwork.org/>
3. The Things Network. *LoRaWAN documentation for beginners*.
   <https://www.thethingsnetwork.org/docs/lorawan/>
4. The Things Network. *Fair Use Policy*.
   <https://www.thethingsnetwork.org/docs/lorawan/duty-cycle/>
5. The Things Industries. *Adding gateways*.
   <https://www.thethingsindustries.com/docs/gateways/>
6. The Things Industries. *Adding devices*.
   <https://www.thethingsindustries.com/docs/devices/>
7. The Things Industries. *Payload formatters*.
   <https://www.thethingsindustries.com/docs/integrations/payload-formatters/>
8. The Things Industries. *MQTT server, topics and API keys*.
   <https://www.thethingsindustries.com/docs/integrations/mqtt/>
9. The Things Network. *lorawan-stack* source repository.
   <https://github.com/TheThingsNetwork/lorawan-stack>
10. LoRa Alliance. *LoRaWAN 1.0.3 Specification*.
    <https://lora-alliance.org/resource_hub/lorawan-specification-v1-0-3/>
11. LoRa Alliance. *RP002 Regional Parameters*.
    <https://lora-alliance.org/resource_hub/rp2-1-0-3-lorawan-regional-parameters/>
12. Semtech. *LoRa and LoRaWAN technical overview*.
    <https://lora-developers.semtech.com/documentation/tech-papers-and-guides/lora-and-lorawan/>
13. Semtech. *packet_forwarder — the Semtech UDP protocol specification*.
    <https://github.com/Lora-net/packet_forwarder/blob/master/PROTOCOL.TXT>
14. IETF. *RFC 4493 — The AES-CMAC Algorithm*.
    <https://www.rfc-editor.org/rfc/rfc4493>
15. Amazon Web Services. *AWS IoT Core developer guide*.
    <https://docs.aws.amazon.com/iot/latest/developerguide/what-is-aws-iot.html>
16. Amazon Web Services. *AWS IoT Core policy actions and resources*.
    <https://docs.aws.amazon.com/iot/latest/developerguide/iot-policy-actions.html>
17. Amazon Web Services. *Device certificates and mutual authentication*.
    <https://docs.aws.amazon.com/iot/latest/developerguide/device-certs-your-own.html>
18. Amazon Web Services. *AWS IoT rules and SQL reference*.
    <https://docs.aws.amazon.com/iot/latest/developerguide/iot-rules.html>
19. Amazon Web Services. *AWS IoT Core endpoints*.
    <https://docs.aws.amazon.com/iot/latest/developerguide/iot-connect-devices.html>
20. Eclipse Foundation. *Paho MQTT Python client*.
    <https://eclipse.dev/paho/index.php?page=clients/python/index.php>
21. PyCryptodome. *Cryptographic library for Python*.
    <https://pycryptodome.readthedocs.io/>
22. The Things Network. *Gateway coverage map*.
    <https://www.thethingsnetwork.org/map>
23. ChirpStack. *Alternative open-source LoRaWAN Network Server*.
    <https://www.chirpstack.io/>
24. Pandoc. *Document converter used to build this tutorial*.
    <https://pandoc.org/>

---

*Version 2 (V2). Companion repository: `simulator/`, `bridge/` and `.env.example`
contain every program referenced above.*
