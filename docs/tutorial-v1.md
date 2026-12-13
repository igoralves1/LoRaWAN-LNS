---
title: "LoRaWAN End-to-End: From Sensor to Network Server and Application"
subtitle: "A Free, Hands-On Tutorial with The Things Stack — Version 1 (V1)"
author: "Igor Alves"
date: "Version 1 (V1) — 3 August 2026"
lang: en
---

# Contents

1. Introduction
2. Why This Stack Is Free
3. LoRaWAN Concepts in Brief
4. Prerequisites
5. Creating a Free The Things Stack Cloud Account
6. Registering a Gateway
7. Creating an Application
8. Registering an End Device
9. Decoding the Payload
10. Consuming the Data in Your Application
11. Learning Without Hardware
12. Self-Hosting the Network Server
13. Security Considerations
14. Troubleshooting
15. Suggested Learning Path
16. Conclusion
17. Document Information
18. References

# 1. Introduction

This tutorial describes, from beginning to end, how to build a complete LoRaWAN chain using only
free resources: a sensor (the end device) transmits over the air to a gateway, the gateway
forwards the radio packets to a LoRaWAN Network Server (LNS), and the Network Server delivers
decoded data to your own application. The Network Server used throughout is **The Things
Stack**, a production-grade, open-source LoRaWAN stack that is also offered as a hosted service
with a free tier.

The document is written as a learning path. Every section can be completed in order, and
Sections 11 and 12 explain how to practise the entire chain even if you own no hardware at all.
All external sources are listed in Section 18, and each link also appears inline where it is
first relevant.

The end-to-end architecture is the following:

    Sensor (end device)
        |  LoRa radio, 868 / 915 MHz
        v
    Gateway (packet forwarder)
        |  Semtech UDP or LoRa Basics Station over TLS
        v
    The Things Stack  (Network Server + Application Server)
        |  MQTT, Webhooks, Storage Integration
        v
    Your application  (Node-RED, InfluxDB, Grafana, custom code)

The responsibilities of each layer, and the free option chosen for each one, are summarised
below.

| Layer | Role | Free option used here |
| --- | --- | --- |
| End device | Reads a sensor and transmits an uplink | Heltec, LilyGO or RAK module, or a simulated uplink |
| Gateway | Forwards raw LoRa packets to the LNS | The Things Indoor Gateway, RAK7268, or public TTN coverage |
| Network Server | De-duplicates, handles the MAC layer, security and ADR | The Things Stack Cloud, Discovery plan |
| Application Server | Decrypts and decodes the payload, runs integrations | Included in The Things Stack |
| Application | Stores, visualises and acts on the data | MQTT client, Node-RED, InfluxDB OSS, Grafana OSS |

# 2. Why This Stack Is Free

**The Things Stack Cloud, Discovery plan.** The Discovery plan is a free tier intended for
evaluation and learning. It provides a real, hosted, production-grade Network Server with a
limited number of gateways and end devices. A credit card is requested for identity
verification only; the free tier itself is not charged. Plan details are published at
<https://www.thethingsindustries.com/stack/plans/>.

**The Things Network Community Edition.** An entirely free alternative, with no credit card
required, running the same software under a fair-use policy. Its console is at
<https://console.cloud.thethings.network>. Every step from Section 6 onwards is identical; only
the sign-up procedure differs, as noted at the end of Section 5.

**The Things Stack Open Source.** The same Network Server, licensed under the AGPL and
self-hostable with Docker, as described in Section 12.

**The application side.** Node-RED, InfluxDB OSS, Grafana OSS and Eclipse Mosquitto are open
source and run locally at no cost.

The only money you may spend is on hardware, and even that is optional while learning.

# 3. LoRaWAN Concepts in Brief

**LoRa and LoRaWAN are not the same thing.** LoRa is the physical layer: a chirp spread spectrum
modulation operating in sub-GHz licence-free ISM bands. LoRaWAN is the MAC layer and the network
architecture built on top of it, specified by the LoRa Alliance
(<https://lora-alliance.org/lorawan-specification/>).

**Topology.** LoRaWAN uses a star-of-stars topology. End devices are not associated with a
particular gateway: they simply transmit, and every gateway in range forwards whatever it hears.
De-duplication, MAC-layer handling, adaptive data rate and security all happen in the Network
Server, which is why the gateway can remain a simple, stateless packet forwarder.

**Device classes.** Class A devices open two short receive windows after each uplink; this is
the lowest-power mode and the default. Class B adds scheduled ping slots synchronised by gateway
beacons. Class C keeps a receive window open almost continuously, and is suited to mains-powered
devices.

**Activation.** Over-The-Air Activation (OTAA) is the recommended method: the device is
provisioned with a DevEUI, a JoinEUI (formerly called AppEUI) and an AppKey, performs a join
procedure, and derives fresh session keys. Activation By Personalisation (ABP) hard-codes the
session keys instead; it is simpler but weaker, and frame-counter management becomes a practical
problem. Use OTAA unless a specific constraint forbids it.

**Regional parameters.** The frequency plan must match your country, for example EU868 in
Europe, US915 in North America, and AU915, AS923 or IN865 elsewhere. The end device, the gateway
and the Network Server must all be configured with the same plan, otherwise nothing will ever be
received.

**Duty cycle.** In the European EU868 band, transmitters are legally limited to approximately a
one per cent duty cycle per sub-band. This is a hard design constraint: payloads must be small
and infrequent. Payloads are measured in bytes, not kilobytes, so structured formats such as
JSON must never be sent over the air. Instead, pack raw bytes on the device and decode them on
the Application Server, as shown in Section 9.

# 4. Prerequisites

For creating the account described in Section 5 you need a valid e-mail address and a valid
credit card, the latter for identity verification only. The credit card is not required if you
choose The Things Network Community Edition instead.

For the complete chain with real hardware you need a LoRaWAN gateway, or coverage from a public
community gateway near you, which can be checked on the coverage map at
<https://www.thethingsnetwork.org/map>. You also need a LoRaWAN end device or development board,
together with its DevEUI, JoinEUI and AppKey.

On your own computer, a browser is sufficient for the console work. The application sections
additionally use the `mosquitto-clients` package for MQTT, and optionally Docker and Node.js.

# 5. Creating a Free The Things Stack Cloud Account

## 5.1 Choose a cluster

Open The Things Stack Console at <https://console.cloud.thethings.network> and select the
geographical cluster closest to you, for example Europe 1, North America 1 or Australia 1. Your
account works across all clusters, but this first selection reduces latency for your initial
setup.

## 5.2 Start the sign-up process

On the plan selection page, choose the free **Discovery** plan and click **Get Started for
Free**.

## 5.3 Create your account

Fill in the registration form with your e-mail address and a strong password. After clicking to
create the account you will receive a verification e-mail. Verify your e-mail address by
clicking the link it contains.

## 5.4 Set up your tenant and network

On the next page you configure your personal tenant, that is, your own instance of the network.
Three fields are requested.

| Field | What to enter |
| --- | --- |
| Network Name | A clear, human-readable name, for example `MyLoRaNetwork` |
| Network ID / Tenant ID | A technical identifier of 3 to 36 characters, using only lowercase letters, digits and dashes, for example `my-lora-tenant` |
| Cluster | The same cluster chosen in step 5.1 |

## 5.5 Configure the administrator user

Enter the details of the main administrator of this network. This e-mail address may be the same
as the billing e-mail address.

## 5.6 Finalise and launch

Click **Launch The Things Stack Cloud**. You will receive two further e-mails: one to validate
the administrator's e-mail address, and one containing a link to create a password for the
administrator user.

## 5.7 Log in

Once the administrator password has been set, follow the link to go to the console and log in
with the administrator credentials, using either the username or the e-mail address together
with the password. At this point you have a free, production-grade LoRaWAN Network Server ready
for learning and development. The official account-creation documentation is at
<https://www.thethingsindustries.com/docs/getting-started/cloud-hosted/create-account/>.

## 5.8 Note: the route without a credit card

If you prefer not to register a payment card, create a free The Things Network Community Edition
account instead. Go to <https://console.cloud.thethings.network>, choose a cluster, and sign up
with a The Things ID account at <https://account.thethingsnetwork.org/>. The console, the
command-line interface and every step from Section 6 onwards are exactly the same; what differs
is the fair-use policy and the absence of a service-level agreement.

# 6. Registering a Gateway

This section may be skipped if you rely on public community coverage rather than your own
gateway.

In the Console, open **Gateways** and then **Register gateway**. Enter the Gateway EUI, the
sixteen hexadecimal digits printed on the device or shown in its own web interface. The Gateway
ID is derived automatically and must be lowercase and unique within your tenant; the gateway
name is free text, for example `office-roof-gw`. Select the frequency plan matching both your
region and your devices, for example *Europe 863-870 MHz (SF9 for RX2 - recommended)*. You may
also tick **Require authenticated connection**, which is recommended when using LoRa Basics
Station, and generate an API key for the gateway credentials. Finally, click **Register
gateway**.

The gateway itself must then be pointed at the Network Server. Two protocols are in common use.

| Protocol | Server address | Notes |
| --- | --- | --- |
| Semtech UDP packet forwarder | `eu1.cloud.thethings.network:1700` | Legacy, unauthenticated, easiest to configure |
| LoRa Basics Station (LNS) | `wss://eu1.cloud.thethings.network:8887` | Recommended: TLS with an API key |

Replace `eu1` with `nam1` or `au1` for the other clusters. Gateway documentation is available at
<https://www.thethingsindustries.com/docs/gateways/>, and the Basics Station protocol itself is
documented by Semtech at
<https://lora-developers.semtech.com/build/software/lora-basics/lora-basics-for-gateways/>.

To verify the result, open the gateway's **Live data** tab. You should see a `Gateway connected`
event followed by periodic `Gateway status received` events.

# 7. Creating an Application

An application is the container that groups a set of end devices together with their
integrations. In the Console, open **Applications** and then **Create application**. Provide an
Application ID, which must be lowercase, may contain dashes, and must be unique, for example
`env-sensors`. The application name and description are free text. Click **Create application**
to finish. See <https://www.thethingsindustries.com/docs/integrations/adding-applications/> for
the reference documentation.

# 8. Registering an End Device

Open your application, then **End devices**, then **Register end device**.

Whenever possible, choose *Select the end device in the LoRaWAN Device Repository* and pick the
brand, model, hardware version and firmware version. The device profile, comprising the region,
the MAC version and the device class, is then filled in for you. If your device is not in the
repository, choose *Enter end device specifics manually* and provide the frequency plan, which
must match the gateway, the LoRaWAN version, for example MAC V1.0.3, and the Regional Parameters
version, for example RP001 Regional Parameters 1.0.3 revision A.

Select **Over the air activation (OTAA)** as the activation mode, then enter the credentials,
which must match those compiled into the device firmware exactly. The DevEUI is eight bytes and
unique to the device; it is normally supplied by the vendor, but the console can generate one.
The JoinEUI, also called AppEUI, is eight bytes, and a value of `0000000000000000` is acceptable
for testing. The AppKey is sixteen bytes; use the generate button and copy the value into the
device firmware. Finally, give the device a lowercase End device ID, for example
`eui-70b3d57ed0060000`, and click **Register end device**.

Power up the device and watch the **Live data** tab. The expected sequence is a `Join request`,
followed by a `Join accept`, followed by `Forward uplink data message` events. Device
documentation is available at <https://www.thethingsindustries.com/docs/devices/>.

# 9. Decoding the Payload

Uplinks arrive at the Application Server as raw bytes, carried in the base64-encoded
`frm_payload` field. To receive structured JSON instead, add a payload formatter. In the console,
open the application or the individual end device, then **Payload formatters**, then **Uplink**,
and choose **Custom JavaScript formatter**.

The example below decodes a five-byte payload consisting of a signed two-byte temperature in
hundredths of a degree Celsius, a one-byte relative humidity in per cent, and a two-byte battery
voltage in millivolts.

```javascript
function decodeUplink(input) {
  var b = input.bytes;
  var rawTemp = (b[0] << 8) | b[1];
  if (rawTemp & 0x8000) { rawTemp -= 0x10000; }   // two's complement

  return {
    data: {
      temperature: rawTemp / 100,     // degrees Celsius
      humidity:    b[2],              // per cent
      battery:     (b[3] << 8) | b[4] // millivolts
    },
    warnings: [],
    errors: []
  };
}
```

Use the built-in **Test** panel with a sample byte string before saving the formatter. Once
saved, the decoded object is available as `uplink_message.decoded_payload` in every integration.
The formatter reference is at
<https://www.thethingsindustries.com/docs/integrations/payload-formatters/>.

# 10. Consuming the Data in Your Application

## 10.1 MQTT

The MQTT integration lets your application subscribe to a live stream of events. Open the
application, then **Integrations**, then **MQTT**, and generate a new API key. The username is
formed as `{application-id}@{tenant-id}` and the password is the generated API key. A
subscription then looks as follows.

```bash
mosquitto_sub -h eu1.cloud.thethings.network -p 8883 --capath /etc/ssl/certs/ \
  -u "env-sensors@my-lora-tenant" \
  -P "NNSXS.XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX" \
  -t "v3/+/devices/+/up" -v
```

Uplinks are published on `v3/{app}@{tenant}/devices/{device-id}/up`, and downlinks are queued by
publishing to `v3/{app}@{tenant}/devices/{device-id}/down/push`. The following command queues a
single-byte downlink on port 1.

```bash
mosquitto_pub -h eu1.cloud.thethings.network -p 8883 --capath /etc/ssl/certs/ \
  -u "env-sensors@my-lora-tenant" -P "NNSXS.XXXX..." \
  -t "v3/env-sensors@my-lora-tenant/devices/eui-70b3d57ed0060000/down/push" \
  -m '{"downlinks":[{"f_port":1,"frm_payload":"AQ==","priority":"NORMAL"}]}'
```

The MQTT reference, including the full topic list, is at
<https://www.thethingsindustries.com/docs/integrations/mqtt/>.

## 10.2 Webhooks

Where MQTT pulls, webhooks push. Open **Integrations**, then **Webhooks**, then **Add webhook**.
Select a template, such as Node-RED, AWS IoT, Datacake, TagoIO or Ubidots, or choose a custom
webhook and set the base URL, the JSON format, and the message types you wish to receive, such
as uplink messages and join accepts. The Things Stack then performs an HTTP POST to your
endpoint for each selected event. See
<https://www.thethingsindustries.com/docs/integrations/webhooks/>.

## 10.3 Storage Integration

Enabling the Storage Integration causes recent uplinks to be retained by the Application Server,
where they can later be retrieved through the Application Server API. This is the simplest way
to backfill a dashboard after a period of downtime. See
<https://www.thethingsindustries.com/docs/integrations/storage/>.

## 10.4 A free local dashboard

A complete visualisation stack can be run locally with three containers.

```bash
docker run -d --name influxdb -p 8086:8086 influxdb:2
docker run -d --name grafana  -p 3000:3000 grafana/grafana-oss
docker run -d --name nodered  -p 1880:1880 nodered/node-red
```

In Node-RED (<https://nodered.org/>), build a flow that begins with an `mqtt in` node using the
credentials from Section 10.1, passes through a `json` node and a `function` node that maps the
fields of `decoded_payload`, and ends in an `influxdb out` node. Grafana
(<https://grafana.com/oss/grafana/>) is then configured with InfluxDB
(<https://www.influxdata.com/>) as a data source, and the panels are built on top of it. Every
component in this section is open source and free of charge.

# 11. Learning Without Hardware

The console can simulate traffic, which means the entire application side of the chain can be
developed before any hardware arrives. Open the end device, then **Messaging**, then **Simulate
uplink**, and enter an FPort together with a hexadecimal payload. The Application Server runs
your payload formatter and triggers every integration exactly as a real device would, so
Sections 9 and 10 can be completed in full this way.

Gateway-side traffic can likewise be generated with a Semtech UDP packet-forwarder simulator, or
with equivalent tools such as the ChirpStack simulator at
<https://github.com/brocaar/chirpstack-simulator>, against a locally hosted stack. Finally, if a
community gateway already covers your address, an end device on its own is sufficient, with no
gateway purchase at all.

# 12. Self-Hosting the Network Server

The Things Stack Open Source is licensed under the AGPL and can be run on your own machine,
which is valuable when you want to inspect MAC commands and Join Server behaviour directly, or
operate a network with no dependency on the public Internet.

```bash
git clone https://github.com/TheThingsNetwork/lorawan-stack.git
cd lorawan-stack/docker-compose
# follow the documentation: initialise the databases, then run `docker compose up`
```

The Docker deployment guide is at <https://www.thethingsindustries.com/docs/enterprise/docker/>
and the source repository is at <https://github.com/TheThingsNetwork/lorawan-stack>. A
well-established alternative open-source Network Server is ChirpStack,
at <https://www.chirpstack.io/>.

# 13. Security Considerations

Root keys and credentials must never be committed to version control. The AppKey, the NwkKey,
console API keys and MQTT passwords all belong in an environment file excluded by `.gitignore`,
or in a dedicated secrets manager. If an AppKey has ever been exposed, rotate it and force the
device to re-join.

Prefer OTAA to ABP, because session keys are renegotiated on every join and frame counters are
managed for you. Where the gateway supports it, prefer LoRa Basics Station over TLS to the plain
Semtech UDP packet forwarder, which is neither authenticated nor encrypted on the backhaul.
Finally, issue a separate API key for each integration, granting only the narrowest rights that
integration requires, so that a single leaked credential can be revoked in isolation.

# 14. Troubleshooting

The Console's **Live data** tab, available for each gateway, application and end device, is the
single most useful debugging tool in the system. Read it from the top down before changing any
configuration. The table below lists the failures most often met when starting out.

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| No `Join request` appears | Device out of range, wrong frequency plan, or missing antenna | Check gateway coverage and align the region on device, gateway and LNS |
| `Join request` but no `Join accept` | DevEUI, JoinEUI or AppKey mismatch | Re-enter the keys, watching the byte order used by the firmware |
| Joins succeed, then silence | Duty cycle exhausted, or ADR raised the spreading factor | Reduce the transmission rate and the payload size |
| `MIC mismatch` | Wrong AppKey or NwkKey, or ABP frame counters out of sync | Re-register the device and prefer OTAA |
| Uplinks arrive but `decoded_payload` is empty | Payload formatter error, or unexpected FPort | Use the formatter Test panel and inspect `warnings` and `errors` |
| Gateway shows as disconnected | Firewall blocking UDP 1700 or TCP 8887 | Open the port, or switch to Basics Station over TLS |

# 15. Suggested Learning Path

A workable order for a beginner is as follows. First, create the account described in Section 5
and simulate an uplink as described in Section 11, which requires no hardware. Second, write a
payload formatter and read the resulting data over MQTT, combining Sections 9 and 10.1. Third,
add a real gateway and a real end device, following Sections 6 and 8. Fourth, push the data into
Node-RED, InfluxDB and Grafana as described in Section 10.4. Fifth, send a downlink and
implement its handling in the device firmware. Sixth, read the LoRaWAN specification sections
covering Class A receive-window timing and adaptive data rate. Finally, self-host the stack as
described in Section 12 and compare its behaviour with the hosted service.

# 16. Conclusion

The chain described here, from a sensor transmitting a handful of bytes to a dashboard rendering
them, can be built and operated entirely with free software and a free hosted Network Server.
The Things Stack Cloud Discovery plan, or The Things Network Community Edition, provides the
Network Server and Application Server; the open-source stack allows the same system to be run
locally; and Node-RED, InfluxDB and Grafana complete the application layer. The concepts that
matter most in practice are the correct pairing of frequency plans across all three layers, the
use of OTAA for activation, the discipline of packing bytes rather than sending structured text
over the air, and respect for the duty-cycle limits of the band in use.

# 17. Document Information

This is Version 1 (V1) of the tutorial. It is maintained alongside the repository README, which
contains the same material in a form suited to on-line reading. Corrections and additions are
expected to be published as subsequent versions.

# 18. References

1. The Things Industries. *Creating an Account — The Things Stack Cloud*.
   <https://www.thethingsindustries.com/docs/getting-started/cloud-hosted/create-account/>
2. The Things Stack Cloud Console — cluster selection and login.
   <https://console.cloud.thethings.network>
3. The Things Industries. *The Things Stack plans and pricing*.
   <https://www.thethingsindustries.com/stack/plans/>
4. The Things Network. *LoRaWAN documentation, Community Edition*.
   <https://www.thethingsnetwork.org/docs/lorawan/>
5. The Things ID account registration. <https://account.thethingsnetwork.org/>
6. The Things Industries. *Gateways*. <https://www.thethingsindustries.com/docs/gateways/>
7. The Things Industries. *Adding Applications*.
   <https://www.thethingsindustries.com/docs/integrations/adding-applications/>
8. The Things Industries. *Devices and the LoRaWAN Device Repository*.
   <https://www.thethingsindustries.com/docs/devices/>
9. The Things Industries. *Payload Formatters*.
   <https://www.thethingsindustries.com/docs/integrations/payload-formatters/>
10. The Things Industries. *MQTT Server*.
    <https://www.thethingsindustries.com/docs/integrations/mqtt/>
11. The Things Industries. *Webhooks*.
    <https://www.thethingsindustries.com/docs/integrations/webhooks/>
12. The Things Industries. *Storage Integration*.
    <https://www.thethingsindustries.com/docs/integrations/storage/>
13. The Things Industries. *Host The Things Stack with Docker*.
    <https://www.thethingsindustries.com/docs/enterprise/docker/>
14. The Things Network. *lorawan-stack* source repository.
    <https://github.com/TheThingsNetwork/lorawan-stack>
15. LoRa Alliance. *LoRaWAN Specification and Regional Parameters*.
    <https://lora-alliance.org/lorawan-specification/>
16. Semtech. *LoRa Basics Station*.
    <https://lora-developers.semtech.com/build/software/lora-basics/lora-basics-for-gateways/>
17. The Things Network. *Global gateway coverage map*.
    <https://www.thethingsnetwork.org/map>
18. ChirpStack. *Open-source LoRaWAN Network Server*. <https://www.chirpstack.io/>
19. ChirpStack Simulator. <https://github.com/brocaar/chirpstack-simulator>
20. Node-RED. <https://nodered.org/>
21. InfluxDB OSS. <https://www.influxdata.com/>
22. Grafana OSS. <https://grafana.com/oss/grafana/>
23. Eclipse Mosquitto. <https://mosquitto.org/>
24. Pandoc — document converter used to build this tutorial. <https://pandoc.org/>
