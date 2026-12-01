"""Sign-in rules: scrypt, constant-time checks, back-off, idle timeout and role checks."""

import pytest

from idsc.auth import passwords, roles, throttle


def test_scrypt_round_trip_and_refusals():
    h = passwords.hash_password("correct horse battery", n=2**12)
    assert h.startswith("scrypt$4096$8$1$")
    assert passwords.verify_password("correct horse battery", h)
    assert not passwords.verify_password("correct horse batterz", h)
    assert not passwords.verify_password("anything", "plain-text-password")
    assert not passwords.verify_password("anything", "")
    with pytest.raises(ValueError):
        passwords.hash_password("short")


def test_backoff_per_username_and_global():
    t = throttle.Throttle()
    assert t.wait_s("exam", now=0) == 0
    t.fail("exam", now=0)
    t.fail("Exam", now=1)  # usernames are case-insensitive
    assert t.wait_s("exam", now=1) == pytest.approx(2.0)
    t.fail("exam", now=3)
    assert t.wait_s("exam", now=3) == pytest.approx(4.0)
    t.succeed("exam")
    assert t.wait_s("exam", now=3) == 0
    for i in range(throttle.GLOBAL_FREE + 3):
        t.fail(f"user{i}", now=10)
    assert t.wait_s("someone-new", now=10) > 0  # a username spray slows everyone


def test_signup_rate_cap():
    cap = throttle.RateCap(limit=3, window_s=60)
    assert [cap.allow(now=0) for _ in range(4)] == [True, True, True, False]
    assert cap.allow(now=61)


def test_session_idle_timeout_and_role_checks():
    state: dict = {}
    roles.sign_in("admin", "exam", "tok", state)
    assert roles.require_role("admin", state=state).name == "exam"
    with pytest.raises(PermissionError):
        roles.require_role("redteam", state=state)
    entry = state[roles.KEY]
    assert roles.current(state, now=entry["seen"] + roles.IDLE_TIMEOUT_S - 1) is not None
    assert roles.current(state, now=entry["seen"] + 2 * roles.IDLE_TIMEOUT_S) is None
    with pytest.raises(PermissionError):
        roles.require_role("admin", state=state)
    with pytest.raises(PermissionError):
        roles.require(None, "viewer")


@pytest.mark.parametrize(
    "name,ok",
    [("neo", True), ("Red_Team-01", True), ("ab", False), ("<script>", False),
     ("a" * 17, False), ("x y", False), ("o'neil", False), ("", False), ("名前前前", False)],
)  # fmt: skip
def test_codename_rule(name, ok):
    assert roles.valid_codename(name) is ok
