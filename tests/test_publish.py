import hashlib
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from runtime import mode
from storage import publish
from storage.database import connect, initialize


class PublishTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'local'
        self.root.mkdir()
        self.remote = self.root.parent / 'remote.git'
        self.source = self.root.parent / 'source.sqlite3'
        self.enterContext(patch.object(mode, 'ROOT', self.root))
        self.enterContext(patch.multiple(publish, ROOT=self.root, DEFAULT_DATABASE=self.source))
        self.enterContext(patch.dict(os.environ, GIT_ALLOW_PROTOCOL='file',
                                     GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1',
                                     GIT_AUTHOR_NAME='Test', GIT_AUTHOR_EMAIL='test@example.invalid',
                                     GIT_COMMITTER_NAME='Test', GIT_COMMITTER_EMAIL='test@example.invalid'))
        self.target = mode.published_database()
        initialize(self.source)
        with connect(self.source) as db:
            for i, end in [(1, '2'), (2, None)]:
                db.execute("INSERT INTO experiments VALUES (?, 'x', '1', ?, '')", (i, end))
                db.execute("INSERT INTO measurements VALUES (?, ?, 's', '1', 1, 1, 1, 1, 1)", (i, i))
                db.execute("INSERT INTO experiment_events VALUES (?, ?, 'a', '1', NULL, '')", (i, i))
                db.execute("INSERT INTO method_settings VALUES (?, 'linear', '{}', ?, '', '')", (i, i * 5))
                db.execute("INSERT INTO predictions VALUES (?, ?, ?, '1', 0, NULL)", (i, i, i))

    def git(self, *args, cwd=None):
        return subprocess.run(['git', *args], cwd=cwd or self.root, capture_output=True,
                              check=True, text=True).stdout.strip()

    def repository(self):
        self.git('init', '--bare', '-b', 'test', self.remote)
        self.git('init', '-b', 'test')
        self.git('remote', 'add', 'origin', self.remote)
        self.git('commit', '--allow-empty', '-m', 'Initial')
        self.git('push', '-u', 'origin', 'test')

    def test_finished_only(self):
        def digest():
            return hashlib.sha256(publish.build_snapshot(self.source, self.target).read_bytes()).digest()
        first = digest()
        with connect(self.source) as db:
            db.execute("UPDATE experiments SET description='private' WHERE id=2")
        self.assertEqual(first, digest())
        with connect(self.target) as db:
            for table in ('experiments', 'measurements', 'experiment_events', 'method_settings', 'predictions'):
                self.assertEqual([1], [r[0] for r in db.execute(f'SELECT id FROM {table}')])
            self.assertFalse(db.execute('PRAGMA foreign_key_check').fetchall())

    def test_path_and_no_change(self):
        self.repository()
        (self.root / 'other').write_text('local')
        self.git('add', 'other')
        self.assertTrue(publish.publish().ok)
        self.assertEqual('published/experiments.sqlite3', self.git('ls-tree', '-r', '--name-only', 'HEAD'))
        head = self.git('rev-parse', 'HEAD')
        self.assertEqual('Değişiklik yok.', publish.publish().mesaj)
        self.assertEqual(head, self.git('rev-parse', 'HEAD'))
        self.assertEqual(head, self.git('rev-parse', 'HEAD', cwd=self.remote))

    def test_push_failure_and_retry_without_new_commit(self):
        self.repository()
        self.git('remote', 'set-url', '--push', 'origin', self.remote.parent / 'missing.git')
        self.assertFalse(publish.publish().ok)
        self.assertTrue(self.target.exists())
        pending = self.git('rev-parse', 'HEAD')
        self.assertNotEqual(pending, self.git('rev-parse', 'HEAD', cwd=self.remote))
        self.git('remote', 'set-url', '--push', 'origin', self.remote)
        self.assertTrue(publish.publish().ok)
        self.assertEqual(pending, self.git('rev-parse', 'HEAD', cwd=self.remote))
        self.assertEqual(pending, self.git('rev-parse', 'HEAD'))

    def test_missing_upstream(self):
        self.repository()
        self.assertTrue(publish.publish().ok)
        self.git('branch', '--unset-upstream')
        result = publish.publish()
        self.assertFalse(result.ok)
        self.assertIn('uzak dal', result.mesaj)

    def dirty_repository(self, remote_file):
        self.repository()
        local = self.root / 'local note'
        local.write_text('initial')
        self.git('add', local.name)
        self.git('commit', '-m', 'Track note')
        self.git('push')
        other = self.root.parent / 'other'
        self.git('clone', self.remote, other)
        (other / remote_file).write_text('remote')
        self.git('add', remote_file, cwd=other)
        self.git('commit', '-m', 'Remote change', cwd=other)
        self.git('push', cwd=other)
        local.write_text('local edits')
        return local

    def test_rebase_with_dirty_tree(self):
        local = self.dirty_repository('remote note')
        result = publish.publish()
        self.assertTrue(result.ok, result)
        self.assertEqual('local edits', local.read_text())
        self.assertEqual('remote', (self.root / 'remote note').read_text())
        self.assertEqual(self.git('rev-parse', 'HEAD'), self.git('rev-parse', 'HEAD', cwd=self.remote))
        self.assertEqual('initial', self.git('show', 'HEAD:local note', cwd=self.remote))

    def test_autostash_conflict_preserves_local_file_and_stops_push(self):
        local = self.dirty_repository('local note')
        remote_head = self.git('rev-parse', 'HEAD', cwd=self.remote)
        result = publish.publish()
        self.assertFalse(result.ok, result)
        self.assertIn('çakıştı', result.mesaj)
        self.assertEqual('local edits', local.read_text())
        self.assertEqual('', self.git('ls-files', '-u'))
        self.assertEqual('local edits', self.git('show', 'stash@{0}:local note'))
        self.assertEqual(remote_head, self.git('rev-parse', 'HEAD', cwd=self.remote))

    def test_rebase_and_conflict(self):
        self.repository()
        other = self.root.parent / 'other'
        self.git('clone', self.remote, other)
        for filename in ('note', 'published/experiments.sqlite3'):
            self.git('pull', '--ff-only', cwd=other)
            (other / filename).write_bytes(b'other')
            self.git('add', filename, cwd=other)
            self.git('commit', '-m', 'Other', cwd=other)
            self.git('push', cwd=other)
            with connect(self.source) as db:
                db.execute('UPDATE experiments SET description=?', (filename,))
            result = publish.publish()
            if filename == 'note':
                self.assertTrue(result.ok, result)
                self.assertTrue((self.root / filename).exists())
            else:
                self.assertFalse(result.ok)
                self.assertIn('çakıştı', result.mesaj)
                self.assertEqual('test', self.git('branch', '--show-current'))
                self.assertEqual('', self.git('status', '--porcelain'))

    def test_viewer(self):
        for flag in ('1', 'true', '0', ''):
            with patch.dict(os.environ, YOGUSMA_VIEWER=flag):
                self.assertEqual(flag == '1', mode.is_viewer())
