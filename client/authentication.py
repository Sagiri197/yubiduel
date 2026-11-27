import threading
from urllib.parse import urlsplit, urlunsplit

import keyring
import websocket

from protocol import Authenticated, ErrorMessage, parse_server_message

KEYRING_SERVICE = "YubiDuel"


class AuthenticationError(Exception):
    pass


def _valid_token(token: str) -> bool:
    return len(token) == 64 and all(character in "0123456789abcdef" for character in token)


def authenticate(
    connection: websocket.WebSocket, player_name: str, server_url: str, stop: threading.Event,
) -> Authenticated | None:
    address = urlsplit(server_url)
    if (
        address.scheme not in ("ws", "wss") or not address.hostname
        or address.username is not None or address.password is not None or address.fragment
        or address.port == 0
    ):
        raise AuthenticationError("Invalid WebSocket server URL")
    if address.scheme == "ws" and address.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise AuthenticationError("Use wss:// for remote servers to protect your login token")
    credential_key = urlunsplit((address.scheme, address.netloc.lower(), address.path or "/", address.query, ""))
    try:
        token = keyring.get_password(KEYRING_SERVICE, credential_key)
        if token is not None and not _valid_token(token):
            raise AuthenticationError("Saved login is damaged. Clear it explicitly before creating a new guest.")
        if stop.is_set():
            return None
        connection.connect(server_url, timeout=5, redirect_limit=0)
        if connection.status != 101:
            raise AuthenticationError("WebSocket redirects are not allowed for authentication")
        if stop.is_set():
            return None
        if token is None:
            connection.send(f"register|{player_name}")
        else:
            connection.send(f"auth|{token}|name={player_name}")
        response = connection.recv()
        result = parse_server_message(response) if isinstance(response, str) else None
        if isinstance(result, ErrorMessage):
            raise AuthenticationError(result.reason)
        if not isinstance(result, Authenticated):
            raise AuthenticationError("Server did not return a valid authentication response")
        if token is None:
            if not _valid_token(result.token):
                raise AuthenticationError("Server returned an invalid login token")
            keyring.set_password(KEYRING_SERVICE, credential_key, result.token)
        elif result.token:
            raise AuthenticationError("Unexpected login token replacement")
        result.token = ""
        return result
    except keyring.errors.KeyringError as error:
        raise AuthenticationError(
            "Secure credential store unavailable. Unlock or configure your OS keyring.",
        ) from error
