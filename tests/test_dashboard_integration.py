import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from runtime import dashboard
from runtime.mode import published_database
from runtime.sources import experiment_database
from storage.database import DEFAULT_DATABASE, connect, initialize
from storage.repositories import create_experiment

APP = str(Path(__file__).resolve().parents[1] / 'app.py')


class DashboardIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, YOGUSMA_VIEWER='0'))

    def test_source_depends_on_mode(self):
        self.assertEqual(experiment_database(), DEFAULT_DATABASE)
        os.environ['YOGUSMA_VIEWER'] = '1'
        self.assertEqual(experiment_database(), published_database())

    def test_viewer_has_only_recorded_sources(self):
        os.environ['YOGUSMA_VIEWER'] = '1'
        app = AppTest.from_file(APP).run(timeout=30)
        self.assertFalse(app.exception)
        # Karşılaştırma sayfası yalnızca yerel rapor dosyası varsa görünür.
        self.assertEqual(app.sidebar.radio[0].options[:2], ['İzleme', 'Geçmiş kayıtlar'])
        self.assertNotIn('Deney yönetimi', app.sidebar.radio[0].options)
        self.assertEqual(app.main.radio[0].options, ['Kayıtlı deneyler'])
        app.sidebar.radio[0].set_value('Geçmiş kayıtlar').run(timeout=30)
        self.assertFalse(app.exception)
        self.assertEqual(app.main.radio[0].options, ['Deney'])

    def local_database(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        database = root / 'local.sqlite3'
        initialize(database)
        (root / 'config').mkdir()
        (root / 'config/runtime.json').write_text('{"serial_port":"COM6","default_horizon_minutes":15}')
        self.enterContext(patch.multiple(dashboard, DEFAULT_DATABASE=database, DEFAULT_FROZEN=root, ROOT=root))
        return database

    def test_publish_failure_preserves_closed_experiment(self):
        database = self.local_database()
        with connect(database) as db:
            experiment_id = create_experiment(db, 'control', datetime.now(timezone.utc))
        order = []

        def stop(value):
            self.assertEqual(value, experiment_id)
            with connect(database) as db:
                self.assertIsNotNone(db.execute('SELECT ended_at FROM experiments').fetchone()[0])
            order.append('stop')

        def publish():
            order.append('publish')
            return False, 'Yayın başarısız.'

        with patch.object(dashboard.collector, 'stop', side_effect=stop), \
                patch.object(dashboard.publish, 'publish', side_effect=publish):
            self.assertEqual(dashboard.finish_and_publish(experiment_id), (False, 'Yayın başarısız.'))
        self.assertEqual(order, ['stop', 'publish'])
        with connect(database) as db:
            self.assertIsNotNone(db.execute('SELECT ended_at FROM experiments').fetchone()[0])

    def test_failed_start_keeps_experiment_open_for_retry(self):
        database = self.local_database()
        start = self.enterContext(patch.object(dashboard.collector, 'start', side_effect=ValueError('Port hatası')))
        self.enterContext(patch.object(dashboard.collector, 'status', return_value={'running': False}))
        publish = self.enterContext(patch.object(dashboard.publish, 'publish'))
        app = AppTest.from_file(APP).run(timeout=30)
        app.sidebar.radio[0].set_value('Deney yönetimi').run(timeout=30)
        self.assertFalse(app.exception)
        start.assert_not_called()
        self.assertIn('Yayınla', [button.label for button in app.button])
        next(b for b in app.button if b.label == 'Deneyi başlat').click().run(timeout=30)
        self.assertFalse(app.exception)
        start.assert_called_once_with(1, 'COM6', setup={'default_horizon_minutes': 15})
        self.assertIn('Port hatası', app.error[0].value)
        self.assertIsNone(dashboard.list_experiments(database)[0]['ended_at'])
        next(b for b in app.button if b.label == 'Toplayıcıyı yeniden başlat').click().run(timeout=30)
        self.assertFalse(app.exception)
        self.assertEqual(start.call_count, 2)
        self.assertEqual(len(dashboard.list_experiments(database)), 1)
        publish.assert_not_called()

    def test_frozen_horizon_and_publish_retry(self):
        database = self.local_database()
        (database.parent / 'manifest.json').write_text('{"selected":{"selected_horizon_minutes":10}}')
        with connect(database) as db:
            create_experiment(db, 'control', datetime.now(timezone.utc))
        self.enterContext(patch.object(dashboard.collector, 'status', return_value={'running': False}))
        stop = self.enterContext(patch.object(dashboard.collector, 'stop'))
        publish = self.enterContext(patch.object(dashboard.publish, 'publish',
                                                side_effect=[(False, 'Yayın başarısız.'), (True, 'Yayımlandı.')]))
        app = AppTest.from_file(APP).run(timeout=30)
        app.sidebar.radio[0].set_value('Deney yönetimi').run(timeout=30)
        self.assertFalse(app.exception)
        horizon = next(box for box in app.selectbox if box.label == 'Tahmin süresi (dk)')
        self.assertTrue(horizon.disabled)
        self.assertEqual(horizon.value, 10)
        next(b for b in app.button if b.label == 'Deneyi bitir').click().run(timeout=30)
        self.assertFalse(app.exception)
        stop.assert_called_once_with(1)
        self.assertTrue(any('TR · Yayın başarısız.' in w.value for w in app.warning))
        next(b for b in app.button if b.label == 'Yayınla').click().run(timeout=30)
        app.run(timeout=30)
        self.assertFalse(app.exception)
        self.assertTrue(any('TR · Yayımlandı.' in s.value for s in app.success))
        self.assertEqual(publish.call_count, 2)
