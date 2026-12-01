"""Display-only identification of settings copied from a saved Studio slot."""
import time
from dataclasses import dataclass

from common_remap import CommonRemap
from common_remap_fields import FIELDS
from firmware_compat import SUPPORTED, schemas
from remapping import MacroClient
from studio_slots import response_waits

# Studio itself excludes these three fields when evaluating edited state.
HARDWARE_VOLUME = frozenset((0x02, 0x03, 0x05))
PRIORITY_FIELDS = (0x12, 0x13, 0x01, 0x6c, 0x0e, 0xc0, 0x06, 0x07, 0x09)
MATCH_FIELDS = PRIORITY_FIELDS + tuple(fid for fid in FIELDS
                                      if fid not in HARDWARE_VOLUME and fid not in PRIORITY_FIELDS)
EFFECTS = tuple((trigger, state) for trigger in range(2) for state in range(5))

@dataclass(frozen=True)
class SlotMatch:
    index: int
    name: str
    temporary_base: bool = False


def live_fields(client, fields):
    """Read five fields at a time through the Studio portal's bulk GET."""
    values = {}
    for offset in range(0, len(fields), 5):
        group = fields[offset:offset+5]
        client.check()
        packet = bytes((0x80, 0x66, 0x0c, len(group), *group)).ljust(64, b'\0')
        if client.device.send_feature_report(packet) != 64:
            raise OSError('Studio bulk read request failed')
        for delay in response_waits(10, early=True):
            client.check()
            client.studio.sleep(delay)
            try:
                raw = bytes(client.device.get_feature_report(0x81, 64))
            except OSError:
                continue
            if len(raw) != 64 or raw[:5] != bytes((0x81, 0x66, 0x0c, 0, len(group))):
                continue
            pos = 5
            batch = {}
            for fid in group:
                if pos+2 > len(raw) or raw[pos] != fid:
                    break
                size = raw[pos+1]
                pos += 2
                if not 1 <= size <= 8 or pos+size > len(raw):
                    break
                batch[fid] = raw[pos:pos+size].ljust(8, b'\0')
                pos += size
            if len(batch) == len(group):
                values.update(batch)
                break
        else:
            raise TimeoutError('Studio bulk read response unavailable')
    return values


def matching_slot(device, valid, *, path=None, timeout=8, sleep=None):
    """Return one match on readable fields and effects, never a slot identity."""
    deadline = time.monotonic()+timeout
    client = MacroClient(device, lambda: valid() and time.monotonic()<deadline, sleep=sleep)
    common = CommonRemap(client)
    client.check()
    before = client.studio.profile()
    if before['index'] is not None:
        return None
    client.check()
    firmware = client.studio.firmware()
    if firmware not in SUPPORTED:
        return None
    versions = schemas(firmware)
    fields = live_fields(client, MATCH_FIELDS)
    live_schema = fields[0][0]
    if live_schema not in versions:
        return None

    candidates = []
    for index in range(32):
        info = common.info(index)
        if info['valid']:
            if info['version'] not in versions:
                return None  # Cannot establish uniqueness across unknown formats.
            candidates.append(info)
    if not candidates:
        return None

    baseline = None
    if path is not None:
        from temporary_remap import owned_temporary_base
        baseline = owned_temporary_base(path, client)
    compare = fields.copy()
    if baseline is not None:
        compare[0x6c] = baseline.disabled.to_bytes(4, 'little')+bytes(4)
        compare[0x0e] = bytes((baseline.ps_shortcut,))+bytes(7)
    temp_match = compare != fields
    for fid in MATCH_FIELDS:
        live = compare[fid]
        remaining = []
        for info in candidates:
            saved = common.field(info['index'], fid)
            # Studio 1.44 migrates version 19 to 20 and defaults USB serial hide.
            if info['version'] == 19 and live_schema == 20:
                if fid == 0 and saved[0] == 19:
                    saved = bytes([20])+saved[1:]
                elif fid == 0x0d:
                    saved = b'\x01'+bytes(7)
            if saved == live:
                remaining.append(info)
        candidates = remaining
        if not candidates:
            return None

    live_effects = {}
    for trigger, state in EFFECTS:
        live = common.effect(None, trigger, state)
        live_effects[trigger, state] = live
        candidates = [info for info in candidates if common.effect(info['index'], trigger, state) == live]
        if not candidates:
            return None
    if len(candidates) != 1:
        return None
    match = candidates[0]
    # With no active slot, 0x67 alone cannot reveal concurrent RAM edits.
    if live_fields(client, MATCH_FIELDS) != fields:
        return None
    if any(common.effect(None, *key) != value for key, value in live_effects.items()):
        return None
    if common.info(match['index']) != match or client.studio.profile() != before:
        return None
    client.check()
    name = bytes.fromhex(match['name']).decode('utf-8', errors='replace').rstrip('\0').strip()
    return SlotMatch(match['index'], name, temp_match)
