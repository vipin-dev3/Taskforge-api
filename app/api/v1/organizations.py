"""Organization, membership, and invitation endpoints."""

import uuid

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import get_current_user, get_organization_service, require_role
from app.models.enums import Role
from app.models.organization import Membership
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.organization import (
    AcceptInvitationRequest,
    InvitationCreateRequest,
    InvitationResponse,
    MemberResponse,
    OrganizationCreate,
    OrganizationResponse,
    OrganizationUpdate,
    UpdateMemberRoleRequest,
)
from app.services.organization_service import OrganizationService

router = APIRouter(prefix="/orgs", tags=["Organizations"])


@router.post(
    "",
    response_model=OrganizationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create organization",
    description="Creates a new multi-tenant organization and assigns the creator as Owner.",
)
async def create_organization(
    payload: OrganizationCreate,
    current_user: User = Depends(get_current_user),
    org_service: OrganizationService = Depends(get_organization_service),
) -> OrganizationResponse:
    return await org_service.create_organization(current_user, payload)


@router.get(
    "",
    response_model=list[OrganizationResponse],
    status_code=status.HTTP_200_OK,
    summary="List my organizations",
    description="Returns all organizations the authenticated user belongs to.",
)
async def list_my_organizations(
    current_user: User = Depends(get_current_user),
    org_service: OrganizationService = Depends(get_organization_service),
) -> list[OrganizationResponse]:
    return await org_service.list_user_organizations(current_user.id)


@router.post(
    "/invitations/accept",
    response_model=MemberResponse,
    status_code=status.HTTP_200_OK,
    summary="Accept organization invitation",
    description="Accepts a pending invitation token matching the authenticated user's email.",
)
async def accept_invitation(
    payload: AcceptInvitationRequest,
    current_user: User = Depends(get_current_user),
    org_service: OrganizationService = Depends(get_organization_service),
) -> MemberResponse:
    return await org_service.accept_invitation(current_user, payload.token)


@router.get(
    "/{org_id}",
    response_model=OrganizationResponse,
    status_code=status.HTTP_200_OK,
    summary="Get organization details",
)
async def get_organization(
    org_id: uuid.UUID,
    membership: Membership = Depends(require_role(Role.VIEWER)),
    org_service: OrganizationService = Depends(get_organization_service),
) -> OrganizationResponse:
    return await org_service.get_organization(org_id, caller_role=membership.role)


@router.patch(
    "/{org_id}",
    response_model=OrganizationResponse,
    status_code=status.HTTP_200_OK,
    summary="Update organization",
)
async def update_organization(
    org_id: uuid.UUID,
    payload: OrganizationUpdate,
    membership: Membership = Depends(require_role(Role.ADMIN)),
    org_service: OrganizationService = Depends(get_organization_service),
) -> OrganizationResponse:
    return await org_service.update_organization(org_id, payload, caller_role=membership.role)


@router.get(
    "/{org_id}/members",
    response_model=list[MemberResponse],
    status_code=status.HTTP_200_OK,
    summary="List organization members",
)
async def list_members(
    org_id: uuid.UUID,
    _membership: Membership = Depends(require_role(Role.VIEWER)),
    org_service: OrganizationService = Depends(get_organization_service),
) -> list[MemberResponse]:
    return await org_service.list_members(org_id)


@router.patch(
    "/{org_id}/members/{user_id}",
    response_model=MemberResponse,
    status_code=status.HTTP_200_OK,
    summary="Update member role",
)
async def update_member_role(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: UpdateMemberRoleRequest,
    actor_membership: Membership = Depends(require_role(Role.ADMIN)),
    org_service: OrganizationService = Depends(get_organization_service),
) -> MemberResponse:
    return await org_service.update_member_role(
        org_id=org_id,
        actor_membership=actor_membership,
        target_user_id=user_id,
        new_role=payload.role,
    )


@router.delete(
    "/{org_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove organization member",
)
async def remove_member(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    actor_membership: Membership = Depends(require_role(Role.ADMIN)),
    org_service: OrganizationService = Depends(get_organization_service),
) -> Response:
    await org_service.remove_member(
        org_id=org_id,
        actor_membership=actor_membership,
        target_user_id=user_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{org_id}/leave",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Leave organization",
)
async def leave_organization(
    membership: Membership = Depends(require_role(Role.VIEWER)),
    org_service: OrganizationService = Depends(get_organization_service),
) -> MessageResponse:
    await org_service.leave_organization(membership)
    return MessageResponse(message="You have left the organization")


@router.post(
    "/{org_id}/invitations",
    response_model=InvitationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Invite member by email",
)
async def invite_member(
    org_id: uuid.UUID,
    payload: InvitationCreateRequest,
    current_user: User = Depends(get_current_user),
    _membership: Membership = Depends(require_role(Role.ADMIN)),
    org_service: OrganizationService = Depends(get_organization_service),
) -> InvitationResponse:
    invitation = await org_service.invite_member(
        org_id=org_id,
        inviter=current_user,
        payload=payload,
    )
    return InvitationResponse.model_validate(invitation)


@router.get(
    "/{org_id}/invitations",
    response_model=list[InvitationResponse],
    status_code=status.HTTP_200_OK,
    summary="List organization invitations",
)
async def list_invitations(
    org_id: uuid.UUID,
    _membership: Membership = Depends(require_role(Role.ADMIN)),
    org_service: OrganizationService = Depends(get_organization_service),
) -> list[InvitationResponse]:
    invitations = await org_service.list_invitations(org_id)
    return [InvitationResponse.model_validate(inv) for inv in invitations]


@router.delete(
    "/{org_id}/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke organization invitation",
)
async def revoke_invitation(
    org_id: uuid.UUID,
    invitation_id: uuid.UUID,
    _membership: Membership = Depends(require_role(Role.ADMIN)),
    org_service: OrganizationService = Depends(get_organization_service),
) -> Response:
    await org_service.revoke_invitation(org_id, invitation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
