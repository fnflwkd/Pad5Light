"""Read-only boot profile matching with synthetic Studio reports."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from remapping import MacroClient,make_record
from studio_slot_match import matching_slot
from test_firmware_compat import FirmwareDevice


class PoweredOnDevice(FirmwareDevice):
    def send_feature_report(self, packet):
        if packet[2] == 0x0c:
            ids = packet[4:4+packet[3]]
            reply = bytes((0x81,0x66,0x0c,0,len(ids)))
            for fid in ids:reply+=bytes((fid,8))+self.live['fields'][fid]
            self.sent.append(packet)
            self.reply = reply.ljust(64,b'\0')
            return 64
        if packet[2] != 0x67:
            return super().send_feature_report(packet)
        self.sent.append(packet)
        self.reply = bytes((0x81, 0x66, 0x67, 0, 255, 0))+bytes(58)
        return 64


class MatchingTests(unittest.TestCase):
    def search(self, device, **kwargs):
        start=len(device.sent)
        result = matching_slot(device, lambda: True, sleep=lambda _: None, **kwargs)
        self.assertTrue({p[2] for p in device.sent[start:]} <= {4, 5, 0x0a, 0x0c, 0x0d, 0x12, 0x15, 0x17, 0x67})
        return result

    def test_boot_settings_match_slot_outside_the_dropdown(self):
        for firmware, schema in (('1.42.0', 19), ('1.43.0', 19), ('1.44.0', 20), ('1.44.1', 20)):
            with self.subTest(firmware=firmware):
                d = PoweredOnDevice(firmware, schema)
                d.live = deepcopy(d.profiles[31])
                d.live['fields'][2] = b'\x21'+bytes(7)  # Hardware volume.
                result = self.search(d)
                self.assertEqual((result.index, result.name), (31, 'Profile31'))

    def test_duplicate_settings_and_changed_effects_do_not_guess(self):
        d = PoweredOnDevice('1.42.0')
        d.profiles[2] = deepcopy(d.live)
        self.assertIsNone(self.search(d))
        del d.profiles[2]
        d.live['effects']['1:4'] = bytes(13)
        self.assertIsNone(self.search(d))

    def test_audited_schema_migration_can_match(self):
        d = PoweredOnDevice('1.44.1', 20)
        d.profiles[0]['fields'][0] = b'\x13'+bytes(7)
        d.live['fields'][0x0d] = b'\x01'+bytes(7)
        self.assertEqual(self.search(d).index, 0)

    def test_known_active_slot_skips_matching(self):
        d = FirmwareDevice('1.42.0')
        self.assertIsNone(self.search(d))
        self.assertEqual([p[2] for p in d.sent], [0x67])

    def test_unknown_schema_or_firmware_does_not_guess(self):
        for firmware, schema in (('future', 19), ('1.44.1', 21)):
            with self.subTest(firmware=firmware, schema=schema):
                d = PoweredOnDevice(firmware, schema)
                self.assertIsNone(self.search(d))
                self.assertFalse(any(p[2] in (0x0a, 0x0d) for p in d.sent))

    def test_expired_or_cancelled_lookup_does_not_send_requests(self):
        d = PoweredOnDevice('1.42.0')
        for valid, timeout in ((lambda: False, 8), (lambda: True, 0)):
            with self.assertRaises(RuntimeError):
                matching_slot(d, valid, timeout=timeout, sleep=lambda _: None)
        self.assertFalse(d.sent)

    def test_owned_temporary_remap_compares_original_mask_and_ps_without_writes(self):
        import temporary_remap as temp
        d = PoweredOnDevice('1.42.0')
        client = MacroClient(d, sleep=lambda _: None)
        path = b'temporary-display'
        original = client.read()
        rows = list(original.rows)
        rows[0] = make_record(1<<4,'×')
        with tempfile.TemporaryDirectory() as folder, patch.object(temp,'folder',return_value=Path(folder)):
            try:
                temp.temporary(client,path,original,rows,0xfffffffe,folder,ps_enabled=False)
                self.assertIsNone(self.search(d))
                match = self.search(d, path=path)
                self.assertEqual((match.index,match.name,match.temporary_base),(0,'Profile0',True))
                self.assertEqual(client.read().disabled,0xfffffffe)
                self.assertIsNone(self.search(d,path=b'other'))
                d.rows[31]=make_record(1<<6,'○')
                self.assertIsNone(self.search(d,path=path))
            finally:temp.release(path)
