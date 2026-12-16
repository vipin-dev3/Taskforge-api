"""Organization, membership, and invitation business logic."""

import re
import secrets
import uuid
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.core.security import ensure_utc, generate_opaque_token, hash_token, utc_now
from app.models.enums import ActivityAction, InvitationStatus, Role
from app.models.organization import Invitation, Membership
from app.models.user import User
from app.repositories.activity_repository import ActivityRepository
from app.repositories.organization_repository import (
    InvitationRepository,
    MembershipRepository,
    OrganizationRepository,
)
from app.repositories.user_repository import UserRepository
from app.schemas.organization import (
    InvitationCreateRequest,
    MemberResponse,
    OrganizationCreate,
    OrganizationResponse,
    OrganizationUpdate,
)
from app.services.email_dispatcher import EmailDispatcher, LoggingEmailDispatcher


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or f"org-{secrets.token_hex(3)}"


class OrganizationService:
    """Manages multi-tenant organizations, RBAC memberships, and invitations."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        email_dispatcher: EmailDispatcher | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.orgs = OrganizationRepository(session)
        self.memberships = MembershipRepository(session)
        self.invitations = InvitationRepository(session)
        self.users = UserRepository(session)
        self.activities = ActivityRepository(session)
        self.email_dispatcher: EmailDispatcher = email_dispatcher or LoggingEmailDispatcher()

    async def create_organization(
        self, user: User, payload: OrganizationCreate
    ) -> OrganizationResponse:
        """Create a new organization and assign the creator as Owner."""
        if payload.slug:
            existing = await self.orgs.get_by_slug(payload.slug)
            if existing is not None:
                raise ConflictError("Organization slug already in use", code="slug_taken")
            slug = payload.slug
        else:
            base_slug = _slugify(payload.name)
            slug = base_slug
            if await self.orgs.get_by_slug(slug) is not None:
                slug = f"{base_slug}-{secrets.token_hex(3)}"

        org = await self.orgs.create(name=payload.name, slug=slug, created_by=user.id)
        await self.memberships.create(org_id=org.id, user_id=user.id, role=Role.OWNER)
        await self.activities.create(
            org_id=org.id,
            actor_id=user.id,
            action=ActivityAction.ORGANIZATION_CREATED.value,
            details={"name": org.name, "slug": org.slug},
        )
        await self.session.commit()

        return OrganizationResponse(
            id=org.id,
            name=org.name,
            slug=org.slug,
            created_by=org.created_by,
            created_at=org.created_at,
            role=Role.OWNER,
        )

    async def list_user_organizations(self, user_id: uuid.UUID) -> list[OrganizationResponse]:
        """List all active organizations the user belongs to."""
        rows = await self.orgs.list_for_user(user_id)
        return [
            OrganizationResponse(
                id=org.id,
                name=org.name,
                slug=org.slug,
                created_by=org.created_by,
                created_at=org.created_at,
                role=role,
            )
            for org, role in rows
        ]

    async def get_organization(
        self, org_id: uuid.UUID, caller_role: Role
    ) -> OrganizationResponse:
        """Fetch an organization's details for an authorized member."""
        org = await self.orgs.get_by_id(org_id)
        if org is None:
            raise NotFoundError("Organization not found", code="organization_not_found")
        return OrganizationResponse(
            id=org.id,
            name=org.name,
            slug=org.slug,
            created_by=org.created_by,
            created_at=org.created_at,
            role=caller_role,
        )

    async def update_organization(
        self, org_id: uuid.UUID, payload: OrganizationUpdate, caller_role: Role
    ) -> OrganizationResponse:
        """Update organization settings."""
        org = await self.orgs.get_by_id(org_id)
        if org is None:
            raise NotFoundError("Organization not found", code="organization_not_found")
        updated = await self.orgs.update(org, name=payload.name)
        await self.session.commit()
        return OrganizationResponse(
            id=updated.id,
            name=updated.name,
            slug=updated.slug,
            created_by=updated.created_by,
            created_at=updated.created_at,
            role=caller_role,
        )

    async def list_members(self, org_id: uuid.UUID) -> list[MemberResponse]:
        """List all members of the specified organization."""
        rows = await self.memberships.list_members(org_id)
        return [
            MemberResponse(
                id=membership.id,
                user_id=user.id,
                email=user.email,
                full_name=user.full_name,
                role=membership.role,
                joined_at=membership.joined_at,
            )
            for membership, user in rows
        ]

    async def update_member_role(
        self,
        *,
        org_id: uuid.UUID,
        actor_membership: Membership,
        target_user_id: uuid.UUID,
        new_role: Role,
    ) -> MemberResponse:
        """Update a member's role while protecting owner privileges."""
        target = await self.memberships.get_membership(org_id, target_user_id)
        if target is None:
            raise NotFoundError("Member not found in organization", code="member_not_found")

        if (target.role == Role.OWNER or new_role == Role.OWNER) and (
            actor_membership.role != Role.OWNER
        ):
            raise ForbiddenError(
                "Only organization owners can grant or modify owner roles",
                code="owner_required",
            )

        if target.role == Role.OWNER and new_role != Role.OWNER:
            owner_count = await self.memberships.count_owners(org_id)
            if owner_count <= 1:
                raise BadRequestError(
                    "Cannot demote the last owner of the organization",
                    code="last_owner_protected",
                )

        updated = await self.memberships.update_role(target, new_role)
        user = await self.users.get_by_id(target_user_id)
        await self.activities.create(
            org_id=org_id,
            actor_id=actor_membership.user_id,
            action=ActivityAction.MEMBER_ROLE_UPDATED.value,
            details={"target_user_id": str(target_user_id), "role": new_role.value},
        )
        await self.session.commit()
        if user is None:
            raise NotFoundError("User not found", code="user_not_found")
        return MemberResponse(
            id=updated.id,
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=updated.role,
            joined_at=updated.joined_at,
        )

    async def remove_member(
        self,
        *,
        org_id: uuid.UUID,
        actor_membership: Membership,
        target_user_id: uuid.UUID,
    ) -> None:
        """Remove a member from an organization."""
        target = await self.memberships.get_membership(org_id, target_user_id)
        if target is None:
            raise NotFoundError("Member not found in organization", code="member_not_found")

        if target.role == Role.OWNER:
            if actor_membership.role != Role.OWNER:
                raise ForbiddenError(
                    "Only owners can remove another owner",
                    code="owner_required",
                )
            if await self.memberships.count_owners(org_id) <= 1:
                raise BadRequestError(
                    "Cannot remove the last owner of the organization",
                    code="last_owner_protected",
                )

        await self.memberships.delete(target)
        await self.activities.create(
            org_id=org_id,
            actor_id=actor_membership.user_id,
            action=ActivityAction.MEMBER_REMOVED.value,
            details={"target_user_id": str(target_user_id)},
        )
        await self.session.commit()

    async def leave_organization(self, membership: Membership) -> None:
        """Allow the authenticated user to leave an organization."""
        if membership.role == Role.OWNER:
            owner_count = await self.memberships.count_owners(membership.organization_id)
            if owner_count <= 1:
                raise BadRequestError(
                    "Cannot leave organization as the sole owner",
                    code="last_owner_protected",
                )
        await self.memberships.delete(membership)
        await self.activities.create(
            org_id=membership.organization_id,
            actor_id=membership.user_id,
            action=ActivityAction.MEMBER_LEFT.value,
            details={"user_id": str(membership.user_id)},
        )
        await self.session.commit()

    async def invite_member(
        self,
        *,
        org_id: uuid.UUID,
        inviter: User,
        payload: InvitationCreateRequest,
    ) -> Invitation:
        """Create a pending invitation and dispatch an invite email."""
        if payload.role == Role.OWNER:
            raise BadRequestError(
                "Cannot invite directly as owner; invite as admin and promote instead",
                code="invalid_invite_role",
            )

        org = await self.orgs.get_by_id(org_id)
        if org is None:
            raise NotFoundError("Organization not found", code="organization_not_found")

        normalized_email = payload.email.strip().lower()
        existing_user = await self.users.get_by_email(normalized_email)
        if existing_user is not None:
            existing_membership = await self.memberships.get_membership(org_id, existing_user.id)
            if existing_membership is not None:
                raise ConflictError(
                    "User is already a member of this organization",
                    code="already_member",
                )

        existing_invite = await self.invitations.get_pending_by_org_and_email(
            org_id, normalized_email
        )
        if existing_invite is not None:
            raise ConflictError(
                "A pending invitation already exists for this email",
                code="invitation_already_pending",
            )

        raw_token = generate_opaque_token()
        expires_at = utc_now() + timedelta(days=self.settings.INVITATION_EXPIRE_DAYS)
        invitation = await self.invitations.create(
            org_id=org_id,
            email=normalized_email,
            role=payload.role,
            token_hash=hash_token(raw_token),
            invited_by=inviter.id,
            expires_at=expires_at,
        )
        await self.activities.create(
            org_id=org_id,
            actor_id=inviter.id,
            action=ActivityAction.MEMBER_INVITED.value,
            details={"email": normalized_email, "role": payload.role.value},
        )
        await self.session.commit()

        self.email_dispatcher.send_invitation_email(
            to_email=normalized_email,
            organization_name=org.name,
            inviter_name=inviter.full_name,
            role=payload.role.value,
            token=raw_token,
        )
        return invitation

    async def list_invitations(self, org_id: uuid.UUID) -> list[Invitation]:
        """List invitations belonging to an organization."""
        return await self.invitations.list_for_org(org_id)

    async def revoke_invitation(
        self, org_id: uuid.UUID, invitation_id: uuid.UUID
    ) -> None:
        """Revoke a pending invitation scoped to the organization."""
        invitation = await self.invitations.get_by_id_for_org(invitation_id, org_id)
        if invitation is None:
            raise NotFoundError("Invitation not found", code="invitation_not_found")
        if invitation.status != InvitationStatus.PENDING:
            raise BadRequestError(
                "Only pending invitations can be revoked",
                code="invitation_not_pending",
            )
        await self.invitations.mark_revoked(invitation)
        await self.session.commit()

    async def accept_invitation(self, user: User, raw_token: str) -> MemberResponse:
        """Accept an invitation token for the signed-in user."""
        invitation = await self.invitations.get_by_token_hash(hash_token(raw_token))
        if invitation is None:
            raise BadRequestError("Invalid invitation token", code="invalid_invitation")

        if invitation.status != InvitationStatus.PENDING:
            raise BadRequestError(
                f"Invitation is already {invitation.status.value}",
                code="invitation_not_pending",
            )

        now = utc_now()
        if ensure_utc(invitation.expires_at) <= now:
            await self.invitations.mark_expired(invitation)
            await self.session.commit()
            raise BadRequestError("Invitation has expired", code="invitation_expired")

        if invitation.email.lower() != user.email.lower():
            raise ForbiddenError(
                "Invitation email does not match authenticated account",
                code="invitation_email_mismatch",
            )

        existing = await self.memberships.get_membership(invitation.organization_id, user.id)
        if existing is not None:
            await self.invitations.mark_accepted(invitation, now)
            await self.session.commit()
            raise ConflictError(
                "You are already a member of this organization",
                code="already_member",
            )

        membership = await self.memberships.create(
            org_id=invitation.organization_id,
            user_id=user.id,
            role=invitation.role,
        )
        await self.invitations.mark_accepted(invitation, now)
        await self.activities.create(
            org_id=invitation.organization_id,
            actor_id=user.id,
            action=ActivityAction.MEMBER_ADDED.value,
            details={"user_id": str(user.id), "role": invitation.role.value},
        )
        await self.session.commit()

        return MemberResponse(
            id=membership.id,
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=membership.role,
            joined_at=membership.joined_at,
        )
