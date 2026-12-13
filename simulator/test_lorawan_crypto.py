"""
Self-tests for the LoRaWAN crypto layer.

Run with:  .venv/bin/python simulator/test_lorawan_crypto.py

The AES-CMAC vectors come from RFC 4493, so a pass here proves the MIC primitive
is correct rather than merely self-consistent. The remaining tests verify the
LoRaWAN-specific constructions round-trip as the specification requires.
"""

import struct
import sys

from lorawan_crypto import (
    DIRECTION_DOWN,
    DIRECTION_UP,
    MHDR_JOIN_ACCEPT,
    aes128_cmac,
    aes128_encrypt_block,
    build_join_request,
    build_uplink,
    compute_data_mic,
    decrypt_join_accept,
    derive_session_keys,
    encrypt_frm_payload,
    hex_to_bytes,
    parse_downlink,
)

PASSED = 0
FAILED = 0


def check(name, condition, detail=""):
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print(f"  PASS  {name}")
    else:
        FAILED += 1
        print(f"  FAIL  {name} {detail}")


def test_cmac_rfc4493():
    """RFC 4493 official AES-CMAC test vectors."""
    key = hex_to_bytes("2b7e151628aed2a6abf7158809cf4f3c")
    vectors = [
        (b"", "bb1d6929e95937287fa37d129b756746"),
        (hex_to_bytes("6bc1bee22e409f96e93d7e117393172a"),
         "070a16b46b4d4144f79bdd9dd04a287c"),
        (hex_to_bytes("6bc1bee22e409f96e93d7e117393172a"
                      "ae2d8a571e03ac9c9eb76fac45af8e51"
                      "30c81c46a35ce411"),
         "dfa66747de9ae63030ca32611497c827"),
        (hex_to_bytes("6bc1bee22e409f96e93d7e117393172a"
                      "ae2d8a571e03ac9c9eb76fac45af8e51"
                      "30c81c46a35ce411e5fbc1191a0a52ef"
                      "f69f2445df4f9b17ad2b417be66c3710"),
         "51f0bebf7e3b9d92fc49741779363cfe"),
    ]
    for i, (msg, expected) in enumerate(vectors, 1):
        check(f"RFC 4493 vector {i}", aes128_cmac(key, msg).hex() == expected,
              f"got {aes128_cmac(key, msg).hex()}")


def test_join_request_layout():
    """EUIs must be reversed on the air, and the frame must be 23 bytes."""
    join_eui = hex_to_bytes("0000000000000000")
    dev_eui = hex_to_bytes("70B3D57ED0060000")
    app_key = hex_to_bytes("2B7E151628AED2A6ABF7158809CF4F3C")

    phy = build_join_request(join_eui, dev_eui, 0x1234, app_key)

    check("Join-Request length is 23 bytes", len(phy) == 23, f"got {len(phy)}")
    check("Join-Request MHDR is 0x00", phy[0] == 0x00)
    check("DevEUI is little-endian on air", phy[9:17] == dev_eui[::-1])
    check("DevNonce is little-endian", phy[17:19] == struct.pack("<H", 0x1234))
    check("MIC verifies", phy[19:23] == aes128_cmac(app_key, phy[:19])[:4])


def test_join_accept_roundtrip():
    """Build a Join-Accept the way a network would, then decrypt it as a device."""
    app_key = hex_to_bytes("2B7E151628AED2A6ABF7158809CF4F3C")
    dev_nonce = 0x1234
    app_nonce = hex_to_bytes("A1B2C3")
    net_id = hex_to_bytes("000013")
    dev_addr = hex_to_bytes("260BABCD")

    body = app_nonce + net_id + dev_addr + bytes([0x00, 0x01])
    mic = aes128_cmac(app_key, bytes([MHDR_JOIN_ACCEPT]) + body)[:4]
    plaintext = body + mic
    # The network encrypts with AES-decrypt; the device recovers it with AES-encrypt.
    from Crypto.Cipher import AES
    ciphertext = AES.new(app_key, AES.MODE_ECB).decrypt(plaintext)
    phy = bytes([MHDR_JOIN_ACCEPT]) + ciphertext

    accept = decrypt_join_accept(app_key, phy, dev_nonce)

    check("Join-Accept DevAddr recovered", accept.dev_addr == dev_addr,
          f"got {accept.dev_addr.hex()}")
    check("Join-Accept AppNonce recovered", accept.app_nonce == app_nonce)
    check("Join-Accept NetID recovered", accept.net_id == net_id)

    expected_nwk, expected_app = derive_session_keys(app_key, app_nonce, net_id, dev_nonce)
    check("NwkSKey derived correctly", accept.nwk_skey == expected_nwk)
    check("AppSKey derived correctly", accept.app_skey == expected_app)
    check("Session keys differ", accept.nwk_skey != accept.app_skey)


def test_session_key_derivation_is_deterministic():
    app_key = hex_to_bytes("00112233445566778899AABBCCDDEEFF")
    a = derive_session_keys(app_key, b"\x01\x02\x03", b"\x00\x00\x13", 42)
    b = derive_session_keys(app_key, b"\x01\x02\x03", b"\x00\x00\x13", 42)
    c = derive_session_keys(app_key, b"\x01\x02\x03", b"\x00\x00\x13", 43)
    check("Same nonces produce the same keys", a == b)
    check("A new DevNonce produces new keys", a != c)


def test_payload_encryption_roundtrip():
    """FRMPayload encryption is a keystream XOR, so it is its own inverse."""
    app_skey = hex_to_bytes("2B7E151628AED2A6ABF7158809CF4F3C")
    dev_addr = hex_to_bytes("260BABCD")
    plaintext = b"\x09\x1e\x40\x0c\x9c"

    cipher = encrypt_frm_payload(app_skey, dev_addr, 7, DIRECTION_UP, plaintext)
    back = encrypt_frm_payload(app_skey, dev_addr, 7, DIRECTION_UP, cipher)

    check("Ciphertext differs from plaintext", cipher != plaintext)
    check("Ciphertext keeps the payload length", len(cipher) == len(plaintext))
    check("Decryption restores the plaintext", back == plaintext)

    other_fcnt = encrypt_frm_payload(app_skey, dev_addr, 8, DIRECTION_UP, plaintext)
    check("A different FCnt gives different ciphertext", cipher != other_fcnt)

    downlink = encrypt_frm_payload(app_skey, dev_addr, 7, DIRECTION_DOWN, plaintext)
    check("Direction changes the keystream", cipher != downlink)

    long_payload = bytes(range(40))
    long_cipher = encrypt_frm_payload(app_skey, dev_addr, 1, DIRECTION_UP, long_payload)
    check("Multi-block payload round-trips",
          encrypt_frm_payload(app_skey, dev_addr, 1, DIRECTION_UP, long_cipher) == long_payload)


def test_uplink_frame():
    nwk_skey = hex_to_bytes("2B7E151628AED2A6ABF7158809CF4F3C")
    app_skey = hex_to_bytes("00112233445566778899AABBCCDDEEFF")
    dev_addr = hex_to_bytes("260BABCD")
    payload = b"\x09\x1e\x40\x0c\x9c"

    phy = build_uplink(dev_addr, nwk_skey, app_skey, fcnt=5, payload=payload, fport=1)

    check("Uplink MHDR is unconfirmed-up", phy[0] == 0x40)
    check("DevAddr is little-endian on air", phy[1:5] == dev_addr[::-1])
    check("FCnt is little-endian", phy[6:8] == struct.pack("<H", 5))
    check("FPort is present", phy[8] == 1)
    check("Frame length is header + payload + MIC",
          len(phy) == 8 + 1 + len(payload) + 4, f"got {len(phy)}")
    check("MIC verifies",
          phy[-4:] == compute_data_mic(nwk_skey, dev_addr, 5, DIRECTION_UP, phy[:-4]))

    tampered = bytearray(phy)
    tampered[10] ^= 0xFF
    check("A tampered frame fails the MIC check",
          bytes(tampered[-4:]) != compute_data_mic(
              nwk_skey, dev_addr, 5, DIRECTION_UP, bytes(tampered[:-4])))


def test_downlink_parsing():
    """Build a downlink with the same primitives and confirm the parser reads it back."""
    nwk_skey = hex_to_bytes("2B7E151628AED2A6ABF7158809CF4F3C")
    app_skey = hex_to_bytes("00112233445566778899AABBCCDDEEFF")
    dev_addr = hex_to_bytes("260BABCD")
    payload = b"\x01"
    fcnt = 3

    encrypted = encrypt_frm_payload(app_skey, dev_addr, fcnt, DIRECTION_DOWN, payload)
    msg = (bytes([0x60]) + dev_addr[::-1] + bytes([0x00])
           + struct.pack("<H", fcnt) + bytes([1]) + encrypted)
    phy = msg + compute_data_mic(nwk_skey, dev_addr, fcnt, DIRECTION_DOWN, msg)

    parsed = parse_downlink(phy, nwk_skey, app_skey)
    check("Downlink MIC is valid", parsed["mic_ok"] is True)
    check("Downlink DevAddr parsed", parsed["dev_addr"] == dev_addr.hex().upper())
    check("Downlink FCnt parsed", parsed["fcnt"] == fcnt)
    check("Downlink payload decrypted", parsed["payload"] == payload)


def main():
    print("LoRaWAN crypto self-tests\n")
    for name, fn in [
        ("AES-CMAC (RFC 4493)", test_cmac_rfc4493),
        ("Join-Request layout", test_join_request_layout),
        ("Join-Accept round-trip", test_join_accept_roundtrip),
        ("Session key derivation", test_session_key_derivation_is_deterministic),
        ("FRMPayload encryption", test_payload_encryption_roundtrip),
        ("Uplink frame", test_uplink_frame),
        ("Downlink parsing", test_downlink_parsing),
    ]:
        print(f"{name}:")
        fn()
        print()

    print(f"{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
