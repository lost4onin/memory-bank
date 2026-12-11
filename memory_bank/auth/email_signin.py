"""The browser side of email and password sign-up. The page never says whether an address is
already known: both outcomes read "check your inbox", and only the mail differs. The emailed link
lands on a page with one button, so a mail scanner opening the link changes nothing."""

import re
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from memory_bank.auth.mail import EmailSender, Mail
from memory_bank.auth.passwords import AlreadyOpen, NewLink, Passwords
from memory_bank.auth.web import SessionCookie
from memory_bank.pages.deps import templates
from memory_bank.security.ratelimit import Limit, RateLimiter, limit_by_address

PASSWORD_MIN, PASSWORD_MAX = 12, 128
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$")
SIGN_UPS = Limit("signup", max_hits=10, window=timedelta(hours=1))
LINKS = Limit("signup-link", max_hits=20, window=timedelta(hours=1))
SIGN_INS = Limit("signin-password", max_hits=30, window=timedelta(hours=1))
# Guesses at one address, from anywhere: ten an hour, then it waits.
GUESSES = Limit("guess", max_hits=10, window=timedelta(hours=1))
FAILED = "/?signin=failed#sign-in"
# Mail to one address, whoever asks: a cap on using the form to flood someone's inbox.
MAIL_PER_ADDRESS = Limit("mail", max_hits=3, window=timedelta(hours=1))

router = APIRouter()


def _door(request: Request) -> tuple[Passwords, EmailSender]:
    state = request.app.state
    if state.passwords is None or state.email_sender is None:
        raise HTTPException(404)
    return state.passwords, state.email_sender


def _form(request: Request, errors: list[str], name: str = "", email: str = "") -> Response:
    context = {
        "errors": errors,
        "name": name,
        "email": email,
        "password_min": PASSWORD_MIN,
        "password_max": PASSWORD_MAX,
    }
    status = 422 if errors else 200
    return templates.TemplateResponse(request, "email_signup.html", context, status_code=status)


def _problems(name: str, email: str, password: str) -> list[str]:
    problems = []
    if not 1 <= len(name) <= 80:
        problems.append("Give a name between 1 and 80 characters.")
    if len(email) > 254 or EMAIL.match(email) is None:
        problems.append("That email address does not look right.")
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        problems.append(f"Passwords are {PASSWORD_MIN} to {PASSWORD_MAX} characters long.")
    return problems


def _mail(email: str, outcome: NewLink | AlreadyOpen, link_base: str) -> Mail:
    if isinstance(outcome, NewLink):
        return Mail(
            email,
            "Your Cherish it sign-in link",
            "Someone, hopefully you, made a Cherish it password with this address.\n\n"
            "Open this link within the hour to finish:\n"
            f"{link_base}/auth/email/link?token={outcome.token}\n\n"
            "Not you? Ignore this mail; nothing opens without the link.\n",
        )
    return Mail(
        email,
        "You already have a Cherish it password",
        "Someone, hopefully you, tried to make a Cherish it password with this address.\n\n"
        "It already has one. Sign in with it instead.\n\n"
        "Not you? Nothing changed; you can ignore this mail.\n",
    )


@router.get("/auth/email/new")
def sign_up_page(request: Request) -> Response:
    _door(request)
    return _form(request, [])


@router.post("/auth/email/new", dependencies=[Depends(limit_by_address(SIGN_UPS))])
def sign_up(
    request: Request,
    name: Annotated[str, Form(max_length=200)],
    email: Annotated[str, Form(max_length=400)],
    password: Annotated[str, Form(max_length=400)],
) -> Response:
    passwords, sender = _door(request)
    name, email = name.strip(), email.strip()
    problems = _problems(name, email, password)
    if problems:
        return _form(request, problems, name, email)
    state = request.app.state
    with state.db_sessions.begin() as db:
        outcome = passwords.sign_up(db, email, password, name, state.clock.now())
    limiter: RateLimiter = state.rate_limiter
    allowed = limiter.hit(state.email_index.key(email)[:40], MAIL_PER_ADDRESS).allowed
    if allowed and sender.send(_mail(email, outcome, state.public_url)) is not None:
        return _form(request, ["The mail did not go out. Try again in a minute."], name, email)
    return templates.TemplateResponse(request, "email_sent.html", {})


@router.get("/auth/email/link")
def link_page(request: Request, token: str = "") -> Response:
    _door(request)
    return templates.TemplateResponse(request, "email_link.html", {"token": token})


@router.post("/auth/email/link", dependencies=[Depends(limit_by_address(LINKS))])
def follow_link(request: Request, token: Annotated[str, Form(max_length=100)]) -> Response:
    passwords, _ = _door(request)
    state = request.app.state
    with state.db_sessions.begin() as db:
        user_id = passwords.follow_link(db, token, state.clock.now())
    if user_id is None:
        page = templates.TemplateResponse(request, "email_link.html", {"expired": True})
        page.status_code = 410
        return page
    cookie: SessionCookie = state.session_cookie
    response = RedirectResponse("/today", status_code=303)
    cookie.attach(response, state.session_store.start(user_id, replacing=cookie.read(request)))
    return response


@router.post("/auth/email/signin", dependencies=[Depends(limit_by_address(SIGN_INS))])
def sign_in(
    request: Request,
    email: Annotated[str, Form(max_length=400)],
    password: Annotated[str, Form(max_length=400)],
) -> Response:
    passwords, _ = _door(request)
    state = request.app.state
    email = email.strip()
    limiter: RateLimiter = state.rate_limiter
    guesses = limiter.hit(state.email_index.key(email)[:40], GUESSES)
    if len(password) > PASSWORD_MAX or not guesses.allowed:
        return RedirectResponse(FAILED, status_code=303)
    with state.db_sessions.begin() as db:
        user_id = passwords.sign_in(db, email, password)
    if user_id is None:
        return RedirectResponse(FAILED, status_code=303)
    cookie: SessionCookie = state.session_cookie
    response = RedirectResponse("/today", status_code=303)
    cookie.attach(response, state.session_store.start(user_id, replacing=cookie.read(request)))
    return response
