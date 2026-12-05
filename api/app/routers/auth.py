"""Signing in and out, mounted under /api/auth, and the check every other
/api endpoint makes first (decision record 32).

Purpose
-------
Turn app/services/accounts.py into HTTP: a cookie that carries the session's
token, and the status codes the page acts on.

- The cookie is HttpOnly, so the page's scripts cannot read it, and
  SameSite=Lax, so a request another site makes does not carry it. It is
  Secure when settings.session_cookie_secure says, or else when the request
  came over HTTPS.
- require_account answers 401 to any request without a live session. main.py
  puts it in front of every /api router except this one; tests/test_auth_api.py
  checks that no route was left out.
- A request that changes something (anything but GET, HEAD and OPTIONS) is
  refused with 403 when a browser says it came from a page that is neither
  this API nor one named in CORS_ORIGINS. SameSite=Lax already keeps the cookie
  off other sites' requests; this covers another page on the same site, such
  as another port of localhost.
"""

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.config import settings
from app.db import SessionDep
from app.models import Account
from app.schemas import SessionRead, SignIn
from app.services import accounts as service

COOKIE = "paideia_session"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

SIGN_IN_FIRST = "Sign in to continue."
WRONG_CREDENTIALS = "That email and password do not match."
UNKNOWN_ORIGIN = "This request came from a page Paideia does not know."

router = APIRouter(prefix="/auth", tags=["auth"])


def check_origin(request: Request) -> None:
    """Refuse a change asked for by a page this API does not serve.

    A request without an Origin header did not come from a page's script or
    form (browsers send one with every such request that changes something),
    so it is let through: it carries a cookie only if its sender has one.
    """
    if request.method in SAFE_METHODS:
        return
    origin = request.headers.get("origin")
    if origin is None:
        return
    own = f"{request.url.scheme}://{request.url.netloc}"
    if origin != own and origin not in settings.cors_origin_list:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=UNKNOWN_ORIGIN)


def require_account(request: Request, session: SessionDep) -> Account:
    """The account this request is signed in as, or a 401."""
    check_origin(request)
    token = request.cookies.get(COOKIE)
    account = service.account_for_token(session, token) if token else None
    if account is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=SIGN_IN_FIRST)
    return account


def _secure(request: Request) -> bool:
    if settings.session_cookie_secure is not None:
        return settings.session_cookie_secure
    return request.url.scheme == "https"


@router.get("/session", response_model=SessionRead)
def read_session(request: Request, session: SessionDep) -> SessionRead:
    """Who this browser is signed in as. Never a 401: signed in as nobody is
    an answer, which the page turns into the sign-in page."""
    token = request.cookies.get(COOKIE)
    account = service.account_for_token(session, token) if token else None
    if account is not None:
        return SessionRead(email=account.email, has_accounts=True)
    return SessionRead(email=None, has_accounts=service.has_accounts(session))


@router.post("/sign-in", response_model=SessionRead)
def sign_in(
    data: SignIn, request: Request, response: Response, session: SessionDep
) -> SessionRead:
    """Check the email and password and, if they match, sign this browser in.

    Answers 401 for a wrong email or password, the same for both, and 429
    with Retry-After while the account is locked by wrong passwords.
    """
    check_origin(request)
    try:
        account = service.authenticate(session, data.email, data.password)
    except service.Locked as locked:
        minutes = -(-locked.seconds // 60)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                "Too many wrong passwords. Try again in "
                f"{minutes} minute{'s' if minutes != 1 else ''}."
            ),
            headers={"Retry-After": str(locked.seconds)},
        ) from None
    except service.WrongCredentials:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, detail=WRONG_CREDENTIALS
        ) from None
    token = service.start_session(session, account)
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.session_days * 24 * 60 * 60,
        path="/",
        secure=_secure(request),
        httponly=True,
        samesite="lax",
    )
    # Responses that sign someone in are never kept by a cache in between.
    response.headers["Cache-Control"] = "no-store"
    return SessionRead(email=account.email, has_accounts=True)


@router.post("/sign-out", status_code=status.HTTP_204_NO_CONTENT)
def sign_out(request: Request, response: Response, session: SessionDep) -> None:
    """End this browser's session and forget its cookie. Signing out when
    not signed in is no error."""
    check_origin(request)
    token = request.cookies.get(COOKIE)
    if token:
        service.end_session(session, token)
    response.delete_cookie(
        COOKIE, path="/", secure=_secure(request), httponly=True, samesite="lax"
    )
