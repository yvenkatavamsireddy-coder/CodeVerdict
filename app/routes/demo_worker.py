from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app import models
from app.auth import oauth2_scheme
from app.database import get_db
from app.demo import demo_enabled
from app.demo_config import DEMO_USERNAME, DEMO_PASSWORD_HASH, WORKER_KEY_HASH


def authenticate_worker(credentials: HTTPAuthorizationCredentials = Depends(oauth2_scheme)):
    digest = hashlib.sha256(credentials.credentials.encode()).hexdigest()
    if not demo_enabled() or not secrets.compare_digest(digest, WORKER_KEY_HASH):
        raise HTTPException(403, "Worker authentication failed")


router = APIRouter(dependencies=[Depends(authenticate_worker)])


class Result(BaseModel):
    lease: str
    verdict: Literal["AC", "WA", "RE", "TLE"]
    runtime: int = Field(ge=0, le=2147483647)


@router.post("/claim")
def claim(db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    available = or_(models.DemoJob.lease_until.is_(None), models.DemoJob.lease_until <= now)
    entry = (db.query(models.DemoJob, models.Submission, models.Problem)
             .join(models.Submission, models.DemoJob.submission_id == models.Submission.id)
             .join(models.User, models.User.id == models.Submission.user_id)
             .join(models.Problem, models.Problem.id == models.Submission.problem_id)
             .filter(available, models.User.username == DEMO_USERNAME,
                     models.User.hashed_password == DEMO_PASSWORD_HASH,
                     models.Submission.verdict == "PENDING")
             .order_by(models.Submission.id).first())
    if entry is None:
        return None

    job, submission, problem = entry
    cases = (db.query(models.TestCase).filter_by(problem_id=problem.id)
             .order_by(models.TestCase.id).all())
    if not cases:
        raise HTTPException(409, "The problem has no test cases")
    lease = secrets.token_hex(24)
    seconds = max(1, min(problem.time_limit, 30))
    payload = {"id": submission.id, "lease": lease, "code": submission.code,
               "timeout": seconds, "cases": [[tc.input, tc.expected_output] for tc in cases]}
    updated = db.query(models.DemoJob).filter_by(submission_id=job.submission_id).filter(available).update(
        {"lease": lease, "lease_until": now + timedelta(seconds=60 + (seconds + 5) * len(cases))},
        synchronize_session=False)
    db.commit()
    return payload if updated else None


@router.post("/{submission_id}/result")
def complete(submission_id: int, result: Result, db: Session = Depends(get_db)):
    matched = db.query(models.DemoJob).filter_by(submission_id=submission_id, lease=result.lease).delete()
    if not matched:
        raise HTTPException(409, "Job already completed or reassigned")
    db.query(models.Submission).filter_by(id=submission_id).update(
        {"verdict": result.verdict, "runtime": result.runtime})
    db.commit()
    return {"saved": True}
