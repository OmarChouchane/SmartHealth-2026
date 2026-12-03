import pytest

from smarthealth.main import create_app


@pytest.fixture
def make_app(tmp_path):
    """Crée des apps sur les MÊMES fichiers SQLite : en créer une seconde = redémarrer."""
    apps = []

    def _make(**kwargs):
        app = create_app(
            str(tmp_path / "write.db"),
            str(tmp_path / "read.db"),
            str(tmp_path / "notif.db"),
            **kwargs,
        )
        apps.append(app)
        return app

    yield _make
    for app in apps:
        for conn in app.state.connexions:
            conn.close()
