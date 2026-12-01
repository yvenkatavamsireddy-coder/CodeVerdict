import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import models
from app.database import Base
from app.routes.submissions import get_submission


class SubmissionAccessTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.owner = models.User(username="alice", email="a@example.org", hashed_password="unused")
        self.other = models.User(username="bob", email="b@example.org", hashed_password="unused")
        problem = models.Problem(title="Sum", description="Add two numbers", difficulty="easy")
        self.submission = models.Submission(user=self.owner, problem=problem, code="print(3)")
        self.db.add_all([self.submission, self.other])
        self.db.commit()

    def test_owner_can_read_submission(self):
        result = get_submission(self.submission.id, self.db, self.owner)
        self.assertEqual(result.id, self.submission.id)

    def test_private_and_missing_submissions_both_return_404(self):
        for submission_id in [self.submission.id, self.submission.id + 1]:
            with self.subTest(submission_id=submission_id):
                with self.assertRaises(HTTPException) as error:
                    get_submission(submission_id, self.db, self.other)
                self.assertEqual(error.exception.status_code, 404)
                self.assertEqual(error.exception.detail, "Submission not found")
