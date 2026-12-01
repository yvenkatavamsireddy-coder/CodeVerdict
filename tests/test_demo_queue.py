import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app import models
from app.demo_config import DEMO_USERNAME, DEMO_PASSWORD_HASH
from app.routes.demo_worker import claim, complete, Result
from app.routes.submissions import submit_code
from app.schemas import SubmissionCreate


class QueueTests(unittest.TestCase):
    def test_demo_only_queue_and_lease_recovery(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with Session(engine) as db, patch.dict(os.environ, {"CODEVERDICT_DEMO": "1"}):
            demo = models.User(username=DEMO_USERNAME, email="demo@example.invalid", hashed_password=DEMO_PASSWORD_HASH)
            visitor = models.User(username="visitor", email="visitor@example.invalid", hashed_password="unused")
            problem = models.Problem(title="sum", difficulty="easy", description="sum")
            problem.test_cases.append(models.TestCase(input="2", expected_output="2"))
            db.add_all([demo, visitor, problem])
            db.commit()
            body = SubmissionCreate(problem_id=problem.id, code="print(input())")
            with patch("app.routes.submissions.run_code", return_value={"verdict":"ran","output":"2"}):
                self.assertEqual(submit_code(body, db, visitor).verdict, "AC")
            self.assertIsNone(claim(db))
            submission = submit_code(body, db, demo)
            self.assertEqual(submission.verdict, "PENDING")
            first = claim(db)
            self.assertEqual(first["id"], submission.id)
            self.assertIsNone(claim(db))
            db.get(models.DemoJob, submission.id).lease_until = datetime.utcnow() - timedelta(seconds=1)
            db.commit()
            second = claim(db)
            with self.assertRaises(HTTPException) as stale:
                complete(submission.id, Result(lease=first["lease"], verdict="WA", runtime=1), db)
            self.assertEqual(stale.exception.status_code, 409)
            complete(submission.id, Result(lease=second["lease"], verdict="AC", runtime=42), db)
            self.assertEqual(submission.verdict, "AC")
            self.assertIsNone(claim(db))

