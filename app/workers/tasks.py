"""Celery background tasks for emails and scheduled due-date reminders."""

from datetime import timedelta
from typing import Any

from celery import Task as CeleryTask
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import utc_now
from app.db.session import get_sync_session_factory
from app.models.enums import TaskStatus
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.project import Project
from app.models.task import Task
from app.models.user import User
from app.services.email_sender import send_smtp_email
from app.workers.celery_app import celery_app

logger = get_logger(__name__)


class LoggedRetryTask(CeleryTask):
    """Base Celery task logging permanent failures after retries are exhausted."""

    def on_failure(
        self,
        exc: Exception,
        task_id: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        einfo: Any,
    ) -> None:
        logger.error(
            "celery_task_failed_permanently",
            task_name=self.name,
            task_id=task_id,
            error=str(exc),
            kwargs=kwargs,
        )
        super().on_failure(exc, task_id, args, kwargs, einfo)


@celery_app.task(
    name="app.workers.tasks.send_verification_email_task",
    base=LoggedRetryTask,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=5,
)
def send_verification_email_task(to_email: str, full_name: str, token: str) -> None:
    """Send account email verification link with exponential backoff retries."""
    settings = get_settings()
    verify_url = f"{settings.APP_BASE_URL}/api/v1/auth/verify-email?token={token}"
    send_smtp_email(
        settings,
        to_email=to_email,
        subject="Verify your TaskForge account",
        body_text=(
            f"Hi {full_name},\n\n"
            f"Verify your email using token: {token}\n"
            f"Verification URL: {verify_url}\n"
        ),
    )


@celery_app.task(
    name="app.workers.tasks.send_password_reset_email_task",
    base=LoggedRetryTask,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=5,
)
def send_password_reset_email_task(to_email: str, full_name: str, token: str) -> None:
    """Send password reset instructions."""
    settings = get_settings()
    send_smtp_email(
        settings,
        to_email=to_email,
        subject="Reset your TaskForge password",
        body_text=(
            f"Hi {full_name},\n\n"
            f"Use this token to reset your password: {token}\n"
            f"This token expires in {settings.PASSWORD_RESET_EXPIRE_MINUTES} minutes.\n"
        ),
    )


@celery_app.task(
    name="app.workers.tasks.send_invitation_email_task",
    base=LoggedRetryTask,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=5,
)
def send_invitation_email_task(
    to_email: str,
    organization_name: str,
    inviter_name: str,
    role: str,
    token: str,
) -> None:
    """Send organization invitation email."""
    settings = get_settings()
    send_smtp_email(
        settings,
        to_email=to_email,
        subject=f"You are invited to join {organization_name} on TaskForge",
        body_text=(
            f"{inviter_name} invited you to join {organization_name} as '{role}'.\n\n"
            f"Use this invitation token to accept: {token}\n"
        ),
    )


@celery_app.task(
    name="app.workers.tasks.send_task_assigned_email_task",
    base=LoggedRetryTask,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=5,
)
def send_task_assigned_email_task(
    to_email: str,
    assignee_name: str,
    task_title: str,
    project_name: str,
    organization_name: str,
) -> None:
    """Notify an assignee via email when a task is assigned to them."""
    settings = get_settings()
    send_smtp_email(
        settings,
        to_email=to_email,
        subject=f"[{organization_name}] Task assigned: {task_title}",
        body_text=(
            f"Hi {assignee_name},\n\n"
            f"You were assigned task '{task_title}' in project '{project_name}'.\n"
        ),
    )


def process_due_date_reminders(
    session_factory: sessionmaker[Session] | None = None,
) -> int:
    """Find tasks due within 24 hours without reminders sent, notify & email assignees."""
    factory = session_factory or get_sync_session_factory()
    settings = get_settings()
    now = utc_now()
    horizon = now + timedelta(hours=24)
    sent_count = 0

    with factory() as session:
        stmt = (
            select(Task, User, Project, Organization)
            .join(User, User.id == Task.assignee_id)
            .join(Project, Project.id == Task.project_id)
            .join(Organization, Organization.id == Task.organization_id)
            .where(
                Task.deleted_at.is_(None),
                Project.deleted_at.is_(None),
                Project.is_archived.is_(False),
                Task.assignee_id.is_not(None),
                Task.due_date.is_not(None),
                Task.due_date <= horizon,
                Task.status != TaskStatus.DONE,
                Task.reminder_sent_at.is_(None),
                User.is_active.is_(True),
            )
        )
        rows = session.execute(stmt).all()

        for task, assignee, project, org in rows:
            notification = Notification(
                organization_id=task.organization_id,
                user_id=assignee.id,
                type="task.due_soon",
                title=f"Task due soon: {task.title}",
                message=f"Task '{task.title}' in project '{project.name}' is due soon.",
                resource_type="task",
                resource_id=task.id,
                is_read=False,
            )
            session.add(notification)

            try:
                send_smtp_email(
                    settings,
                    to_email=assignee.email,
                    subject=f"[{org.name}] Reminder: '{task.title}' is due soon",
                    body_text=(
                        f"Hi {assignee.full_name},\n\n"
                        f"Reminder that task '{task.title}' in '{project.name}' "
                        f"is due at {task.due_date}.\n"
                    ),
                )
            except Exception as exc:
                logger.warning(
                    "due_date_reminder_email_failed",
                    task_id=str(task.id),
                    to_email=assignee.email,
                    error=str(exc),
                )

            task.reminder_sent_at = now
            sent_count += 1

        session.commit()

    logger.info("due_date_reminders_processed", count=sent_count)
    return sent_count


@celery_app.task(
    name="app.workers.tasks.send_due_date_reminders_task",
    base=LoggedRetryTask,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    max_retries=3,
)
def send_due_date_reminders_task() -> int:
    """Periodic Celery Beat task sending due-date reminders for upcoming tasks."""
    return process_due_date_reminders()
