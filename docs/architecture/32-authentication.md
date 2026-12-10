# 32. Signing in

Date: 2026-12-02
Status: accepted

## Context

Paideia was built for one learner on one machine, and every endpoint
answered whoever asked. On that machine, that was the learner. Asked how to
deploy it, the answer had to start with that: put on a network as it was,
anyone who found the address could read every document, answer the
practice, and delete every environment. The project's owner asked for the
fix first: "make authentication for this app. Make sure the login page is
aesthetically pleasing as well using the previous design prompts".

What had to hold:

- Nothing of the library answers without a sign-in, from the page or from
  any other client.
- The sign-in itself cannot be the way in. Nobody who finds the address
  claims the installation first, guesses its password at speed, or learns
  which emails have accounts.
- The data model of record 15 stays: one learner per installation.
- The sign-in page is drawn by the rules of records 25 and 28 and the two
  briefs behind them: editorial, three colours, a serif that names, a sans
  that reads, a monospace that labels, rules instead of boxes, nothing
  generic.

## Decisions

### An account decides who gets in, not whose material it is

The tables are `accounts` (an email, a password hash, a count of wrong
passwords and a lock) and `account_sessions` (one per signed-in browser).
No other table changed. Every account sees the same environments, and its
answers count for the same learner.

Rejected: an owner on every environment, and on every answer. That makes
Paideia a service for many learners. It touches every query and every job,
and needs a learner state per account (record 15) and a review schedule per
account. Nobody asked for it. A second account is for someone the learner
lets in, such as a teacher, and the README says plainly that they share the
library.

### Accounts are made from the terminal

`python -m app.accounts create EMAIL` makes an account, typing the password
twice without echo. `password` sets a new one, `list` lists them and
`remove` deletes one. Only someone at the computer that runs Paideia can
make an account.

Rejected: a page that makes the first account when none exists. It is the
usual way for a self-hosted app, and on a server it is a race: whoever opens
the address first owns the library. While no account exists, the sign-in
page says how to make one instead of showing a form.

### Passwords: scrypt from the standard library

A password is stored only as a scrypt hash with its own 16-byte salt, at
one of OWASP's settings for scrypt (N=2^15, r=8, p=3: about 32 MiB and a
tenth of a second per hash). The hash records its settings,
`scrypt$N$r$p$salt$key`, so raising them later still checks old hashes. A
stored value that asks for more than N=2^20 matches nothing, so the
database cannot make one check take gigabytes. Passwords have 6 to 1,024
characters. The minimum was 12 when built; the project's owner set it to 6
on 2026-12-04.

Rejected: Argon2 through `argon2-cffi`. It is the first choice of OWASP's
list, and it is a compiled package to add, pin and keep for one function.
scrypt is the list's next choice, and is already in `hashlib`.

### Sessions in the database, a token in a cookie

Signing in stores a session and sends its token, 32 random bytes, in the
`paideia_session` cookie. The database keeps only the token's SHA-256, so a
copy of the database signs nobody in. A session lasts `SESSION_DAYS` (30)
from signing in. Signing out deletes the row, so a copied cookie stops
working too. A new password ends every session of the account.

The cookie is:
- HttpOnly, so no script on the page can read it;
- SameSite=Lax, so a request another site starts does not carry it;
- Secure when `SESSION_COOKIE_SECURE` says so, or else when the request
  came over HTTPS.

A proxy that takes HTTPS and forwards plain HTTP hides HTTPS from the API,
so a deployment sets `SESSION_COOKIE_SECURE=true`.

Rejected:
- **A signed token kept only in the cookie,** as JWTs are. It needs no
  lookup, and it cannot be ended before it expires. Signing out would only
  forget it in one browser.
- **The token in the browser's storage, sent as a header.** Any script that
  ran in the page could read it. A cookie the page cannot read keeps it out
  of reach.

### Every /api route behind one check

`main.py` mounts every feature router inside one router whose dependency,
`require_account`, answers 401 ("Sign in to continue.") without a live
session. Only `/api/auth/session`, `/api/auth/sign-in` and
`/api/auth/sign-out` are open, with the health checks, which a load
balancer calls and which the masthead shows on the sign-in page. A new
router is closed as soon as it is mounted there. A test asks the API's own
schema for every path and method under `/api`, 43 of them, and checks each
answers 401 without a session, so a router mounted anywhere else fails CI.

`GET /api/auth/session` never answers 401. Signed in as nobody is an
answer, with `has_accounts` beside it.

### Guessing is slow, and says nothing

- A wrong email and a wrong password get the same 401, "That email and
  password do not match.". An unknown email is checked against a hash no
  password matches, so both take as long.
- After five wrong passwords in a row, the account refuses every sign-in
  for five minutes, the right password included: 429, with `Retry-After`.
  Each wrong password after that locks it again. Guessing then goes at one
  password every five minutes, about 290 a day. The count is kept in the
  database with one `UPDATE … RETURNING`, so two wrong passwords sent at
  once both count. The right password, once the lock has passed, starts
  the count again.

The lock is per account, so someone who knows the email can keep its owner
waiting. At worst, they wait five minutes, or set a new password from the
terminal, which lifts the lock. A lock per address was rejected: behind a
proxy every request comes from the proxy's address, unless the API is told
which proxies to trust, and a lock that never fires is worse than one that
sometimes inconveniences.

### Changes asked for by unknown pages are refused

A request that changes something (anything but GET, HEAD and OPTIONS) is
refused with 403 when the browser says it came from a page that is neither
the API itself nor named in `CORS_ORIGINS`. The browser says so in the
Origin header, which it sends with every such request. SameSite=Lax already
keeps the cookie off requests from other sites. This check covers other
pages on the same site, such as another program on another port of
localhost. Signing in is checked the same way, so no page can sign a
browser into an account of its choosing.

`CORS_ORIGINS=*` is refused at start. Allowing credentials, which the
cookie needs, with a wildcard would let any site make requests that carry
it.

### The page: a gate, and a 401 heard everywhere

Every request sends the cookie (`credentials: "include"`). The page and the
API must therefore be on one site: `localhost` for both, or one domain in a
deployment.

The root layout wraps every page in a gate:
- It asks for the session before a page renders, and shows nothing of the
  library until the answer comes.
- A browser signed in as nobody goes to `/sign-in?next=<the address>`.
  Signing in returns there, but only to a path in the app: `//elsewhere`
  and full addresses go home.
- A 401 from any request, a session that expired or was ended elsewhere,
  is announced on the window. The gate hears it, forgets everything cached
  and goes to the sign-in page.
- The sign-in page and the guide are open. The guide explains Paideia and
  holds nothing of anyone's.

Signing out loads `/sign-in` as a new page, so nothing of the library stays
in memory. The masthead's Sign out shows who is signed in on hover.

*Amended 2026-12-10.* Signing out ends the session only once no request
that needs it is on its way. A page signed out the moment it opened still
had its first requests in flight. The API refused them for want of a
session, and the end-to-end test failed on one of two CI runs of the same
code. Now, while signing out:
- a new request waits, and is never sent once the page has gone;
- the requests already sent are answered first;
- if signing out fails, or a new session begins, what waited is sent.

Requests to `/api/auth/` need no session, and never wait.

The gate only spares the page from asking for what it would be refused.
The API is what keeps the library closed.

### The sign-in page

The design file is kept on the designer's machine (record 28), and it was
not on the machine this was built on. So the page was not drawn in Pencil
first. It was built by the rules of records 25 and 28, then checked in a
browser at every width and theme. It is to be drawn into the design file
from the built page.

- **A spread on a desktop.** On the left are a kicker ("Welcome back"),
  the headline in Instrument Serif at 88 px, as large as Home's welcome
  ("Your library is where you left it."), and one sentence in the sans.
  On the right, a hairline rule runs the height of the page, and beside
  it sits a 400 px column under an ink rule: Email, Password with Show,
  and Sign in as the ink block. That asymmetry is the briefs' grid.
- **The name, at the foot.** On the left, at the bottom, is one dictionary
  entry: a label, "From the Greek", then *paideía* in the serif's italic,
  and what it meant in the second ink. It is the only ornament, and it is
  quiet.
- **Fields without boxes.** Each field is an ink rule underneath that
  thickens and turns orange with the focus, as the environment form's
  are. A field the browser fills in keeps the paper and the ink, instead
  of the browser's own yellow or blue.
- **No grey button.** Sign in stays an ink block. An empty field is said
  in a sentence beside the orange mark, and given the focus.
- **A wrong password is said plainly.** The password is selected, to be
  typed again.
- **Forgotten passwords wait behind `[+]`.** "[+] Forgotten the
  password?" opens the command that sets a new one, with the email
  already typed in it.
- **With no account yet,** the headline is "Your library needs a key." The
  column gives three numbered steps and the command on the darker paper,
  then "I have made it", which asks again. If there is still no account, it
  says so rather than seeming to do nothing.
- **On a tablet and a phone** the three parts follow each other: headline,
  form, name. The masthead's gap on a phone went from 20 to 16 px, so
  Guide, the health mark, the theme and Sign out fit at 320 px.

## Testing

- **Backend:** 100 new tests, 1,070 in all at the time.
  - Every one of the 43 `/api` methods and paths answers 401 without a
    session. The health checks and the session stay open.
  - The cookie's attributes, Secure over HTTPS or by the setting, and
    `no-store` on the sign-in.
  - The same 401 for a wrong email and a wrong password, and the hash
    checked for an unknown email.
  - Only the token's hash is stored.
  - Signing out ends a copied cookie, and expired and unknown tokens are
    refused.
  - The lock: the fifth wrong password, the right one refused while
    locked, the count starting again, locking again after the lock passes.
  - The Origin check, for changes and for signing in, and a wildcard
    origin refused.
  - A new password signs out everywhere, and removing an account keeps the
    environments.
  - Each of the four commands, with two different passwords, too short a
    password, and an unknown account.
  - scrypt: settings recorded, a salt per hash, older settings still
    checked, and stored values of the wrong form or cost matching nothing.

  The existing tests sign in by replacing `require_account`, so they do
  not each pay for a hash. The new tests use a client that signs in
  through the API.
- **Frontend:** 23 new tests, 124 in all at the time.
  - The sign-in page signs in and goes on to `next`, but never outside the
    app.
  - It says a wrong password and selects the password, and names an empty
    field.
  - Show and Hide work, and the forgotten-password fold carries the email.
  - With no account it shows the three steps, says when there is still
    none, and shows the form once there is.
  - The gate shows the library only when signed in, sends a visitor to
    sign in with the address, and closes the page on a later 401.
  - The gate says when the API cannot be reached, and leaves the sign-in
    page and the guide open.
  - The client sends credentials, and a 401 at sign-in is not taken for a
    session ending.
- **The end-to-end journey** starts with a sign-in (step 0) and ends by
  signing out, finding an environment's page closed, and signing in again
  to land on it (step 18). The account is made by `tests.e2e.prepare`,
  from `web/e2e/account.ts`.
- **In a browser,** on a stack of its own (database, data folder and Redis
  database, the account made with the real command):
  - The sign-in page, at 1440, 1280, 834, 390 and 320 px, light and dark,
    with no console error and nothing wider than the window.
  - The first-account page, at 1280 and 390 px.
  - A wrong password with the forgotten-password fold open.
  - A link to an environment, through sign-in, landing on the
    environment.
  - The masthead signed in, at 1280, 390 and 320 px.
  - Signing out, which left no cookie.

  This check found three things, now fixed:
  - In the first-account steps, the `api` folder's name broke onto a line
    of its own.
  - The command ran out of its column instead of wrapping.
  - Before anything was typed, the disabled Sign in button was a grey
    block.

## Consequences

- **Every setup gains a step.** Make an account before the first sign-in,
  from `api/` (setup.md, step 7).
- **Six characters is a short password.** Through the page, the lock holds
  guessing to one password every five minutes. A stolen copy of the
  database is another matter: six lower-case letters are about 300 million
  passwords, about a year at a tenth of a second each on one core, and far
  less on many machines. On a server, a longer password is the safer choice.
- **The page and the API must share a site.** The cookie is SameSite=Lax:
  `localhost` for both, not `127.0.0.1` for one. A deployment serves both
  under one domain, best as one origin behind a proxy, and sets
  `CORS_ORIGINS` to the page's address and `SESSION_COOKIE_SECURE=true`.
- **No second factor, no reset by email.** Paideia sends no mail. A
  forgotten password is set again from the terminal.
- **The generated API documentation at `/docs` stays open.** It describes
  the endpoints and holds no data.
- **The lock can keep an owner waiting** for as long as someone keeps
  guessing at their email, five minutes at a time.
- **The README's screenshots and demo** start after the sign-in, as before.
