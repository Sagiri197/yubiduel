
from typing import Optional, Any

class MatchCreated:
    def __init__(self, match_id: str, status: str):
        self.match_id = match_id
        self.status = status

class MatchStarted:
    def __init__(self, match_id: str, players: tuple[str, str], names: tuple[str, str]):
        self.match_id = match_id
        self.players = players
        self.names = names

class Authenticated:
    def __init__(self, player_id: str, name: str, token: str):
        self.player_id = player_id
        self.name = name
        self.token = token

class MatchCancelled:
    def __init__(self, match_id: str, reason: str):
        self.match_id = match_id
        self.reason = reason

class FirstTurn:
    def __init__(self, match_id: str, first_player: str):
        self.match_id = match_id
        self.first_player = first_player

class TurnStarted:
    def __init__(self, match_id: str, player: str, round_number: int, timeout: int):
        self.match_id = match_id
        self.player = player
        self.round_number = round_number
        self.timeout = timeout

class PlaySubmitted:
    def __init__(self, match_id: str, player: str, round_number: int, number: str):
        self.match_id = match_id
        self.player = player
        self.round_number = round_number
        self.number = number

class RoundResult:
    def __init__(
        self, match_id: str, round_number: int, winner: str, reason: str,
        number1: str, number2: str, score1: int, score2: int,
    ):
        self.match_id = match_id
        self.round_number = round_number
        self.winner = winner
        self.reason = reason
        self.number1 = number1
        self.number2 = number2
        self.score1 = score1
        self.score2 = score2

class MatchResult:
    def __init__(self, match_id: str, winner: str, score1: int, score2: int):
        self.match_id = match_id
        self.winner = winner
        self.score1 = score1
        self.score2 = score2

class ErrorMessage:
    def __init__(self, reason: str):
        self.reason = reason


def parse_server_message(message: str) -> Optional[Any]:
    if not message or '|' not in message:
        return None
    
    parts = message.split('|', 2)
    msg_type = parts[0].strip().upper()
    
    if msg_type == "ERROR":
        return ErrorMessage(parts[1] if len(parts) > 1 else "Unknown error")
    
    if msg_type == "MATCH_CREATED":
        return MatchCreated(
            match_id=parts[1] if len(parts) > 1 else None,
            status=parts[2] if len(parts) > 2 else "waiting"
        )
    
    if msg_type == "MATCH_CANCELLED" and len(parts) == 3:
        return MatchCancelled(match_id=parts[1], reason=parts[2])
    
    if msg_type == "FIRST_TURN" and len(parts) == 3:
        return FirstTurn(match_id=parts[1], first_player=parts[2])

    if msg_type in ("AUTHENTICATED", "MATCH_STARTED", "TURN_STARTED", "PLAY_SUBMITTED", "ROUND_RESULT", "MATCH_RESULT"):
        if len(parts) != 3:
            return ErrorMessage("Incomplete " + msg_type + " response")
        try:
            fields = {}
            for item in parts[2].split("|"):
                key, separator, value = item.partition("=")
                if not separator or key in fields:
                    raise ValueError("Invalid or duplicate field")
                fields[key] = value
            if msg_type == "AUTHENTICATED":
                if not parts[1] or not fields["name"]:
                    raise ValueError("Missing player identity")
                return Authenticated(parts[1], fields["name"], fields["token"])
            if msg_type == "MATCH_STARTED":
                players = (fields["player1"], fields["player2"])
                names = (fields["name1"], fields["name2"])
                if not all(players + names) or players[0] == players[1]:
                    raise ValueError("Invalid match players")
                return MatchStarted(parts[1], players, names)
            if msg_type == "PLAY_SUBMITTED":
                round_number = int(fields["round"])
                number = fields["number"]
                if round_number < 1 or len(number) != 6 or not number.isascii() or not number.isdigit():
                    raise ValueError("Invalid round or number")
                return PlaySubmitted(parts[1], fields["player"], round_number, number)
            if msg_type == "TURN_STARTED":
                round_number = int(fields["round"])
                timeout = int(fields["timeout"])
                if round_number < 1 or timeout < 0:
                    raise ValueError("Invalid round or timeout")
                return TurnStarted(parts[1], fields["player"], round_number, timeout)
            score1, score2 = int(fields["score1"]), int(fields["score2"])
            if score1 < 0 or score2 < 0:
                raise ValueError("Invalid score")
            if msg_type == "MATCH_RESULT":
                return MatchResult(parts[1], fields["winner"], score1, score2)
            round_number = int(fields["round"])
            if round_number < 1 or fields["reason"] not in ("numbers", "timeout"):
                raise ValueError("Invalid round result")
            return RoundResult(
                parts[1], round_number, fields["winner"], fields["reason"],
                fields["number1"], fields["number2"], score1, score2,
            )
        except (KeyError, ValueError) as error:
            return ErrorMessage(f"Invalid {msg_type} response: {error}")
    
    return None
