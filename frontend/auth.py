"""User registration and login helper using salted PBKDF2-SHA256 password hashing."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from pathlib import Path
from typing import Any

import streamlit as st

USERS_FILE = Path(__file__).resolve().parent / ".users.json"


def _load_users() -> dict[str, dict[str, Any]]:
    if not USERS_FILE.exists():
        return {}
    try:
        data = json.loads(USERS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def _save_users(users: dict[str, dict[str, Any]]) -> None:
    USERS_FILE.write_text(json.dumps(users, indent=2), encoding="utf-8")


def _hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
    return salt.hex(), digest.hex()


def register_user(username: str, full_name: str, password: str) -> tuple[bool, str]:
    clean_user = username.strip().lower()
    clean_name = full_name.strip() or clean_user

    if not re.match(r"^[a-z0-9_.-]{3,32}$", clean_user):
        return False, "Username must be 3–32 characters (letters, numbers, _, ., -)."
    if len(password) < 6:
        return False, "Password must be at least 6 characters."

    users = _load_users()
    if clean_user in users:
        return False, "An account with this username already exists."

    salt_hex, hash_hex = _hash_password(password)
    users[clean_user] = {
        "full_name": clean_name,
        "salt": salt_hex,
        "password_hash": hash_hex,
    }
    _save_users(users)
    return True, "Account created! You can now sign in."


def authenticate_user(username: str, password: str) -> tuple[bool, str, dict[str, Any] | None]:
    clean_user = username.strip().lower()
    if not clean_user or not password:
        return False, "Please enter both username and password.", None

    users = _load_users()
    user_record = users.get(clean_user)
    if not user_record:
        return False, "Invalid username or password.", None

    _, candidate_hash = _hash_password(password, salt_hex=user_record["salt"])
    if not hmac.compare_digest(candidate_hash, user_record["password_hash"]):
        return False, "Invalid username or password.", None

    return True, "Signed in successfully.", {"username": clean_user, "full_name": user_record["full_name"]}


def render_login_page() -> None:
    """Render centered Login / Register screen."""
    _, center, _ = st.columns([1, 1.4, 1])

    with center:
        st.markdown("## Multi-Agent Dev System")
        st.caption("Sign in to access the AI Software Development Team Dashboard")

        login_tab, register_tab = st.tabs(["Sign In", "Create Account"])

        with login_tab:
            with st.form("login_form", clear_on_submit=False):
                username = st.text_input("Username", placeholder="e.g. neha")
                password = st.text_input("Password", type="password")
                submitted = st.form_submit_button("Sign In", type="primary", use_container_width=True)

            if submitted:
                ok, msg, profile = authenticate_user(username, password)
                if ok and profile:
                    st.session_state["authenticated"] = True
                    st.session_state["current_user"] = profile
                    st.rerun()
                else:
                    st.error(msg)

        with register_tab:
            with st.form("register_form", clear_on_submit=True):
                full_name = st.text_input("Full Name", placeholder="e.g. Neha")
                new_username = st.text_input("Choose Username", placeholder="e.g. neha")
                new_password = st.text_input("Choose Password (min 6 chars)", type="password")
                confirm_password = st.text_input("Confirm Password", type="password")
                reg_submitted = st.form_submit_button("Create Account", type="primary", use_container_width=True)

            if reg_submitted:
                if new_password != confirm_password:
                    st.error("Passwords do not match.")
                else:
                    ok, msg = register_user(new_username, full_name, new_password)
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)