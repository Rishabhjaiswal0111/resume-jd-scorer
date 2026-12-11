"""Sign in / out and the current user."""

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user
from app.core.config import Settings, get_settings
from app.core.errors import NotFoundError
from app.db.models import Organization, User
from app.db.session import get_session
from app.schemas.auth import CodeSent, DemoInfo, LoginRequest, UserView, VerifyRequest
from app.schemas.me import SignupRequest
from app.services import applicant_service, auth_service, verify_service

router = APIRouter(prefix="/auth", tags=["auth"])


async def _view(session: AsyncSession, user: User) -> UserView:
    org = await session.get(Organization, user.organization_id) if user.organization_id else None
    return UserView(
        id=user.id,
        email=user.email,
        name=user.name,
        is_demo=user.is_demo,
        role=user.role,
        email_verified=user.email_verified_at is not None,
        organization=org.name if org else None,
    )


@router.post("/login", response_model=UserView)
async def login(
    body: LoginRequest,
    response: Response,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> UserView:
    new = await auth_service.login(session, settings, email=body.email, password=body.password)
    response.set_cookie(
        settings.session_cookie_name,
        new.token,
        max_age=settings.session_days * 24 * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.app_env in ("staging", "prod"),
        path="/",
    )
    return await _view(session, new.user)


@router.post("/signup", response_model=UserView, status_code=201)
async def signup(
    body: SignupRequest,
    response: Response,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> UserView:
    """A candidate account, signed in at once. Team accounts are never made here.
    409 EMAIL_TAKEN when the email has an account; 422 for a wrong institute code;
    402 LIMIT_REACHED when the institute has no free seat; 503 PAUSED when sign-ups are
    paused. A code is emailed when email confirmation is on."""
    user = await applicant_service.signup(session, settings, body)
    view = await login(
        LoginRequest(email=body.email, password=body.password), response, session, settings
    )
    if user.email_verified_at is None:
        sent = await verify_service.send_code(session, settings, user)
        view.dev_code = sent.dev_code
    return view


@router.post("/verify/send", response_model=CodeSent)
async def send_code(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> CodeSent:
    """Email a new code. 429 CODE_TOO_SOON within a minute of the last (5 an hour)."""
    sent = await verify_service.send_code(session, settings, user)
    return CodeSent(sent_to=sent.sent_to, expires_at=sent.expires_at, dev_code=sent.dev_code)


@router.post("/verify", response_model=UserView)
async def verify(
    body: VerifyRequest,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> UserView:
    """Confirm the email. A student on their own starts the 7-day trial here."""
    account = await verify_service.confirm(session, settings, user, body.code)
    return await _view(session, account)


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> None:
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        await auth_service.logout(session, token)
    response.delete_cookie(settings.session_cookie_name, path="/")


@router.get("/me", response_model=UserView)
async def me(
    user: User = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> UserView:
    return await _view(session, user)


@router.get("/demo", response_model=DemoInfo)
async def demo(settings: Settings = Depends(get_settings)) -> DemoInfo:
    if settings.is_prod:
        raise NotFoundError("No demo account here")
    return DemoInfo(email=settings.demo_email, password=settings.demo_password.get_secret_value())
