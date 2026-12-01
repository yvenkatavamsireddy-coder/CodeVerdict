from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import auth, models
from app.database import Base


class LoginSessionTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.user = models.User(username="tester", email="test@example.org", hashed_password="unused")
        self.db.add(self.user)
        self.db.commit()

    def authenticate(self, token):
        credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        return auth.get_current_user(credentials, self.db)

    def test_configured_jwt_authorizes_user(self):
        with patch.object(auth, "SECRET_KEY", "configured-test-secret"):
            token = auth.issue_token(self.user.id, self.db)
            self.assertEqual(self.authenticate(token).id, self.user.id)

    def test_database_session_expires_and_only_stores_digest(self):
        with patch.object(auth, "SECRET_KEY", None):
            token = auth.issue_token(self.user.id, self.db)
            self.assertEqual(self.authenticate(token).id, self.user.id)
            session = self.db.query(models.LoginSession).one()
            self.assertNotEqual(session.token_hash, token)
            session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            self.db.commit()
            for invalid in [token, "unknown"]:
                with self.assertRaises(HTTPException) as error:
                    self.authenticate(invalid)
                self.assertEqual(error.exception.status_code, 401)
