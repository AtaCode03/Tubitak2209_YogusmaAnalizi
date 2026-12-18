import os

from storage.database import ROOT


def is_viewer():
    return os.environ.get('YOGUSMA_VIEWER') == '1'


def published_database():
    return ROOT / 'published/experiments.sqlite3'
