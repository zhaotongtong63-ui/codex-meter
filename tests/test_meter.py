"""Offline regression tests. From the repository root run python -m unittest discover -s tests."""

import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    # Even the default paths computed at import time point to a disposable root.
    with tempfile.TemporaryDirectory() as empty, patch.dict(
        os.environ, CODEX_HOME=empty, LOCALAPPDATA=empty
    ):
        import cycles
        import meter
        import rankings
finally:
    sys.path.pop(0)


SID = "00000000-0000-4000-8000-000000000001"
DAY = date(2024, 3, 1)
START = int(datetime(2024, 3, 1, tzinfo=timezone.utc).timestamp())
WEEK = 7 * 86400


def usage(inp=10, cached=8, out=5, reason=2):
    return dict(input_tokens=inp, cached_input_tokens=cached, output_tokens=out,
                reasoning_output_tokens=reason, total_tokens=inp + out)


def row(kind, payload, at=START, ordinal=1):
    stamp = datetime.fromtimestamp(at, timezone.utc).isoformat()
    return json.dumps(dict(timestamp=stamp, ordinal=ordinal, type=kind,
                           payload=payload), separators=(",", ":")).encode() + b"\n"


def record(rid, at=START, sid=SID, **values):
    return row("token_usage_record", dict(thread_id=sid, response_id=rid,
               model="test-model", usage=usage(**values)), at)


def count(counter, *, ordinal=1, at=START, limits=None):
    info = dict(total_token_usage={"total_tokens": counter}, last_token_usage=usage())
    return row("event_msg", dict(type="token_count", info=info, rate_limits=limits),
               at, ordinal)


class MeterTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(folder)
        self.path = root / "sessions" / ("rollout-test-" + SID + ".jsonl")
        self.path.parent.mkdir()
        self.db = root / "cache.sqlite"
        self.index = meter.Index(root, self.db)
        self.addCleanup(self.index.conn.close)
        self.enterContext(patch.object(meter, "connect", side_effect=lambda: self._connect(self.db)))

    _connect = staticmethod(meter.connect)

    def totals(self):
        self.index.scan()
        return self.index.conn.execute(
            "SELECT count(*),sum(inp),sum(cached),sum(outp),sum(reason),sum(total) FROM events"
        ).fetchone()

    def test_cached_input_and_reasoning_are_subsets(self):
        self.assertEqual(meter.valid(usage()), (10, 8, 5, 2, 15))
        for changes in ({"total_tokens": 25}, {"reasoning_output_tokens": 6},
                        {"cached_input_tokens": 11}, {"output_tokens": -1},
                        {"input_tokens": True}, {"total_tokens": 15.0}):
            with self.subTest(changes=changes):
                self.assertIsNone(meter.valid(usage() | changes))

    def test_records_win_over_notifications_and_duplicate_ids(self):
        self.path.write_bytes(record("r1") + record("r1") + count(15)
                              + record("r2", sid="other-thread") + record("r3"))
        self.assertEqual(self.totals(), (2, 20, 16, 10, 4, 30))
        self.assertEqual(self.totals()[-1], 30)

    def test_resumed_thread_counts_only_last_usage_on_advancing_counter(self):
        self.path.write_bytes(count(9015) + count(9015) + count(9000) + count(9030))
        self.assertEqual(self.totals()[-1], 30)

    def test_subagent_skips_inherited_history(self):
        header = row("session_meta", dict(parent_thread_id="parent",
                     subagent_history_start_ordinal=10))
        started = row("event_msg", dict(type="task_started"), ordinal=11)
        self.path.write_bytes(header + count(15, ordinal=3) + count(30, ordinal=10)
                              + started + count(45, ordinal=12))
        self.assertEqual(self.totals()[-1], 15)
        self.assertEqual(self.index.conn.execute("SELECT kind FROM events").fetchone(), (1,))

    def test_pending_line_resumes_after_restart_then_truncation_and_deletion(self):
        second = record("r2", inp=20)
        self.path.write_bytes(record("r1") + second[:-4])
        self.assertEqual(self.totals()[-1], 15)
        self.index.conn.close()
        self.index = meter.Index(self.index.root, self.db)
        self.addCleanup(self.index.conn.close)
        with self.path.open("ab") as f:
            f.write(second[-4:])
        self.assertEqual(self.totals()[-1], 40)
        self.path.write_bytes(record("r3", inp=12))
        self.assertEqual(self.totals()[-1], 17)
        self.path.unlink()
        self.assertEqual(self.totals()[0], 0)

    def test_rejected_rows_do_not_block_valid_data_or_cache_chat(self):
        secret = "synthetic-private-text"
        self.path.write_bytes(row("event_msg", dict(type="user_message", message=secret))
                              + b'{"type":"token_usage_record",bad}\n'
                              + record("broken", cached=99) + record("good"))
        self.assertEqual(self.totals()[-1], 15)
        self.assertEqual(self.index.progress["rejected"], 2)
        self.assertNotIn(secret, "\n".join(self.index.conn.iterdump()))

    def test_codex_bucket_only_and_no_invented_secondary_window(self):
        primary = dict(used_percent=0, window_minutes=10080, resets_at=START + WEEK)
        self.assertIsNone(meter.windows(dict(limit_id="other", primary=primary), START * 1000))
        result = meter.windows(dict(limit_id="codex", primary=primary), START * 1000)
        self.assertEqual(result["windows"], [dict(minutes=10080, used=0, reset=START + WEEK)])

    def test_nearby_resets_merge_and_latest_live_sample_wins(self):
        reset = START + WEEK
        limit = dict(primary=dict(used_percent=8, window_minutes=10080, resets_at=reset - 30))
        self.path.write_bytes(count(15, at=START + 60, limits=limit))
        self.index.scan()
        now = START + 300
        quota = dict(timestamp=now, windows=[dict(minutes=10080, reset=reset, used=10)])
        options = cycles.periods(self.index.conn, quota, now)
        self.assertEqual(len(options), 1)
        self.assertTrue(options[0]["active"])
        self.assertEqual((options[0]["reset"], options[0]["used"]), (reset, 10))
        self.assertFalse(cycles.periods(self.index.conn, quota, reset)[0]["active"])

    def test_early_refresh_late_old_samples_and_restart(self):
        handover = START + 86400 + 22
        old = START + WEEK
        new = handover + WEEK + 35

        def sample(at, end, percent, total):
            limits = dict(primary=dict(used_percent=percent, window_minutes=10080, resets_at=end))
            return count(total, at=at, limits=limits)

        # A busy minute straddles the reset. The last old-window message is
        # delivered after the first zero-percent notification.
        self.path.write_bytes(
            sample(START, old, 0, 15)
            + sample(handover - 1, old, 72, 30)
            + sample(handover, new - 4, 0, 45)
            + sample(handover + 3, new, 0, 60)
            + sample(handover + 24, old, 72, 75)
        )
        self.index.scan()
        self.index.conn.close()
        self.index = meter.Index(self.index.root, self.db)
        self.addCleanup(self.index.conn.close)
        now = handover + 31
        stale = self.index.limit
        self.assertEqual(stale['windows'][0]['reset'], old)
        direct = dict(timestamp=handover + 5, windows=[dict(minutes=10080, reset=new, used=0)])
        for account in (direct, {}):
            combined = cycles.current(account, stale, now)
            summary = cycles.summary(self.index.conn, combined, now)
            current = summary['windows'][0]
            self.assertEqual((current['start'], current['total'], current['used']), (handover, 45, 0))
            self.assertLessEqual(abs(current['reset']-new), 4)
            self.assertEqual(current['transition'], dict(at=handover, early=True, before=72, after=0, previousReset=old))
            periods = cycles.periods(self.index.conn, summary, now)
            self.assertEqual(len(periods), 2)
            self.assertTrue(periods[0]['active'])
            self.assertFalse(periods[1]['active'])
            self.assertEqual(periods[1]['end'], handover)
            with patch.object(cycles.time, 'time', return_value=now):
                totals=[]
                for end in (0, old):
                    part=cycles.read({'reset':[end],'minutes':[10080]},summary,lambda ids,_:{k:[] for k in ids})
                    totals.append(sum(x['values'][4] for x in part['sessions']))
                self.assertEqual(totals, [45, 30])

    def test_official_reset_survives_older_window_and_updates_normally(self):
        now=START+86400
        fresh=dict(minutes=10080,reset=now+WEEK,used=0)
        short=dict(minutes=300,reset=now+3600,used=64)
        direct=dict(timestamp=now,windows=[fresh,short])
        late=dict(timestamp=now+5,windows=[dict(fresh,reset=START+WEEK,used=72)])
        self.assertEqual([w['used'] for w in cycles.current(direct,late,now+6)['windows']], [0,64])
        late['windows'][0]=dict(fresh,reset=now+WEEK-4,used=1)
        self.assertEqual([w['used'] for w in cycles.current(direct,late,now+7)['windows']], [1,64])
        self.assertEqual(cycles.current({}, {}, now).get('windows',[]), [])

    def test_first_snapshot_from_old_session_arrives_after_new_one(self):
        now=START+86400
        fresh=dict(primary=dict(used_percent=0,window_minutes=10080,resets_at=now+WEEK))
        old=dict(primary=dict(used_percent=72,window_minutes=10080,resets_at=START+WEEK))
        self.path.write_bytes(count(15,at=now,limits=fresh)+count(30,at=now+5,limits=old))
        self.index.scan()
        result=cycles.summary(self.index.conn,self.index.limit,now+10)
        self.assertEqual(result['windows'][0]['used'],0)
        self.assertEqual(result['windows'][0]['reset'],now+WEEK)

    def test_scheduled_reset_keeps_boundary_and_expired_window_stays_expired(self):
        end = START + WEEK
        limit = dict(primary=dict(used_percent=90, window_minutes=10080, resets_at=end))
        self.path.write_bytes(count(15, at=START+40, limits=limit))
        self.index.scan()
        quota=dict(timestamp=end+180,windows=[dict(minutes=10080,reset=end+WEEK,used=2)])
        selected, previous = cycles.periods(self.index.conn,quota,end+180)
        self.assertEqual((selected['start'],previous['end']), (end,end))
        self.assertFalse(selected['transition']['early'])
        self.assertEqual(cycles.summary(self.index.conn,quota,end+WEEK)['windows'][0]['total'],None)

    def test_period_boundaries_and_utc_day_are_half_open(self):
        times = [START - 1, START, START + 86399, START + 86400, START + WEEK]
        self.path.write_bytes(b"".join(record(str(i), ts) for i, ts in enumerate(times)))
        self.index.scan()
        quota = dict(timestamp=START + 100, windows=[dict(minutes=10080, reset=START + WEEK, used=5)])
        with patch.object(cycles.time, "time", return_value=START + 86401):
            data = cycles.read({}, quota, lambda ids, visible: {sid: {} for sid in ids})
        self.assertEqual(data["sessions"][0]["values"][:6], [30, 24, 15, 6, 45, 3])
        self.assertEqual(rankings.local_total(DAY.isoformat(), DAY.isoformat()), 30)


class RankingTests(unittest.TestCase):
    def setUp(self):
        self.get = self.enterContext(patch.object(rankings, "get", side_effect=AssertionError("offline")))

    def test_leap_day_and_year_boundaries(self):
        self.assertEqual(rankings.span_bounds("week", DAY), (date(2024, 2, 24), DAY))
        self.assertEqual(rankings.span_bounds("month", DAY), (DAY, DAY))
        self.assertEqual(rankings.span_bounds("all", DAY), (None, DAY))
        self.assertEqual(rankings.span_bounds("week", date(2025, 1, 1))[0], date(2024, 12, 26))

    def test_day_query_and_incomplete_page(self):
        page = dict(period="custom", sortBy="tokens", pagination=dict(page=1, limit=100, totalUsers=1),
                    users=[dict(rank=1, username="sample", totalTokens=15)])
        self.get.side_effect = None
        self.get.return_value = json.dumps(page).encode()
        rows, total = rankings.account_page("day", DAY, 1, "codex")
        self.assertEqual((rows[0]["tokens"], total), (15, 1))
        query = parse_qs(urlsplit(self.get.call_args.args[0]).query)
        self.assertEqual(query["from"], query["to"])
        self.assertEqual(query["from"], [DAY.isoformat()])
        self.assertEqual(query["search"], ["client:codex"])
        page["users"].clear()
        self.get.return_value = json.dumps(page).encode()
        with self.assertRaises(ValueError):
            rankings.account_page("day", DAY, 1, "codex")

    def test_conflicting_second_page_stays_partial(self):
        first = [dict(rank=i, name=f"sample{i}", tokens=1000-i) for i in range(1, 101)]
        for name, tokens, total in [("SAMPLE1", 1, 101), ("new", 999, 101), ("new", 1, 102)]:
            tail = [dict(rank=101, name=name, tokens=tokens)]
            with self.subTest(name=name, tokens=tokens, total=total), patch.object(
                rankings, "account_page", side_effect=[(first.copy(), 101), (tail, total)]
            ):
                result = rankings.people("week", DAY, lambda *_: None, "any")
                self.assertFalse(result["complete"])
                self.assertEqual(result["rows"], first)


if __name__ == "__main__":
    unittest.main()
