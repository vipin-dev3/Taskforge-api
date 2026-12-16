"""Repositories for Organization, Membership, and Invitation entities."""

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import InvitationStatus, Role
from app.models.organization import Invitation, Membership, Organization
from app.models.user import User


class OrganizationRepository:
    """Data access methods for organizations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, *, name: str, slug: str, created_by: uuid.UUID) -> Organization:
        org = Organization(name=name.strip(), slug=slug, created_by=created_by)
        self.session.add(org)
        await self.session.flush()
        await self.session.refresh(org)
        return org

    async def get_by_id(self, org_id: uuid.UUID) -> Organization | None:
        stmt = select(Organization).where(
            Organization.id == org_id,
            Organization.deleted_at.is_(None),
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_slug(self, slug: str) -> Organization | None:
        stmt = select(Organization).where(
            Organization.slug == slug,
            Organization.deleted_at.is_(None),
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_user(self, user_id: uuid.UUID) -> list[tuple[Organization, Role]]:
        stmt = (
            select(Organization, Membership.role)
            .join(Membership, Membership.organization_id == Organization.id)
            .where(
                Membership.user_id == user_id,
                Organization.deleted_at.is_(None),
            )
            .order_by(Organization.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return [(row[0], row[1]) for row in result.all()]

    async def update(self, org: Organization, *, name: str) -> Organization:
        org.name = name.strip()
        await self.session.flush()
        await self.session.refresh(org)
        return org


class MembershipRepository:
    """Data access methods for organization memberships and RBAC roles."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_membership(
        self, org_id: uuid.UUID, user_id: uuid.UUID
    ) -> Membership | None:
        stmt = select(Membership).where(
            Membership.organization_id == org_id,
            Membership.user_id == user_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create(
        self, *, org_id: uuid.UUID, user_id: uuid.UUID, role: Role
    ) -> Membership:
        membership = Membership(organization_id=org_id, user_id=user_id, role=role)
        self.session.add(membership)
        await self.session.flush()
        await self.session.refresh(membership)
        return membership

    async def list_members(self, org_id: uuid.UUID) -> list[tuple[Membership, User]]:
        stmt = (
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.organization_id == org_id,
                User.deleted_at.is_(None),
            )
            .order_by(Membership.joined_at.asc())
        )
        result = await self.session.execute(stmt)
        return [(row[0], row[1]) for row in result.all()]

    async def count_owners(self, org_id: uuid.UUID) -> int:
        stmt = select(func.count(Membership.id)).where(
            Membership.organization_id == org_id,
            Membership.role == Role.OWNER,
        )
        result = await self.session.execute(stmt)
        return int(result.scalar_one())

    async def update_role(self, membership: Membership, role: Role) -> Membership:
        membership.role = role
        await self.session.flush()
        await self.session.refresh(membership)
        return membership

    async def delete(self, membership: Membership) -> None:
        await self.session.delete(membership)
        await self.session.flush()


class InvitationRepository:
    """Data access methods for organization invitations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_pending_by_org_and_email(
        self, org_id: uuid.UUID, email: str
    ) -> Invitation | None:
        stmt = select(Invitation).where(
            Invitation.organization_id == org_id,
            Invitation.email == email.strip().lower(),
            Invitation.status == InvitationStatus.PENDING,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_token_hash(self, token_hash: str) -> Invitation | None:
        stmt = select(Invitation).where(Invitation.token_hash == token_hash)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_id_for_org(
        self, invitation_id: uuid.UUID, org_id: uuid.UUID
    ) -> Invitation | None:
        stmt = select(Invitation).where(
            Invitation.id == invitation_id,
            Invitation.organization_id == org_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_org(self, org_id: uuid.UUID) -> list[Invitation]:
        stmt = (
            select(Invitation)
            .where(Invitation.organization_id == org_id)
            .order_by(Invitation.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def create(
        self,
        *,
        org_id: uuid.UUID,
        email: str,
        role: Role,
        token_hash: str,
        invited_by: uuid.UUID,
        expires_at: datetime,
    ) -> Invitation:
        invitation = Invitation(
            organization_id=org_id,
            email=email.strip().lower(),
            role=role,
            token_hash=token_hash,
            invited_by=invited_by,
            status=InvitationStatus.PENDING,
            expires_at=expires_at,
        )
        self.session.add(invitation)
        await self.session.flush()
        await self.session.refresh(invitation)
        return invitation

    async def mark_accepted(self, invitation: Invitation, accepted_at: datetime) -> None:
        invitation.status = InvitationStatus.ACCEPTED
        invitation.accepted_at = accepted_at
        await self.session.flush()

    async def mark_revoked(self, invitation: Invitation) -> None:
        invitation.status = InvitationStatus.REVOKED
        await self.session.flush()

    async def mark_expired(self, invitation: Invitation) -> None:
        invitation.status = InvitationStatus.EXPIRED
        await self.session.flush()
