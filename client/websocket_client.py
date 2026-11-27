import threading
from typing import Callable, Optional
import websocket
from authentication import AuthenticationError, authenticate
from protocol import (
    FirstTurn, parse_server_message, MatchCreated, MatchStarted, MatchCancelled,
    ErrorMessage, TurnStarted, RoundResult, MatchResult, PlaySubmitted, Authenticated,
)

class MatchClient:
    def __init__(self, player_name: str, server_url: str = "ws://127.0.0.1:8080/"):
        self.player_name = player_name
        self.player_id: str | None = None
        self.server_url = server_url
        self.ws: Optional[websocket.WebSocket] = None
        self.on_authenticated: Optional[Callable[[Authenticated], None]] = None
        self.on_match_created: Optional[Callable[[MatchCreated], None]] = None
        self.on_match_started: Optional[Callable[[MatchStarted], None]] = None
        self.on_match_cancelled: Optional[Callable[[MatchCancelled], None]] = None
        self.on_error: Optional[Callable[[ErrorMessage], None]] = None
        self.on_first_turn: Optional[Callable[[FirstTurn], None]] = None
        self.on_turn_started: Optional[Callable[[TurnStarted], None]] = None
        self.on_play_submitted: Optional[Callable[[PlaySubmitted], None]] = None
        self.on_round_result: Optional[Callable[[RoundResult], None]] = None
        self.on_match_result: Optional[Callable[[MatchResult], None]] = None
        self.on_disconnected: Optional[Callable[[], None]] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

    def connect_and_queue(self):
        if self._thread and self._thread.is_alive():
            if self.player_id is None:
                self._report_error("Authentication is still in progress")
            else:
                self.send_message("queue|")
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        connection = websocket.WebSocket()
        self.ws = connection
        try:
            parsed_auth = authenticate(connection, self.player_name, self.server_url, self._stop)
            if parsed_auth is None:
                return
            self.player_id = parsed_auth.player_id
            self.player_name = parsed_auth.name
            if self._stop.is_set():
                return
            if self.on_authenticated:
                self.on_authenticated(parsed_auth)
            connection.settimeout(1)
            connection.send("queue|")
            while not self._stop.is_set():
                try:
                    message = connection.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                if not message:
                    break
                if not isinstance(message, str):
                    self._report_error("Unexpected binary message")
                    continue
                parsed = parse_server_message(message)
                if isinstance(parsed, MatchCreated):
                    if self.on_match_created:
                        self.on_match_created(parsed)
                elif isinstance(parsed, MatchStarted):
                    if self.on_match_started:
                        self.on_match_started(parsed)
                elif isinstance(parsed, MatchCancelled):
                    if self.on_match_cancelled:
                        self.on_match_cancelled(parsed)
                elif isinstance(parsed, ErrorMessage):
                    self._report_error(parsed.reason)
                elif isinstance(parsed, FirstTurn):
                    if self.on_first_turn:
                        self.on_first_turn(parsed)
                elif isinstance(parsed, TurnStarted):
                    if self.on_turn_started:
                        self.on_turn_started(parsed)
                elif isinstance(parsed, PlaySubmitted):
                    if self.on_play_submitted:
                        self.on_play_submitted(parsed)
                elif isinstance(parsed, RoundResult):
                    if self.on_round_result:
                        self.on_round_result(parsed)
                elif isinstance(parsed, MatchResult):
                    if self.on_match_result:
                        self.on_match_result(parsed)
                else:
                    self._report_error("Unknown server response")
        except (AuthenticationError, OSError, ValueError, websocket.WebSocketException) as error:
            if not self._stop.is_set():
                self._report_error(str(error))
        finally:
            connection.close()
            self.ws = None
            if self.on_disconnected:
                self.on_disconnected()

    def _report_error(self, reason: str):
        print(f"[{self.player_name}] Error: {reason}")
        if self.on_error:
            self.on_error(ErrorMessage(reason))

    def send_message(self, message: str) -> bool:
        connection = self.ws
        if not connection or not connection.connected or self._stop.is_set():
            self._report_error("Not connected")
            return False
        try:
            connection.send(message)
        except (OSError, websocket.WebSocketException) as error:
            self._report_error(str(error))
            return False
        return True

    def send_play(self, number: str) -> bool:
        if len(number) != 6 or not number.isascii() or not number.isdigit():
            self._report_error("Number must contain exactly six digits")
            return False
        return self.send_message(f"play|{self.player_id}|number={number}")

    def cancel_match(self):
        self.send_message(f"cancel|{self.player_id}")

    def disconnect(self):
        self._stop.set()
        connection = self.ws
        if connection:
            connection.close()
