"""Tamamlanan deneylerin yayımlanması."""

import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import NamedTuple

from runtime.mode import published_database
from storage.database import DEFAULT_DATABASE, ROOT, initialize_schema

_LOCK = Lock()


class PublishResult(NamedTuple):
    ok: bool
    mesaj: str


def build_snapshot(source=DEFAULT_DATABASE, target=None):
    source = Path(source).resolve()
    target = Path(target) if target is not None else published_database()
    if source == target.resolve():
        raise ValueError('Yayın dosyası yerel veritabanıyla aynı olamaz.')
    target.parent.mkdir(parents=True, exist_ok=True)
    # Yeni şema, silinmiş verilerin ve açık deneylere ait sayfaların kopyalanmasını önler.
    with TemporaryDirectory(dir=target.parent) as directory:
        temporary = Path(directory) / target.name
        with closing(sqlite3.connect(temporary, uri=True)) as db:
            db.execute('PRAGMA foreign_keys = ON')
            initialize_schema(db)
            db.execute('ATTACH DATABASE ? AS src', (source.as_uri() + '?mode=ro',))
            db.executescript("""
                BEGIN;
                INSERT INTO experiments SELECT * FROM src.experiments
                    WHERE ended_at IS NOT NULL ORDER BY id;
                INSERT INTO measurements SELECT * FROM src.measurements
                    WHERE experiment_id IN (SELECT id FROM main.experiments) ORDER BY id;
                INSERT INTO experiment_events SELECT * FROM src.experiment_events
                    WHERE experiment_id IN (SELECT id FROM main.experiments) ORDER BY id;
                INSERT INTO method_settings SELECT * FROM src.method_settings
                    WHERE id IN (SELECT setting_id FROM src.predictions
                        WHERE measurement_id IN (SELECT id FROM main.measurements)) ORDER BY id;
                INSERT INTO predictions SELECT * FROM src.predictions
                    WHERE measurement_id IN (SELECT id FROM main.measurements) ORDER BY id;
                COMMIT;
                DETACH DATABASE src;
                VACUUM;
            """)
        temporary.replace(target)
    return target


def _git(*args):
    return subprocess.run(
        ['git', *args], cwd=ROOT, capture_output=True, check=True,
        env={**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'LC_ALL': 'C'}, timeout=90,
    ).stdout.strip()


def _publish(message):
    path = build_snapshot(DEFAULT_DATABASE, published_database()).relative_to(ROOT).as_posix()
    if not _git('status', '--porcelain', '--', 'published/'):
        return PublishResult(True, 'Değişiklik yok.')
    if not _git('status', '--porcelain', '--', path):
        return PublishResult(True, 'Deney kayıtlarında değişiklik yok.')
    _git('add', '--', path)
    _git('commit', '-m', message, '--', path)
    try:
        _git('push')
    except subprocess.CalledProcessError as error:
        if b'[rejected]' not in error.stderr and b'non-fast-forward' not in error.stderr:
            return PublishResult(False, 'Gönderim başarısız. Yerel commit için git push komutunu yeniden deneyin.')
        try:
            _git('pull', '--rebase')
        except subprocess.CalledProcessError:
            if _git('diff', '--name-only', '--diff-filter=U'):
                _git('rebase', '--abort')
                return PublishResult(False, 'Yayın çakıştı. Birleştirme iptal edildi, yerel commit korundu.')
            return PublishResult(False, 'Uzak değişiklikler alınamadı. Git durumunu kontrol edin.')
        _git('push')
    return PublishResult(True, 'Deney kayıtları yayımlandı.')


def publish(message='Publish experiment records'):
    with _LOCK:
        try:
            return _publish(message)
        except subprocess.CalledProcessError as error:
            return PublishResult(False, f'git {error.cmd[1]} başarısız oldu. Git durumunu kontrol edin.')
        except subprocess.TimeoutExpired:
            return PublishResult(False, 'Git işlemi zaman aşımına uğradı. Git durumunu kontrol edin.')
        except (OSError, sqlite3.Error, ValueError):
            return PublishResult(False, 'Yayın hazırlanamadı. Veritabanı, Git ve dosya erişimini kontrol edin.')
