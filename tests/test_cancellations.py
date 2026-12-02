import datetime as dt
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from scripts import fetch_tenders as feed

NOW = dt.datetime(2026, 12, 2, tzinfo=dt.timezone.utc)

def release(id, ocid, date, *, tag='tender', status='active'):
    return dict(id=id, ocid=ocid, date=date, tag=[tag], tender={
        'status': status, 'title': 'Website redesign',
        'tenderPeriod': {'endDate': '2027-01-10T12:00:00Z'},
    })

class CancellationTests(unittest.TestCase):
    def setUp(self):
        self.time = patch.object(feed, 'NOW', NOW)
        self.time.start()
        self.addCleanup(self.time.stop)
        self.active = release('123456-2026', 'ocds-h6vhtk-active', '2026-11-27T12:00:00Z')
        self.original = {'tenders': [feed.normalize(self.active)]}

    def test_all_stages_are_requested(self):
        with patch.object(feed, 'request_json', return_value={'releases': []}) as request:
            self.assertEqual(feed.collect_days(3), [])
        query = parse_qs(urlsplit(request.call_args.args[0]).query)
        self.assertNotIn('stages', query)
        self.assertIn('updatedFrom', query)
        self.assertIn('updatedTo', query)

    def test_terminal_event_removes_listing_even_if_not_a_tender_stage(self):
        closure = release('123457-2026', self.active['ocid'], '2026-12-01T12:00:00Z',
                          tag='award', status='unsuccessful')
        records, _, removed = feed.reconcile(self.original, [closure])
        self.assertEqual(records, {})
        self.assertEqual(removed, 1)

    def test_cancellation_wins_over_same_time_tender_update(self):
        closure = release('123457-2026', self.active['ocid'], self.active['date'],
                          tag='tenderCancellation')
        records, _, removed = feed.reconcile(self.original, [closure, self.active])
        self.assertFalse(records)
        self.assertEqual(removed, 1)

    def test_older_terminal_event_does_not_override_newer_listing(self):
        closure = release('123457-2026', self.active['ocid'], '2026-11-26T12:00:00Z',
                          tag='tenderCancellation')
        records, _, removed = feed.reconcile(self.original, [closure])
        self.assertIn(self.active['ocid'], records)
        self.assertEqual(removed, 0)

    def test_nhs_grampian_cancelled_notice_cannot_reappear(self):
        old = release('106281-2026', 'ocds-h6vhtk-07b7b3', self.active['date'])
        old_snapshot = dict(id=old['id'], ocid=old['ocid'], published=old['date'])
        replacement = release('106307-2026', 'ocds-h6vhtk-07b7d2', self.active['date'])
        records, _, removed = feed.reconcile({'tenders': [old_snapshot]}, [old, replacement])
        self.assertEqual([x['id'] for x in records.values()], ['106307-2026'])
        self.assertEqual(removed, 1)

    def test_award_without_terminal_tender_status_does_not_remove_open_process(self):
        other = release('123457-2026', self.active['ocid'], '2026-12-01T12:00:00Z', tag='award')
        records, _, removed = feed.reconcile(self.original, [other])
        self.assertIn(self.active['ocid'], records)
        self.assertEqual(removed, 0)
