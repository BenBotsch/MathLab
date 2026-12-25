"""The principal of a request (F-24.03).

M1 has no login: ``create_app`` stores one principal, by default the single-user
:data:`~mathlab.access.LOCAL_PROFILE`, and every route that changes state checks its rights.
"""

from fastapi import Request

from mathlab.access import LOCAL_PROFILE, Principal


def current_principal(request: Request) -> Principal:
    value = getattr(request.app.state, "principal", None)
    return value if isinstance(value, Principal) else LOCAL_PROFILE


__all__ = ["current_principal"]
