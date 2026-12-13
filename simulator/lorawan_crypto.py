"""
LoRaWAN 1.0.x cryptography and frame building.

Everything in this module implements the LoRaWAN specification directly, so the
frames produced here are indistinguishable from those of a physical end device:
The Things Stack verifies the same MICs and decrypts the same payloads.

Three cryptographic operations matter:

1. **MIC (Message Integrity Code)** — a 4-byte AES-CMAC truncation that proves the
   frame was produced by someone holding the network key. Computed over a
   pseudo-header (block B0) plus the frame itself.
2. **FRMPayload encryption** — LoRaWAN does not use a block cipher directly on the
   payload. It builds a keystream from AES-encrypted counter blocks (A_i) and XORs
   it with the payload, exactly like AES-CTR.
3. **Session key derivation** — after a join, both sides derive NwkSKey and AppSKey
   from the AppKey plus the nonces exchanged during the join.

Reference: LoRaWAN 1.0.3 Specification, sections 4 and 6.
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass

from Crypto.Cipher import AES
from Crypto.Hash import CMAC

# Message types carried in the MHDR (most significant 3 bits).
MHDR_JOIN_REQUEST = 0x00
MHDR_JOIN_ACCEPT = 0x20
MHDR_UNCONFIRMED_UP = 0x40
MHDR_UNCONFIRMED_DOWN = 0x60
MHDR_CONFIRMED_UP = 0x80
MHDR_CONFIRMED_DOWN = 0xA0

DIRECTION_UP = 0
DIRECTION_DOWN = 1


# --------------------------------------------------------------------------- #
# Primitives
# --------------------------------------------------------------------------- #

def aes128_encrypt_block(key: bytes, block: bytes) -> bytes:
    """Single AES-128 ECB block encryption (the building block of everything else)."""
    if len(key) != 16 or len(block) != 16:
        raise ValueError("AES-128 requires a 16-byte key and a 16-byte block")
    return AES.new(key, AES.MODE_ECB).encrypt(block)


def aes128_cmac(key: bytes, message: bytes) -> bytes:
    """Full 16-byte AES-CMAC (RFC 4493). LoRaWAN truncates this to 4 bytes for the MIC."""
    mac = CMAC.new(key, ciphermod=AES)
    mac.update(message)
    return mac.digest()


# --------------------------------------------------------------------------- #
# Join procedure (OTAA)
# --------------------------------------------------------------------------- #

def build_join_request(join_eui: bytes, dev_eui: bytes, dev_nonce: int, app_key: bytes) -> bytes:
    """
    Build a complete Join-Request PHYPayload.

    Layout: MHDR(1) | JoinEUI(8, little-endian) | DevEUI(8, little-endian) |
            DevNonce(2, little-endian) | MIC(4)

    Note the little-endian ("LSB first") ordering: the EUIs are displayed in the
    console most-significant byte first, but travel over the air reversed. Getting
    this backwards is the single most common cause of a join that never succeeds.
    """
    if len(join_eui) != 8 or len(dev_eui) != 8:
        raise ValueError("JoinEUI and DevEUI must be 8 bytes each")

    msg = (
        bytes([MHDR_JOIN_REQUEST])
        + join_eui[::-1]
        + dev_eui[::-1]
        + struct.pack("<H", dev_nonce)
    )
    mic = aes128_cmac(app_key, msg)[:4]
    return msg + mic


@dataclass
class JoinAccept:
    """The decrypted contents of a Join-Accept, plus the derived session keys."""
    app_nonce: bytes      # 3 bytes, chosen by the network
    net_id: bytes         # 3 bytes, identifies the network
    dev_addr: bytes       # 4 bytes, the short address used from now on
    dl_settings: int
    rx_delay: int
    cf_list: bytes        # optional 16-byte channel frequency list
    nwk_skey: bytes
    app_skey: bytes

    @property
    def dev_addr_hex(self) -> str:
        return self.dev_addr.hex().upper()


def decrypt_join_accept(app_key: bytes, phy_payload: bytes, dev_nonce: int) -> JoinAccept:
    """
    Decrypt and validate a Join-Accept, then derive the session keys.

    LoRaWAN encrypts the Join-Accept with an AES *encrypt* operation, so the device
    decrypts it by *encrypting* the ciphertext — an unusual but deliberate choice
    that lets a constrained device implement only the AES encryption path.
    """
    if not phy_payload or phy_payload[0] != MHDR_JOIN_ACCEPT:
        raise ValueError(f"not a Join-Accept (MHDR=0x{phy_payload[:1].hex()})")

    mhdr, ciphertext = phy_payload[:1], phy_payload[1:]
    if len(ciphertext) % 16 != 0:
        raise ValueError("Join-Accept body is not a multiple of the AES block size")

    plaintext = b"".join(
        aes128_encrypt_block(app_key, ciphertext[i:i + 16])
        for i in range(0, len(ciphertext), 16)
    )

    body, mic = plaintext[:-4], plaintext[-4:]
    expected_mic = aes128_cmac(app_key, mhdr + body)[:4]
    if mic != expected_mic:
        raise ValueError("Join-Accept MIC mismatch — the AppKey does not match the network's")

    app_nonce = body[0:3]
    net_id = body[3:6]
    dev_addr = body[6:10]
    dl_settings = body[10]
    rx_delay = body[11]
    cf_list = body[12:28] if len(body) >= 28 else b""

    nwk_skey, app_skey = derive_session_keys(app_key, app_nonce, net_id, dev_nonce)

    return JoinAccept(
        app_nonce=app_nonce,
        net_id=net_id,
        dev_addr=dev_addr,
        dl_settings=dl_settings,
        rx_delay=rx_delay,
        cf_list=cf_list,
        nwk_skey=nwk_skey,
        app_skey=app_skey,
    )


def derive_session_keys(
    app_key: bytes, app_nonce: bytes, net_id: bytes, dev_nonce: int
) -> tuple[bytes, bytes]:
    """
    Derive (NwkSKey, AppSKey) from the AppKey and the join nonces.

    NwkSKey = aes128_encrypt(AppKey, 0x01 | AppNonce | NetID | DevNonce | pad16)
    AppSKey = aes128_encrypt(AppKey, 0x02 | AppNonce | NetID | DevNonce | pad16)

    Because DevNonce changes on every join, every session gets fresh keys. That is
    the security advantage of OTAA over ABP, where the session keys never change.
    """
    base = app_nonce + net_id + struct.pack("<H", dev_nonce)
    nwk_skey = aes128_encrypt_block(app_key, (b"\x01" + base).ljust(16, b"\x00"))
    app_skey = aes128_encrypt_block(app_key, (b"\x02" + base).ljust(16, b"\x00"))
    return nwk_skey, app_skey


# --------------------------------------------------------------------------- #
# Data frames
# --------------------------------------------------------------------------- #

def encrypt_frm_payload(
    key: bytes, dev_addr: bytes, fcnt: int, direction: int, payload: bytes
) -> bytes:
    """
    Encrypt (or decrypt — the operation is its own inverse) the frame payload.

    A keystream is generated from counter blocks A_i and XORed with the payload:

        A_i = 0x01 | 0x00 * 4 | Dir | DevAddr | FCnt(4, LE) | 0x00 | i

    Uplinks use the AppSKey when FPort > 0, and the NwkSKey when FPort == 0
    (FPort 0 carries MAC commands, which belong to the network, not the application).
    """
    if not payload:
        return b""

    encrypted = bytearray()
    for i in range(0, len(payload), 16):
        block_index = (i // 16) + 1
        a_block = (
            b"\x01"
            + b"\x00" * 4
            + bytes([direction])
            + dev_addr[::-1]
            + struct.pack("<I", fcnt)
            + b"\x00"
            + bytes([block_index])
        )
        keystream = aes128_encrypt_block(key, a_block)
        chunk = payload[i:i + 16]
        encrypted.extend(bytes(a ^ b for a, b in zip(chunk, keystream)))
    return bytes(encrypted)


def compute_data_mic(
    nwk_skey: bytes, dev_addr: bytes, fcnt: int, direction: int, msg: bytes
) -> bytes:
    """
    Compute the 4-byte MIC of a data frame.

    The CMAC is taken over a 16-byte pseudo-header B0 followed by the frame:

        B0 = 0x49 | 0x00 * 4 | Dir | DevAddr | FCnt(4, LE) | 0x00 | len(msg)

    Including DevAddr and FCnt in B0 is what binds a frame to one device and one
    position in the frame counter sequence, which is how the network detects replays.
    """
    b0 = (
        b"\x49"
        + b"\x00" * 4
        + bytes([direction])
        + dev_addr[::-1]
        + struct.pack("<I", fcnt)
        + b"\x00"
        + bytes([len(msg)])
    )
    return aes128_cmac(nwk_skey, b0 + msg)[:4]


def build_uplink(
    dev_addr: bytes,
    nwk_skey: bytes,
    app_skey: bytes,
    fcnt: int,
    payload: bytes,
    fport: int = 1,
    confirmed: bool = False,
    adr: bool = True,
) -> bytes:
    """
    Build a complete uplink PHYPayload.

    Layout: MHDR(1) | DevAddr(4, LE) | FCtrl(1) | FCnt(2, LE) | FPort(1) |
            FRMPayload(encrypted) | MIC(4)

    Only the low 16 bits of the frame counter travel over the air; the network
    reconstructs the upper bits, which is why a device must never restart its
    counter without re-joining.
    """
    mhdr = MHDR_CONFIRMED_UP if confirmed else MHDR_UNCONFIRMED_UP
    fctrl = 0x80 if adr else 0x00  # bit 7 = ADR enabled

    encrypted = encrypt_frm_payload(
        app_skey if fport > 0 else nwk_skey, dev_addr, fcnt, DIRECTION_UP, payload
    )

    msg = (
        bytes([mhdr])
        + dev_addr[::-1]
        + bytes([fctrl])
        + struct.pack("<H", fcnt & 0xFFFF)
        + bytes([fport])
        + encrypted
    )
    mic = compute_data_mic(nwk_skey, dev_addr, fcnt, DIRECTION_UP, msg)
    return msg + mic


def parse_downlink(
    phy_payload: bytes, nwk_skey: bytes, app_skey: bytes
) -> dict:
    """
    Parse a downlink data frame and decrypt its payload.

    Returned keys: dev_addr, fcnt, fport, payload, mic_ok.
    """
    mhdr = phy_payload[0]
    dev_addr = phy_payload[1:5][::-1]
    fctrl = phy_payload[5]
    fcnt = struct.unpack("<H", phy_payload[6:8])[0]
    fopts_len = fctrl & 0x0F
    index = 8 + fopts_len

    fport = None
    payload = b""
    if index < len(phy_payload) - 4:
        fport = phy_payload[index]
        payload = phy_payload[index + 1:-4]

    mic = phy_payload[-4:]
    expected = compute_data_mic(
        nwk_skey, dev_addr, fcnt, DIRECTION_DOWN, phy_payload[:-4]
    )

    decrypted = b""
    if payload and fport is not None:
        decrypted = encrypt_frm_payload(
            app_skey if fport > 0 else nwk_skey,
            dev_addr, fcnt, DIRECTION_DOWN, payload,
        )

    return {
        "mhdr": mhdr,
        "dev_addr": dev_addr.hex().upper(),
        "fcnt": fcnt,
        "fport": fport,
        "payload": decrypted,
        "mic_ok": mic == expected,
    }


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def hex_to_bytes(value: str) -> bytes:
    """Accept '70B3D57ED0060000', '70-B3-D5...' or '70 b3 d5 ...' equally."""
    cleaned = value.replace("-", "").replace(" ", "").replace(":", "").strip()
    return bytes.fromhex(cleaned)


def random_dev_eui() -> bytes:
    """Generate a DevEUI for a simulated device (locally administered, not IEEE-assigned)."""
    return b"\x00" + os.urandom(7)
