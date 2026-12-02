import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/teste.db"
os.environ["SECRET_KEY"] = os.urandom(16).hex()
os.environ["SENHA_INICIAL"] = SENHA = os.urandom(8).hex()


@pytest.fixture(scope="session")
def app():
    from app.main import app as fastapi_app
    return fastapi_app


def _cliente(app, login):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    c.__enter__()
    r = c.post("/login", data={"login": login, "senha": SENHA}, follow_redirects=False)
    assert r.status_code == 303
    return c


@pytest.fixture(scope="session")
def admin(app):
    return _cliente(app, "admin")


@pytest.fixture(scope="session")
def fiscal(app):
    return _cliente(app, "fiscal")


@pytest.fixture(scope="session")
def comercial(app):
    return _cliente(app, "comercial")


@pytest.fixture(scope="session")
def consulta(app):
    return _cliente(app, "consulta")
