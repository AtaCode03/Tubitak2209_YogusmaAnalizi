import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from runtime import collector, live_worker
from storage.database import connect, initialize


class CollectorTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'config').mkdir()
        (root / 'config/runtime.json').write_text('{"serial_port":"COM6","default_horizon_minutes":15}')
        self.enterContext(patch.multiple(collector, ROOT=root, STATE=root / 'collector.json',
                                         LIVE_STATE=root / 'live_state.json', DEFAULT_FROZEN=root, _child=None))
        self.launch = Mock()
        self.launch.return_value.pid = 123
        self.launch.return_value.poll.return_value = None
        self.probe = Mock(return_value=100)

    def start(self, port=None):
        return collector.start(1, port, launcher=self.launch, probe=self.probe)

    def test_command_and_stop(self):
        self.start()
        args, kwargs = self.launch.call_args
        self.assertEqual(args[0], [sys.executable, '-X', 'utf8', '-m', 'runtime.live_worker',
                                   '--port', 'COM6', '--experiment-id', '1', '--horizon', '15'])
        self.assertFalse(kwargs['shell'])
        self.assertEqual(kwargs['cwd'], collector.ROOT)
        self.assertEqual(kwargs['creationflags'], getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        with self.assertRaises(RuntimeError):
            self.start()
        wait = Mock()
        self.assertFalse(collector.stop(2, probe=self.probe, wait=wait))
        collector.stop(1, probe=self.probe, wait=wait)
        self.assertEqual(sum(call.args[0] for call in wait.call_args_list), 10)
        self.launch.return_value.terminate.assert_called_once()

    def test_validation(self):
        for port in ('', 'com3', 'COM3 & dir', 'COM3\n', '--help', 'COM'):
            with self.assertRaises(ValueError):
                self.start(port)
        self.launch.assert_not_called()

    def test_frozen_and_status(self):
        (collector.ROOT / 'manifest.json').touch()
        self.start('COM12')
        self.assertEqual(self.launch.call_args.args[0][-1], '--frozen')
        collector.LIVE_STATE.write_text(json.dumps(dict(experiment_id=1, status='disconnected')))
        os.utime(collector.LIVE_STATE, None)
        result = collector.status(probe=self.probe)
        self.assertTrue(result['fresh'])
        self.assertIn('meşgul', result['error'])
        self.probe.return_value = 101
        collector._log(1).write_text('FileNotFoundError')
        self.assertIn('Model', collector.status(probe=self.probe)['error'])
        collector.stop(1, probe=self.probe)
        self.launch.return_value.terminate.assert_not_called()

    def test_process_identity(self):
        self.assertTrue(collector._identity(os.getpid()))

    def test_fake_source_stops_when_experiment_ends(self):
        database = collector.ROOT / 'test.sqlite3'
        initialize(database)
        with connect(database) as db:
            db.execute("INSERT INTO experiments VALUES (1, 'control', '2025-01-01', NULL, '')")
        selected = dict(threshold=dict(parameters=dict(margin_c=0.5)),
                        linear=dict(parameters=dict(window_minutes=15)),
                        random_forest=dict(parameters=dict(window_minutes=15)))
        self.enterContext(patch.multiple(live_worker, DEFAULT_DATABASE=database,
                                         LIVE_STATE=collector.LIVE_STATE,
                                         selected_setup=lambda h: (selected, None, 'v1', 'test.joblib')))
        self.start()

        def frames():
            source = live_worker.demo_frames(0)
            yield next(source)
            self.assertTrue(collector.status(probe=self.probe)['fresh'])
            with connect(database) as db:
                db.execute("UPDATE experiments SET ended_at='2026-01-01' WHERE id=1")
            yield next(source)
            self.fail('Deney kapandıktan sonra okuma sürdü.')

        state = live_worker.collect(frames(), 15, experiment_id=1)
        self.assertEqual('stopped', state['status'])
        with connect(database) as db:
            self.assertEqual(1, db.execute('SELECT COUNT(*) FROM measurements').fetchone()[0])
