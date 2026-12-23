import json
import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from core.contracts import Measurement
from core.physics import calculate_measurement
from offline.report_experiments import T4_REPORT, interventions, lid_periods, negative_runs, read_blocks, responses, run
from storage.database import connect, initialize
from storage.repositories import add_measurement

START = 1_800_000_000


def stamped(time):
    return datetime.fromtimestamp(time, timezone.utc).isoformat()


class ReportExperimentsTests(unittest.TestCase):
    def test_close_and_remove_notes_are_separated(self):
        rows = [dict(event_type=kind, started_at=stamped(t), description=note) for kind, t, note in (
            ('Kapak açıldı', 0, 'kapak açıldı'), ('Kapak açıldı', 3, 'a'), ('Kapak açıldı', 20, 'kapatıldı'),
            ('Ilık ürün eklendi', 30, 'eklendi'), ('Ilık ürün eklendi', 60, 'ürün çıkartıldı'))]
        actions = interventions(rows)
        self.assertEqual([kind for kind, _ in actions], ['open', 'open', 'close', 'add', 'remove'])
        self.assertEqual(lid_periods(actions), [(0, 20)])

    def test_negative_runs_mark_duration_and_censoring(self):
        def runs(values):
            raw = {i * 10: (0, 0, 0, v) for i, v in enumerate(values)}
            return list(negative_runs(read_blocks(raw, [], 2.05)[1]))
        short = runs([1] + [-1] * 8)[0]
        self.assertEqual((short['confirmed'], short['censored']), (None, True))
        self.assertFalse(runs([1] + [-1] * 8 + [1])[0]['censored'])
        self.assertEqual(runs([1] + [-1] * 13)[0]['confirmed'], 130)

    def test_response_stops_at_next_action(self):
        raw = {i * 10: (0, 0, 0, v) for i, v in enumerate((9.0, 8.0, 5.0, 6.0, 1.0, 2.0))}
        blocks = read_blocks(raw, [], 2.05)[1]
        first, second = responses(blocks, [('open', 12), ('close', 25), ('open', 35)])
        self.assertEqual([first[k] for k in ('before', 'lowest', 'delay', 'last', 'followed')], [8, 5, 8, 6, 18])
        self.assertEqual([second[k] for k in ('before', 'lowest', 'delay', 'last')], [6, 1, 5, 2])

    def test_single_lost_packet_is_not_a_gap(self):
        raw = {t: (0, 0, 0, 1) for t in (0, 10, 20, 40.0002, 50, 80, 90)}
        self.assertEqual(len(read_blocks(raw, [], 2.05)[1]), 2)

    def test_known_risk_event_is_scored(self):
        selected = json.loads(T4_REPORT.read_text(encoding='utf-8'))['by_horizon_minutes']['5']['selected']
        with TemporaryDirectory() as folder:
            database, output = Path(folder) / 'e.sqlite3', Path(folder) / 'out'
            initialize(database)
            with connect(database) as db:
                db.execute("INSERT INTO experiments VALUES (1,'control',?,?,'#1.1')", (stamped(START), stamped(START + 3000)))
                ids = {}
                for t in range(START, START + 3000, 10):
                    surface = 8.0 if START + 1510 <= t <= START + 1800 else 12.0
                    ids[t] = add_measurement(db, 1, calculate_measurement(
                        Measurement('S', datetime.fromtimestamp(t, timezone.utc), 10.0, 95.0, surface)))
                for key, method in enumerate(selected, 1):
                    forest = method == 'random_forest'
                    db.execute('INSERT INTO method_settings VALUES (?,?,?,5,?,?)',
                               (key, method, json.dumps(selected[method]['parameters']), 'v' * forest, 'm' * forest))
                    for tick in (START + 900, START + 1350, START + 1500):
                        warned = method == 'random_forest' and tick != START + 1350
                        db.execute('INSERT INTO predictions (measurement_id,setting_id,predicted_at,risk,first_displayed_at) '
                                   'VALUES (?,?,?,?,?)', (ids[tick], key, stamped(tick), warned,
                                                          stamped(tick + 2) if warned else None))
            with closing(sqlite3.connect(database)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM predictions').fetchone()[0], 9)
            report = run(database, output, frozen=Path(folder) / 'none')
            rows = {r['method']: r for r in report['summary'] if r['horizon'] == 5}
            forest = rows['random_forest']
            self.assertEqual([forest[k] for k in ('tp', 'fp', 'fn', 'tn')], [1, 1, 1, 0])
            self.assertEqual((forest['warned_events'], forest['median_lead']), (1, 8))
            self.assertIsNone(forest['timely_rate'])
            self.assertEqual([rows['threshold'][k] for k in ('tp', 'fp', 'fn', 'tn')], [0, 0, 2, 1])
            self.assertEqual(rows['threshold']['missed_events'], 1)


if __name__ == '__main__':
    unittest.main()
