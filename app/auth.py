from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from sqlalchemy.orm import Session
from app.database import get_db
from app import models
from dotenv import load_dotenv
import os

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = "HS256"

oauth2_scheme = HTTPBearer()


def issue_token(user_id: int, db: Session):
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=30)
    if SECRET_KEY:
        return jwt.encode({"sub": str(user_id), "exp": expires}, SECRET_KEY, algorithm=ALGORITHM)

    token = secrets.token_urlsafe(32)
    db.query(models.LoginSession).filter(models.LoginSession.expires_at <= now.replace(tzinfo=None)).delete()
    db.add(models.LoginSession(
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        user_id=user_id,
        expires_at=expires.replace(tzinfo=None),
    ))
    db.commit()
    return token


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(oauth2_scheme),
    db: Session = Depends(get_db)
):
    token = credentials.credentials
    try:
        if "." in token and SECRET_KEY:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            user_id = int(payload["sub"])
        else:
            session = db.query(models.LoginSession).filter(
                models.LoginSession.token_hash == hashlib.sha256(token.encode()).hexdigest(),
                models.LoginSession.expires_at > datetime.now(timezone.utc).replace(tzinfo=None),
            ).first()
            if session is None:
                raise JWTError("Unknown or expired session")
            user_id = session.user_id
    except (JWTError, TypeError, ValueError, KeyError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token"
        )

    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found"
        )
    return user


def require_admin(current_user: models.User = Depends(get_current_user)):
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admins only"
        )
    return current_user