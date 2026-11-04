from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from protocol import SendIntent, address, device_path, merge_messages, message_status, confirmed_incoming


class ProtocolTests(unittest.TestCase):
    def test_safe_addresses(self):
        self.assertEqual(address('+1 (555) 123-4567'), '+15551234567')
        for number in ('', '+', '12+3', '++12', '*123#', '１２３', 'sms:123', '123;456'):
            with self.assertRaises(ValueError):
                address(number)

    def test_uncertain_send_uses_same_nonce_until_content_changes(self):
        intent = SendIntent()
        first = intent.prepare('+123', 'Hello', 2)
        self.assertEqual(intent.prepare('+123', 'Hello', 2), first)
        self.assertNotEqual(intent.prepare('+123', 'Hello!', 2)['nonce'], first['nonce'])
        for body in (' ', '💬' * 1025):
            with self.assertRaises(ValueError):
                intent.prepare('+123', body)

    def test_pagination_merge_orders_equal_timestamps_and_replaces_status(self):
        first = [{'id': '2', 'timestamp': 5, 'type': 4}, {'id': '1', 'timestamp': 5, 'type': 1}]
        values = merge_messages(first, [{'id': '2', 'timestamp': 5, 'type': 2}, {'id': '3', 'timestamp': 6, 'type': 2}])
        self.assertEqual([i['id'] for i in values], ['1', '2', '3'])
        self.assertEqual(values[1]['type'], 2)

    def test_status_never_confuses_submitted_with_delivered(self):
        self.assertEqual(message_status({'type': 4, 'status': 0}), 'Sending…')
        self.assertEqual(message_status({'type': 2, 'status': -1}), 'Sent')
        self.assertEqual(message_status({'type': 2, 'status': 0}), 'Delivered')
        self.assertEqual(message_status({'type': 5, 'status': 64}), 'Not sent')

    def test_device_identifier_validation(self):
        self.assertTrue(device_path('ab' * 16).endswith('d_' + 'ab' * 16))
        for value in ('../../etc', 'a' * 31, 'Z' * 32):
            with self.assertRaises(ValueError):
                device_path(value)

    def test_confirmed_push_requires_valid_phone_row_and_current_thread(self):
        event=dict(event='MESSAGE_RECEIVED', data=dict(id='42', threadId='1', body='Hello', timestamp=1000))
        self.assertEqual(confirmed_incoming(event,'1')['type'],1)
        self.assertIsNone(confirmed_incoming(event,'2'))
        self.assertIsNone(confirmed_incoming(dict(event='MESSAGE_RECEIVED',data=dict(event['data'],id='bad')),'1'))


if __name__ == '__main__':
    unittest.main()
