from runtime.mode import is_viewer, published_database
from storage.database import DEFAULT_DATABASE


def experiment_database():
    return published_database() if is_viewer() else DEFAULT_DATABASE
