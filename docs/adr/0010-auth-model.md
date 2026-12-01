# 0010 Roles: admin by password, red team by codename, viewer optional

Status: accepted. Owner: role D.

## Context

A public deployment needs an admin who runs the console and the Range, visitors who join the Range without accounts, and optionally a read-only viewer for examiners. No personal data should be collected and no admin may self-register.

## Decision

- Admin and viewer accounts live in `st.secrets` (`[admins]`, `[viewers]`) or the `IDSC_ADMINS` and `IDSC_VIEWERS` environment variables as scrypt strings from `hashlib.scrypt` (n 16384, r 8, p 1). `python -m idsc.auth.hash` prints a ready entry. There is no default account; without an admin the login page explains the setup and the Range stays closed.
- Verification is constant time (`hmac.compare_digest`), and unknown usernames still cost one scrypt run. Failed attempts back off exponentially per username and, beyond 20 a minute, for everyone. Red team sign-ups are capped at 30 a minute.
- Red teamers enter a codename and, in Invite code mode, the range code. The admin chooses Closed, Invite code (default) or Open.
- The signed-in actor lives only in the server-side session state of one tab. Nothing goes into URLs, cookies or logs. Two idle hours sign the user out; so does a refresh.
- `app.py` builds the navigation per role, and every page calls `require_role()` on its first line, so calling a page as the wrong role raises `PermissionError`. Viewers see admin pages with every action disabled; filters and row selection, which change nothing, stay usable.
- The public build sets `[client] showErrorDetails = "none"`.

## Consequences

- Accounts are not persistent and there is no password reset: the team edits secrets and redeploys.
- The idle timeout is enforced on each rerun, which is when it matters.
