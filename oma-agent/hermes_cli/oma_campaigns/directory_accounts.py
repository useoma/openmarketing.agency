"""The directory accounts behind listings: show the person the sign-in OMA uses, and take theirs.

OMA creates a directory account with a password it generates. The person can always see that password in
Approvals and save it. When OMA can't sign in to an account that exists, the person either enters its password or lets
OMA reset it through the listing inbox; OMA then uses, and shows, the new password. OMA never resets one without that
yes: ``save_password(reset=True)`` is what lets ``directory-inbox`` return a reset mail, and only the person's own answer
in Approvals calls it. The passwords are in the account vault (``directory_vault``).
"""

from __future__ import annotations

import logging
from pathlib import Path
import sqlite3
from time import time

from . import directory_azn8, directory_ledger, directory_vault as vault, directory_web
from .directory_catalog import takes_pull_requests
from .directory_vault import AccountVaultError

_LOG = logging.getLogger(__name__)

# Directories whose route signs in with a username and password that OMA keeps.
_ROUTED_ACCOUNTS = {"azn8"}
_MAX_PASSWORD = 256


def supports_account(platform: str) -> bool:
    return platform in _ROUTED_ACCOUNTS or (
        directory_web.web_directory(platform) is not None and not takes_pull_requests(platform))


def _web_key(platform: str, email: str) -> str:
    return f"{platform}:{email.strip().lower()}"


def account(home: Path, platform: str, email: str) -> dict | None:
    """The sign-in OMA keeps for this directory and inbox, with its password, or None when there is none yet."""
    email = email.strip().lower()
    if platform in _ROUTED_ACCOUNTS:
        state = directory_azn8._load(home, email)
        if state is None:
            return None
        return {"email": email, "password": state["password"], "origin": state.get("origin", "oma"),
                "created_at": state["requested_at"], "signed_in": bool(state.get("key")),
                "reset_pending": directory_azn8._reset_pending(state)}
    if directory_web.web_directory(platform) is None:
        return None
    with directory_web._locked_accounts(home) as accounts:
        saved = accounts.get(_web_key(platform, email))
        if not isinstance(saved, dict):
            return None
        saved, login = dict(saved), vault.read(home, vault.directory_item(platform, email))
    if login is None:
        raise AccountVaultError("OMA's saved password for this account is gone.")
    return {"email": email, "password": login.password, "origin": saved.get("origin", "oma"),
            "created_at": saved.get("created_at"), "signed_in": bool(saved.get("confirmed_at") or saved.get("registered_at")),
            "reset_pending": directory_web._may_reset(saved)}


def reset_pending(home: Path, platform: str, email: str) -> bool:
    """Whether the owner said yes to a new password that the site doesn't have yet."""
    email = email.strip().lower()
    if platform in _ROUTED_ACCOUNTS:
        state = directory_azn8._load(home, email)
        return state is not None and directory_azn8._reset_pending(state)
    with directory_web._locked_accounts(home) as accounts:
        return directory_web._may_reset(accounts.get(_web_key(platform, email)) or {})


def save_password(home: Path, platform: str, email: str, password: str | None, *, reset: bool = False) -> dict:
    """Keep the person's password for the directory, or a new one OMA sets through a reset."""
    if reset == (password is not None):
        raise ValueError("Enter the password, or choose a reset.")
    if password is not None and (not isinstance(password, str) or not 0 < len(password) <= _MAX_PASSWORD
                                 or password != password.strip() or not password.isprintable()):
        raise ValueError("Enter the account password as it is, up to 256 characters.")
    email = email.strip().lower()
    now = int(time())
    if platform in _ROUTED_ACCOUNTS:
        directory_azn8.save_password(home, email, password or directory_web._password(), reset=reset, now=now)
    elif (entry := directory_web.web_directory(platform)) is not None:
        with directory_web._locked_accounts(home) as accounts:
            previous = accounts.get(_web_key(platform, email)) or {}
            # The vault first: a stop before the state is saved leaves the owner's question open, and answering it
            # again keeps the password the site has.
            with vault.edit(home) as logins:
                item = vault.directory_item(platform, email)
                old = logins.get(item)
                logins[item] = vault.changed(old, vault.SavedLogin(
                    entry["name"], email, password or directory_web._password(),
                    origins=directory_web.sign_in_origins(entry, old.origins if old else ())), reset=reset)
            saved = {"created_at": previous.get("created_at", now), "changed_at": now,
                     "origin": "you" if password else "oma-reset", "registered_at": now}
            if reset:
                saved["reset_requested_at"] = now
            accounts[_web_key(platform, email)] = saved
    else:
        raise ValueError("This directory does not use an account OMA keeps.")
    return account(home, platform, email)


def move_passwords(home: Path) -> None:
    """Move every password that still stands in plain text into the vault. What can't move now stays for the next time."""
    emails: set[str] = set()
    try:
        if directory_web.accounts_file(home).is_file():
            with directory_web._locked_accounts(home) as accounts:
                emails = {key.rpartition(":")[2] for key in accounts}
        directory_azn8.take_passwords(home, emails | directory_ledger.mailboxes(home, "azn8"))
    except (OSError, ValueError, sqlite3.Error) as error:  # a workspace that never connected an app has no private folder
        _LOG.debug("Not every saved directory password could be moved: %s", type(error).__name__)
