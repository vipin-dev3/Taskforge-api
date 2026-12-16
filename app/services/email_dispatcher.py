"""Protocol and default dispatcher for asynchronous transactional emails."""

from typing import Protocol

from app.core.logging import get_logger

logger = get_logger(__name__)


class EmailDispatcher(Protocol):
    """Port for dispatching transactional emails from the service layer."""

    def send_verification_email(
        self, *, to_email: str, full_name: str, token: str
    ) -> None: ...

    def send_password_reset_email(
        self, *, to_email: str, full_name: str, token: str
    ) -> None: ...

    def send_invitation_email(
        self,
        *,
        to_email: str,
        organization_name: str,
        inviter_name: str,
        role: str,
        token: str,
    ) -> None: ...

    def send_task_assigned_email(
        self,
        *,
        to_email: str,
        assignee_name: str,
        task_title: str,
        project_name: str,
        organization_name: str,
    ) -> None: ...


class LoggingEmailDispatcher:
    """Fallback dispatcher that records email intent via structured logs."""

    def send_verification_email(
        self, *, to_email: str, full_name: str, token: str
    ) -> None:
        logger.info(
            "email_dispatched",
            template="verification",
            to_email=to_email,
            full_name=full_name,
        )

    def send_password_reset_email(
        self, *, to_email: str, full_name: str, token: str
    ) -> None:
        logger.info(
            "email_dispatched",
            template="password_reset",
            to_email=to_email,
            full_name=full_name,
        )

    def send_invitation_email(
        self,
        *,
        to_email: str,
        organization_name: str,
        inviter_name: str,
        role: str,
        token: str,
    ) -> None:
        logger.info(
            "email_dispatched",
            template="invitation",
            to_email=to_email,
            organization_name=organization_name,
            role=role,
        )

    def send_task_assigned_email(
        self,
        *,
        to_email: str,
        assignee_name: str,
        task_title: str,
        project_name: str,
        organization_name: str,
    ) -> None:
        logger.info(
            "email_dispatched",
            template="task_assigned",
            to_email=to_email,
            task_title=task_title,
        )


class CeleryEmailDispatcher:
    """Production email dispatcher enqueueing asynchronous Celery tasks."""

    def send_verification_email(
        self, *, to_email: str, full_name: str, token: str
    ) -> None:
        from app.workers.tasks import send_verification_email_task

        send_verification_email_task.delay(
            to_email=to_email,
            full_name=full_name,
            token=token,
        )

    def send_password_reset_email(
        self, *, to_email: str, full_name: str, token: str
    ) -> None:
        from app.workers.tasks import send_password_reset_email_task

        send_password_reset_email_task.delay(
            to_email=to_email,
            full_name=full_name,
            token=token,
        )

    def send_invitation_email(
        self,
        *,
        to_email: str,
        organization_name: str,
        inviter_name: str,
        role: str,
        token: str,
    ) -> None:
        from app.workers.tasks import send_invitation_email_task

        send_invitation_email_task.delay(
            to_email=to_email,
            organization_name=organization_name,
            inviter_name=inviter_name,
            role=role,
            token=token,
        )

    def send_task_assigned_email(
        self,
        *,
        to_email: str,
        assignee_name: str,
        task_title: str,
        project_name: str,
        organization_name: str,
    ) -> None:
        from app.workers.tasks import send_task_assigned_email_task

        send_task_assigned_email_task.delay(
            to_email=to_email,
            assignee_name=assignee_name,
            task_title=task_title,
            project_name=project_name,
            organization_name=organization_name,
        )
