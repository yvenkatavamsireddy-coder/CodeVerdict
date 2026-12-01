from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app import models, schemas
from passlib.context import CryptContext
from app.auth import issue_token
from app.demo import demo_enabled
from app.demo_config import DEMO_USERNAME, DEMO_PASSWORD_HASH
from sqlalchemy.exc import IntegrityError

router = APIRouter()

# password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def hash_password(password: str):
    return pwd_context.hash(password)

def verify_password(plain: str, hashed: str):
    return pwd_context.verify(plain, hashed)

@router.post("/register", response_model=schemas.UserResponse)
def register(user: schemas.UserCreate, db: Session = Depends(get_db)):
    if demo_enabled() and (user.username == DEMO_USERNAME or user.email == DEMO_USERNAME + "@example.invalid"):
        raise HTTPException(400, "Username or email already registered")
    existing = db.query(models.User).filter(models.User.username == user.username).first()
    if existing:
        raise HTTPException(status_code=400, detail="Username already taken")

    new_user = models.User(
        username=user.username,
        email=user.email,
        hashed_password=hash_password(user.password)
    )
    db.add(new_user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Username or email already registered")
    db.refresh(new_user)
    return new_user


@router.post("/login")
def login(user: schemas.UserLogin, db: Session = Depends(get_db)):
    db_user = db.query(models.User).filter(models.User.username == user.username).first()
    if not db_user and demo_enabled() and user.username == DEMO_USERNAME:
        if verify_password(user.password, DEMO_PASSWORD_HASH):
            db_user = models.User(username=DEMO_USERNAME, email=DEMO_USERNAME + "@example.invalid",
                                  hashed_password=DEMO_PASSWORD_HASH)
            db.add(db_user)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                db_user = db.query(models.User).filter_by(username=DEMO_USERNAME).first()
    if not db_user:
        raise HTTPException(status_code=400, detail="Invalid credentials")

    if not verify_password(user.password, db_user.hashed_password):
        raise HTTPException(status_code=400, detail="Invalid credentials")

    token = issue_token(db_user.id, db)
    return {"access_token": token, "token_type": "bearer"}