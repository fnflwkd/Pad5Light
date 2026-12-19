"""Wire format for native rumble reports on the APEX 6 Pro receiver.

Protocol references © 2026 Mikalai Kaliaha, MIT, see licenses/openflydigi-MIT.txt.
https://github.com/mkaliaha/openflydigi/blob/8fb560a03ebf6fb1b739ab980118b9ecaadb258f/flydigi/gpa6.py#L213-L232
https://github.com/mkaliaha/openflydigi/blob/8fb560a03ebf6fb1b739ab980118b9ecaadb258f/xhaptics/fusion.go#L37-L71

Pad5Light, 2026-12-20. Decode one fixed-size HID report at a time. The
receiver owner handles sequencing, capture timestamps and expiration.
"""

_HEADER = b"\x5a\xa5\xfc"
_OPERATIONS = (1, 3, 2)  # Start with 1 then 3. Stop with 2.


def request(op):
    """Build the 32-byte body. The Windows HID writer prepends report ID 0."""
    if type(op) is not int or op not in _OPERATIONS:
        raise ValueError("Unsupported APEX rumble reporting operation")
    # The checksum immediately follows the op, unlike ordinary GPA6 commands.
    data = _HEADER + bytes((3, op))
    return (data + bytes((sum(data[2:]) & 0xff,))).ljust(32, b"\0")


def parse(packet):
    """Return ('status', op, enabled), ('rumble', low8, high8) or None.

    Empty reads and unrelated reports are ignored. A malformed FC report
    raises ValueError so the owner can invalidate any previous rumble.
    """
    if not isinstance(packet, (bytes, bytearray, memoryview)):
        raise ValueError("Expected an APEX HID byte buffer")
    packet = bytes(packet)
    if packet[1:4] == _HEADER:
        if packet[0] != 0:
            raise ValueError("Unexpected APEX rumble report ID")
        packet = packet[1:]
    elif not packet.startswith(_HEADER):
        return None
    if len(packet) != 32:
        raise ValueError("Invalid APEX rumble report size")

    length = packet[3]
    if length not in (0x08, 0x0a, 0x0b):
        raise ValueError("Unsupported APEX rumble report format")
    check = 2 + length
    if packet[check] != (sum(packet[2:check]) & 0xff) or any(packet[check + 1:]):
        raise ValueError("Invalid APEX rumble checksum or padding")

    if length == 0x08:
        flag, op, success, enabled = packet[4:8]
        if (flag != 1 or op not in _OPERATIONS or success != 1
                or enabled != int(op != 2)):
            raise ValueError("Invalid APEX rumble reporting status")
        return "status", op, bool(enabled)

    # Both layouts contain eight checked bytes. Only the two motor levels
    # have a verified meaning here. Never infer a source or slot from the rest.
    if length == 0x0b and packet[4] != 0:
        raise ValueError("Unexpected APEX rumble data prefix")
    levels = 5 if length == 0x0b else 4
    return "rumble", packet[levels], packet[levels + 1]
