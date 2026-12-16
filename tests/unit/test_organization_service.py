"""Unit tests for OrganizationService, invitations, and RBAC guards."""

from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError
from app.core.security import generate_opaque_token, hash_token, utc_now
from app.models.enums import Role
from app.repositories.organization_repository import InvitationRepository
from app.schemas.organization import InvitationCreateRequest, OrganizationCreate
from app.services.organization_service import OrganizationService
from tests.factories import (
    FakeEmailDispatcher,
    add_membership,
    create_organization,
    create_user,
)


@pytest.mark.asyncio
async def test_create_org_auto_slug_and_duplicate_custom_slug(
    db_session: AsyncSession,
    test_settings: Settings,
    fake_email_dispatcher: FakeEmailDispatcher,
) -> None:
    owner = await create_user(db_session, email="owner@acme.io")
    service = OrganizationService(db_session, test_settings, fake_email_dispatcher)

    org1 = await service.create_organization(owner, OrganizationCreate(name="Acme Labs"))
    assert org1.slug == "acme-labs"
    assert org1.role == Role.OWNER

    # Auto-slug collision gets suffixed
    org2 = await service.create_organization(owner, OrganizationCreate(name="Acme Labs"))
    assert org2.slug.startswith("acme-labs-")

    # Explicit duplicate slug raises ConflictError
    with pytest.raises(ConflictError):
        await service.create_organization(
            owner, OrganizationCreate(name="Other", slug="acme-labs")
        )


@pytest.mark.asyncio
async def test_invitation_validations_and_acceptance(
    db_session: AsyncSession,
    test_settings: Settings,
    fake_email_dispatcher: FakeEmailDispatcher,
) -> None:
    owner = await create_user(db_session, email="owner@org.io")
    invitee = await create_user(db_session, email="invitee@org.io")
    stranger = await create_user(db_session, email="stranger@org.io")
    org = await create_organization(db_session, owner=owner, name="Org One", slug="org-one")

    service = OrganizationService(db_session, test_settings, fake_email_dispatcher)

    # Cannot invite directly as owner
    with pytest.raises(BadRequestError):
        await service.invite_member(
            org_id=org.id,
            inviter=owner,
            payload=InvitationCreateRequest(email="invitee@org.io", role=Role.OWNER),
        )

    await service.invite_member(
        org_id=org.id,
        inviter=owner,
        payload=InvitationCreateRequest(email="invitee@org.io", role=Role.MEMBER),
    )
    invite_token = fake_email_dispatcher.sent[-1].payload["token"]

    # Duplicate pending invite raises ConflictError
    with pytest.raises(ConflictError):
        await service.invite_member(
            org_id=org.id,
            inviter=owner,
            payload=InvitationCreateRequest(email="invitee@org.io", role=Role.MEMBER),
        )

    # Wrong user cannot accept
    with pytest.raises(ForbiddenError):
        await service.accept_invitation(stranger, invite_token)

    # Correct user accepts and joins as member
    member = await service.accept_invitation(invitee, invite_token)
    assert member.role == Role.MEMBER
    assert member.user_id == invitee.id


@pytest.mark.asyncio
async def test_expired_invitation_is_rejected(
    db_session: AsyncSession,
    test_settings: Settings,
    fake_email_dispatcher: FakeEmailDispatcher,
) -> None:
    owner = await create_user(db_session, email="o@org.io")
    invitee = await create_user(db_session, email="i@org.io")
    org = await create_organization(db_session, owner=owner)

    raw_token = generate_opaque_token()
    await InvitationRepository(db_session).create(
        org_id=org.id,
        email=invitee.email,
        role=Role.VIEWER,
        token_hash=hash_token(raw_token),
        invited_by=owner.id,
        expires_at=utc_now() - timedelta(hours=1),
    )
    await db_session.commit()

    service = OrganizationService(db_session, test_settings, fake_email_dispatcher)
    with pytest.raises(BadRequestError):
        await service.accept_invitation(invitee, raw_token)


@pytest.mark.asyncio
async def test_last_owner_protection_and_role_escalation_guards(
    db_session: AsyncSession,
    test_settings: Settings,
    fake_email_dispatcher: FakeEmailDispatcher,
) -> None:
    owner = await create_user(db_session, email="owner@guard.io")
    admin = await create_user(db_session, email="admin@guard.io")
    member = await create_user(db_session, email="member@guard.io")
    org = await create_organization(db_session, owner=owner)
    admin_membership = await add_membership(db_session, org=org, user=admin, role=Role.ADMIN)
    await add_membership(db_session, org=org, user=member, role=Role.MEMBER)

    service = OrganizationService(db_session, test_settings, fake_email_dispatcher)
    owner_membership = await service.memberships.get_membership(org.id, owner.id)
    assert owner_membership is not None

    # Last owner cannot leave or demote themselves
    with pytest.raises(BadRequestError):
        await service.leave_organization(owner_membership)
    with pytest.raises(BadRequestError):
        await service.update_member_role(
            org_id=org.id,
            actor_membership=owner_membership,
            target_user_id=owner.id,
            new_role=Role.ADMIN,
        )

    # Admin cannot promote someone to Owner or remove an Owner
    with pytest.raises(ForbiddenError):
        await service.update_member_role(
            org_id=org.id,
            actor_membership=admin_membership,
            target_user_id=member.id,
            new_role=Role.OWNER,
        )
    with pytest.raises(ForbiddenError):
        await service.remove_member(
            org_id=org.id,
            actor_membership=admin_membership,
            target_user_id=owner.id,
        )
