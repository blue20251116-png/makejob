from datetime import datetime, timedelta, timezone
import jwt
from argon2 import PasswordHasher, exceptions
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from .config import settings
from .db import get_db
from .models import User

hasher = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)
bearer = HTTPBearer(auto_error=False)


def hash_password(value: str) -> str:
    return hasher.hash(value)


def verify_password(value: str, hashed: str) -> bool:
    try:
        return hasher.verify(hashed, value)
    except (exceptions.VerificationError, exceptions.InvalidHashError):
        return False


def make_token(user_id: str) -> str:
    timestamp = datetime.now(timezone.utc)
    return jwt.encode({'sub': user_id, 'iat': timestamp, 'exp': timestamp + timedelta(hours=settings.token_expire_hours)}, settings.jwt_secret, algorithm='HS256')


def current_user(auth: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not auth or auth.scheme.lower() != 'bearer':
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='로그인이 필요합니다.')
    try:
        payload = jwt.decode(auth.credentials, settings.jwt_secret, algorithms=['HS256'])
        user_id = payload['sub']
    except (jwt.InvalidTokenError, KeyError):
        raise HTTPException(status_code=401, detail='인증이 만료되거나 유효하지 않습니다.')
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=401, detail='사용자를 찾을 수 없습니다.')
    return user
