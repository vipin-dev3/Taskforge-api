"""Unit tests for Celery tasks, SMTP email sender, and due-date reminder job."""

from datetime import timedelta
from unittest.mock import MagicMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.security import hash_password, utc_now
from app.db.base import Base
from app.models.enums import TaskPriority, TaskStatus
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.project import Project
from app.models.task import Task
from app.models.user import User
from app.services.email_dispatcher import CeleryEmailDispatcher
from app.services.email_sender import send_smtp_email
from app.workers.tasks import LoggedRetryTask, process_due_date_reminders


def test_celery_email_dispatcher_enqueues_tasks() -> None:
    dispatcher = CeleryEmailDispatcher()
    with (
        patch("app.workers.tasks.send_verification_email_task.delay") as m_ver,
        patch("app.workers.tasks.send_password_reset_email_task.delay") as m_rst,
        patch("app.workers.tasks.send_invitation_email_task.delay") as m_inv,
        patch("app.workers.tasks.send_task_assigned_email_task.delay") as m_tsk,
    ):
        dispatcher.send_verification_email(
            to_email="a@b.io", full_name="A", token="tok1"
        )
        dispatcher.send_password_reset_email(
            to_email="a@b.io", full_name="A", token="tok2"
        )
        dispatcher.send_invitation_email(
            to_email="c@b.io",
            organization_name="Acme",
            inviter_name="A",
            role="member",
            token="tok3",
        )
        dispatcher.send_task_assigned_email(
            to_email="c@b.io",
            assignee_name="C",
            task_title="Ship API",
            project_name="Core",
            organization_name="Acme",
        )

    m_ver.assert_called_once_with(to_email="a@b.io", full_name="A", token="tok1")
    m_rst.assert_called_once_with(to_email="a@b.io", full_name="A", token="tok2")
    m_inv.assert_called_once_with(
        to_email="c@b.io",
        organization_name="Acme",
        inviter_name="A",
        role="member",
        token="tok3",
    )
    m_tsk.assert_called_once_with(
        to_email="c@b.io",
        assignee_name="C",
        task_title="Ship API",
        project_name="Core",
        organization_name="Acme",
    )


def test_send_smtp_email_uses_configured_relay() -> None:
    settings = Settings(SMTP_HOST="mailhog", SMTP_PORT=1025, EMAIL_FROM="noreply@test.io")
    mock_smtp = MagicMock()
    with patch("app.services.email_sender.smtplib.SMTP", return_value=mock_smtp) as smtp_cls:
        smtp_cls.return_value.__enter__.return_value = mock_smtp
        send_smtp_email(
            settings,
            to_email="dev@test.io",
            subject="Hello",
            body_text="Plain body",
            body_html="<p>HTML</p>",
        )

    smtp_cls.assert_called_once_with("mailhog", 1025, timeout=10)
    mock_smtp.send_message.assert_called_once()


def test_due_date_reminder_job_notifies_and_deduplicates() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory: sessionmaker[Session] = sessionmaker(bind=engine, expire_on_commit=False)

    now = utc_now()
    with factory() as session:
        user = User(
            email="assignee@due.io",
            hashed_password=hash_password("Pass!1234"),
            full_name="Assignee",
            is_active=True,
            is_verified=True,
        )
        session.add(user)
        session.flush()

        org = Organization(name="Due Org", slug="due-org", created_by=user.id)
        session.add(org)
        session.flush()

        proj = Project(organization_id=org.id, name="Due Proj", created_by=user.id)
        session.add(proj)
        session.flush()

        due_task = Task(
            organization_id=org.id,
            project_id=proj.id,
            title="Urgent Due Task",
            status=TaskStatus.IN_PROGRESS,
            priority=TaskPriority.URGENT,
            due_date=now + timedelta(hours=6),
            assignee_id=user.id,
            created_by=user.id,
        )
        done_task = Task(
            organization_id=org.id,
            project_id=proj.id,
            title="Already Done",
            status=TaskStatus.DONE,
            priority=TaskPriority.LOW,
            due_date=now + timedelta(hours=2),
            assignee_id=user.id,
            created_by=user.id,
        )
        future_task = Task(
            organization_id=org.id,
            project_id=proj.id,
            title="Next Week",
            status=TaskStatus.TODO,
            priority=TaskPriority.MEDIUM,
            due_date=now + timedelta(days=7),
            assignee_id=user.id,
            created_by=user.id,
        )
        session.add_all([due_task, done_task, future_task])
        session.commit()

    with patch("app.workers.tasks.send_smtp_email") as mock_email:
        first_run = process_due_date_reminders(session_factory=factory)
        second_run = process_due_date_reminders(session_factory=factory)

    assert first_run == 1
    assert second_run == 0
    mock_email.assert_called_once()

    with factory() as session:
        notifications = session.query(Notification).all()
        assert len(notifications) == 1
        assert notifications[0].type == "task.due_soon"


def test_logged_retry_task_on_failure_logs_without_raising() -> None:
    task = LoggedRetryTask()
    task.name = "app.workers.tasks.test_task"
    task.on_failure(RuntimeError("smtp down"), "tid-1", (), {"to_email": "x@y.io"}, None)
