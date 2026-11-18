import os
import tempfile
os.environ['APP_ENV'] = 'test'
os.environ['JWT_SECRET'] = 'testing-only-secret-which-is-long-enough-42'
_tmp = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
_tmp.close()
os.environ['DATABASE_URL'] = f'sqlite:///{_tmp.name}'
import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture(scope='session')
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def user_token(client):
    import uuid
    r = client.post('/api/auth/register', json={'email':f'{uuid.uuid4().hex}@example.com', 'password':'strongpassword123'})
    assert r.status_code == 201, r.text
    return r.json()['access_token']
