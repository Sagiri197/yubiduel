import math
import time
import tkinter as tk
from pathlib import Path
from typing import Callable

from protocol import MatchResult, RoundResult, TurnStarted, PlaySubmitted

TIMER = 5000


def format_time(millis: int) -> str:
    minutes = millis // 60000
    seconds = (millis // 1000) % 60
    millis = millis % 1000
    return f"{minutes:02d}:{seconds:02d}.{millis:03d}"


class RoundRow:
    def __init__(self, parents: list[tk.Frame], number: int):
        self.frames = [tk.Frame(parent) for parent in parents]
        self.entries = [tk.Entry(frame, state=tk.DISABLED) for frame in self.frames]
        self.labels = [tk.Label(frame, text=f"Round {number}") for frame in self.frames]
        for parent, frame, entry, label in zip(parents, self.frames, self.entries, self.labels):
            previous = parent.pack_slaves()
            if previous:
                frame.pack(fill=tk.X, before=previous[0])
            else:
                frame.pack(fill=tk.X)
            entry.pack()
            label.pack()

    def destroy(self):
        for frame in self.frames:
            frame.destroy()


class MatchScreen(tk.Frame):
    def __init__(
        self, parent: tk.Misc, me: str, on_play: Callable[[str], bool],
        on_return: Callable[[], None],
    ):
        super().__init__(parent)
        self.me = me
        self.on_play = on_play
        self.players: tuple[str, str] = ("?", "?")
        self.player_names: dict[str, str] = {}
        self.local_index = 0
        self.rounds: dict[int, RoundRow] = {}
        self.current_round = 0
        self.current_player: str | None = None
        self.submission_pending = False
        self.finished = False
        self.turn_animation_id: str | None = None
        self.turn_animation_player = 0
        self.countdown_id: str | None = None
        self.deadline = 0.0

        self.match_info = tk.Label(self, text="")
        self.match_info.pack()
        self.players_info = tk.Label(self, text="")
        self.players_info.pack()
        self.turn_label = tk.Label(self, text="Turn: deciding...")

        players_frame = tk.Frame(self)
        players_frame.pack(fill=tk.BOTH, expand=True)
        players_frame.columnconfigure((0, 1), weight=1, uniform="players")
        players_frame.rowconfigure(0, weight=1)
        self.player1_frame = tk.Frame(players_frame, relief=tk.RAISED, borderwidth=2)
        self.player2_frame = tk.Frame(players_frame, relief=tk.RAISED, borderwidth=2)
        self.player1_frame.grid(row=0, column=0, sticky=tk.NSEW)
        self.player2_frame.grid(row=0, column=1, sticky=tk.NSEW)
        self.player1_timer = tk.Label(self.player1_frame, text=format_time(TIMER))
        self.player2_timer = tk.Label(self.player2_frame, text=format_time(TIMER))
        self.player1_timer.pack()
        self.player2_timer.pack()
        self.user_icon = tk.PhotoImage(master=self, file=Path(__file__).resolve().parents[1] / "img" / "user.png")
        scale = max(1, math.ceil(max(self.user_icon.width(), self.user_icon.height()) / 16))
        self.user_icon = self.user_icon.subsample(scale)
        self.player1_label = tk.Label(
            self.player1_frame, text="?", fg="blue", image=self.user_icon, compound=tk.LEFT,
        )
        self.player2_label = tk.Label(
            self.player2_frame, text="?", image=self.user_icon, compound=tk.LEFT,
        )
        self.player1_label.pack()
        self.player2_label.pack()
        self.player1_score = tk.Label(self.player1_frame, text="Score: 0")
        self.player2_score = tk.Label(self.player2_frame, text="Score: 0")
        self.player1_score.pack()
        self.player2_score.pack()

        self.history_canvases: list[tk.Canvas] = []
        self.rounds_frames: list[tk.Frame] = []
        scrollbar = tk.Scrollbar(players_frame, orient=tk.VERTICAL, command=self.scroll_history)
        scrollbar.grid(row=0, column=2, sticky=tk.NS)
        for frame in (self.player1_frame, self.player2_frame):
            canvas = tk.Canvas(frame, width=1, height=1, highlightthickness=0)
            canvas.pack(fill=tk.BOTH, expand=True)
            canvas.config(yscrollcommand=scrollbar.set)
            rounds_frame = tk.Frame(canvas)
            window = canvas.create_window((0, 0), window=rounds_frame, anchor=tk.NW)
            rounds_frame.bind(
                "<Configure>", lambda _event, canvas=canvas: canvas.config(scrollregion=canvas.bbox("all")),
            )
            canvas.bind(
                "<Configure>", lambda event, canvas=canvas, window=window: canvas.itemconfigure(window, width=event.width),
            )
            self.history_canvases.append(canvas)
            self.rounds_frames.append(rounds_frame)

        self.turn_label.pack()
        self.feedback = tk.Label(self, text="", fg="red")
        self.feedback.pack()
        self.return_button = tk.Button(self, text="Return to queue", command=on_return)

    def scroll_history(self, *args: str):
        for canvas in self.history_canvases:
            canvas.yview(*args)

    def stop_turn_animation(self):
        if self.turn_animation_id is not None:
            self.after_cancel(self.turn_animation_id)
            self.turn_animation_id = None

    def stop_countdown(self):
        if self.countdown_id is not None:
            self.after_cancel(self.countdown_id)
            self.countdown_id = None

    def disable_input(self):
        if self.current_round in self.rounds:
            for entry in self.rounds[self.current_round].entries:
                entry.config(state=tk.DISABLED)

    def stop(self):
        self.stop_turn_animation()
        self.stop_countdown()
        self.current_player = None
        self.disable_input()

    def animate_turn(self):
        players = (self.player1_label.cget("text"), self.player2_label.cget("text"))
        self.turn_label.config(text="Turn: deciding... " + players[self.turn_animation_player])
        self.turn_animation_player = 1 - self.turn_animation_player
        self.turn_animation_id = self.after(200, self.animate_turn)

    def set_first_turn(self, first_player: str) -> bool:
        if first_player not in self.players:
            return False
        self.stop_turn_animation()
        self.turn_label.config(text="Turn: " + self.player_names[first_player])
        return True

    def set_match(self, match_id: str, players: tuple[str, str], names: tuple[str, str]):
        self.stop()
        for row in self.rounds.values():
            row.destroy()
        self.rounds.clear()
        self.players = players
        self.player_names = dict(zip(players, names))
        self.local_index = self.players.index(self.me)
        self.current_round = 0
        self.finished = False
        self.submission_pending = False
        self.return_button.pack_forget()
        self.feedback.config(text="")
        self.turn_label.config(fg="black")
        self.match_info.config(text="Match " + match_id)
        self.players_info.config(text="Players: " + " vs ".join(names))
        self.player1_label.config(text=self.player_names[self.me])
        self.player2_label.config(text=self.player_names[self.players[1 - self.local_index]])
        self.update_scores(0, 0)
        self.add_round(1)
        self.turn_animation_player = 0
        self.animate_turn()

    def add_round(self, number: int):
        row = RoundRow(self.rounds_frames, number)
        self.rounds[number] = row
        self.current_round = number
        validate = self.register(
            lambda value: len(value) <= 6 and (not value or (value.isascii() and value.isdigit())),
        )
        row.entries[0].config(validate="key", validatecommand=(validate, "%P"))
        row.entries[0].bind("<Return>", self.submit_play)
        self.player1_timer.config(text=format_time(TIMER))
        self.player2_timer.config(text=format_time(TIMER))
        for canvas in self.history_canvases:
            canvas.yview_moveto(0)

    def set_turn(self, turn: TurnStarted) -> bool:
        if turn.player not in self.players or self.finished:
            return False
        self.stop()
        if turn.round_number not in self.rounds:
            self.add_round(turn.round_number)
        self.current_round = turn.round_number
        self.current_player = turn.player
        self.submission_pending = False
        self.feedback.config(text="")
        self.turn_label.config(text="Turn: " + self.player_names[turn.player])
        self.deadline = time.monotonic() + turn.timeout / 1000
        if turn.player == self.me and turn.timeout > 0:
            entry = self.rounds[self.current_round].entries[0]
            entry.config(state=tk.NORMAL)
            entry.focus_set()
        self.update_countdown()
        return True

    def update_countdown(self):
        self.countdown_id = None
        remaining = max(0, math.ceil((self.deadline - time.monotonic()) * 1000))
        timer = self.player1_timer if self.current_player == self.me else self.player2_timer
        timer.config(text=format_time(remaining))
        if remaining > 0:
            self.countdown_id = self.after(25, self.update_countdown)
        else:
            self.disable_input()
            self.turn_label.config(text="Time up")

    def submit_play(self, _event: tk.Event | None = None):
        if self.current_player != self.me or self.submission_pending or self.finished:
            return
        if time.monotonic() >= self.deadline:
            self.disable_input()
            self.feedback.config(text="Time up")
            return
        number = self.rounds[self.current_round].entries[0].get()
        if len(number) != 6 or not number.isascii() or not number.isdigit():
            self.feedback.config(text="Press your yubi key")
            return
        if self.on_play(number):
            self.submission_pending = True
            self.disable_input()
            self.feedback.config(text="")
            self.rounds[self.current_round].labels[0].config(text=f"Round {self.current_round} submitted :)")

    def reject_play(self, reason: str):
        self.feedback.config(text=reason)
        if self.submission_pending and self.current_player == self.me and time.monotonic() < self.deadline:
            self.submission_pending = False
            self.rounds[self.current_round].entries[0].config(state=tk.NORMAL)

    def update_scores(self, score1: int, score2: int):
        scores = (score1, score2)
        self.player1_score.config(text=f"Score: {scores[self.local_index]}")
        self.player2_score.config(text=f"Score: {scores[1 - self.local_index]}")

    def show_play(self, play: PlaySubmitted) -> bool:
        if play.player not in self.players or play.round_number not in self.rounds:
            return False
        column = 0 if play.player == self.me else 1
        row = self.rounds[play.round_number]
        entry = row.entries[column]
        entry.config(state=tk.NORMAL)
        entry.delete(0, tk.END)
        entry.insert(0, play.number)
        entry.config(state=tk.DISABLED)
        row.labels[column].config(text=f"Round {play.round_number} submitted :)")
        return True

    def show_round_result(self, result: RoundResult) -> bool:
        if result.round_number not in self.rounds or (result.winner and result.winner not in self.players):
            return False
        if result.reason == "timeout":
            timer = self.player1_timer if self.current_player == self.me else self.player2_timer
            timer.config(text=format_time(0))
        self.stop()
        row = self.rounds[result.round_number]
        numbers = (result.number1, result.number2)
        display_players = (self.me, self.players[1 - self.local_index])
        for index, entry in enumerate(row.entries):
            number = numbers[self.local_index if index == 0 else 1 - self.local_index]
            entry.config(state=tk.NORMAL, validate="none")
            entry.delete(0, tk.END)
            entry.insert(0, number or "No play")
            entry.config(
                state=tk.DISABLED,
                disabledforeground="green" if display_players[index] == result.winner else "black",
            )
            won = display_players[index] == result.winner
            text = "Win" if won else "Loss" if result.winner else "Draw"
            if result.reason == "timeout" and not won:
                text = "Timeout"
            row.labels[index].config(
                text=f"Round {result.round_number} - {text}", fg="green" if won else "black",
            )
        self.update_scores(result.score1, result.score2)
        return True

    def show_match_result(self, result: MatchResult) -> bool:
        if result.winner not in self.players:
            return False
        self.stop()
        self.finished = True
        self.update_scores(result.score1, result.score2)
        # self.turn_label.config(text=result.winner + " wins!", fg="green")
        if result.winner == self.me:
            self.turn_label.config(text="You win!", fg="green")
        else:
            self.turn_label.config(text=f"{self.player_names[result.winner]} wins!", fg="red")
        self.feedback.config(text="")
        self.return_button.pack()
        return True
