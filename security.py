import secrets

from flask import abort, request, session


def csrf_token():

    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)

    return session["csrf_token"]


def check_csrf():

    token = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")

    if not token or not expected or not secrets.compare_digest(token, expected):
        abort(400, description="Invalid security token. Refresh the page.")
