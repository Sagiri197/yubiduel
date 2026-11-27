import random
import tkinter as tk
from queue import Empty, SimpleQueue
from urllib.parse import urlsplit

from presentation.match_screen import MatchScreen
from protocol import (
    FirstTurn, MatchCreated, MatchStarted, MatchCancelled, ErrorMessage,
    TurnStarted, RoundResult, MatchResult, PlaySubmitted, Authenticated,
)
from presentation.queue_screen import QueueScreen
from websocket_client import MatchClient

class UI:
    def __init__(self, root: tk.Tk, player_name: str, server: str = "ws://localhost:8080"):
        self.root = root
        self.match_client: MatchClient | None = None
        self.current_match_id: str | None = None
        self.events = SimpleQueue()
        self.build_ui(player_name, server)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.poll_id = self.root.after(50, self.process_events)

    def build_ui(self, player_name: str, server: str):
        self.root.title("YubiDuel")
        self.root.geometry("400x300")

        footer = tk.Frame(self.root)
        footer.pack(side=tk.BOTTOM, fill=tk.X)
        
        self.server_status = tk.Label(footer, text="Server: unknown", anchor=tk.E)
        self.server_status.pack(side=tk.RIGHT)
        
        self.status_bar = tk.Label(footer, text="Ready", anchor=tk.W)
        self.status_bar.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        self.queue_screen = QueueScreen(self.root, player_name, server, self.queue_for_match)
        self.match_screen = MatchScreen(self.root, player_name, self.send_play, self.return_to_queue)
        
        self.show_screen(self.queue_screen)

    def show_screen(self, screen: tk.Frame):
        self.queue_screen.pack_forget()
        self.match_screen.pack_forget()
        screen.pack(fill=tk.BOTH, expand=True)

    def queue_for_match(self):
        if str(self.queue_screen.queue_button["state"]) == tk.DISABLED:
            return

        player_name = self.queue_screen.name_entry.get().strip()
        server = self.queue_screen.server_entry.get().strip()
        if not player_name or len(player_name) > 40 or "|" in player_name or any(ord(c) < 32 or ord(c) == 127 for c in player_name):
            self.status_bar.config(text="Enter a name of 1-40 characters without '|' or control characters.")
            return
        try:
            address = urlsplit(server)
            valid_server = address.scheme in ("ws", "wss") and address.hostname and address.port != 0
        except ValueError:
            valid_server = False
        if not valid_server:
            self.status_bar.config(text="Enter a valid ws:// or wss:// server URL.")
            return

        if self.match_client:
            self.match_client.disconnect()
        connection = MatchClient(player_name, server)
        self.match_client = connection

        def receive(message):
            self.events.put((connection, message))

        connection.on_match_created = receive
        connection.on_authenticated = receive
        connection.on_match_started = receive
        connection.on_match_cancelled = receive
        connection.on_error = receive
        connection.on_disconnected = lambda: receive(None)
        connection.on_first_turn = receive
        connection.on_turn_started = receive
        connection.on_play_submitted = receive
        connection.on_round_result = receive
        connection.on_match_result = receive
        
        self.queue_screen.set_busy(True)
        self.queue_screen.queue_status.config(text="Signing in...")
        self.status_bar.config(text="Connecting to " + server)
        self.server_status.config(text="Server: connecting", fg="blue")
        connection.connect_and_queue()

    def process_events(self):
        while True:
            try:
                connection, message = self.events.get_nowait()
            except Empty:
                break
            if connection is self.match_client:
                self.handle_message(message)
        connection = self.match_client
        if connection and connection.ws and connection.ws.connected:
            self.server_status.config(text="Server: connected", fg="green")
        self.poll_id = self.root.after(50, self.process_events)

    def handle_message(self, message):
        if isinstance(message, Authenticated):
            self.status_bar.config(text="Signed in as " + message.name)
        elif isinstance(message, MatchCreated):
            self.current_match_id = message.match_id
            self.queue_screen.queue_status.config(text="Waiting for an opponent", fg="blue")
            self.status_bar.config(text="Match " + message.match_id)
        elif isinstance(message, MatchStarted):
            if self.match_client is None or self.match_client.player_id not in message.players:
                self.status_bar.config(text="Error: match does not contain your authenticated player")
                return
            self.current_match_id = message.match_id
            self.match_screen.me = self.match_client.player_id
            self.match_screen.set_match(message.match_id, message.players, message.names)
            self.show_screen(self.match_screen)
            self.status_bar.config(text="Match " + message.match_id)
        elif isinstance(message, MatchCancelled):
            self.current_match_id = None
            self.match_screen.stop()
            self.queue_screen.set_busy(False)
            self.queue_screen.queue_status.config(text="Match cancelled", fg="red")
            self.status_bar.config(text=message.reason)
            self.show_screen(self.queue_screen)
        elif isinstance(message, FirstTurn):
            if message.match_id != self.current_match_id:
                self.status_bar.config(text="Error: first turn for an unknown match", fg="red")
            elif self.match_screen.set_first_turn(message.first_player):
                self.status_bar.config(text="First turn: " + self.match_screen.player_names[message.first_player])
            else:
                self.status_bar.config(text="Error: unknown first player " + message.first_player)
        elif isinstance(message, (TurnStarted, PlaySubmitted, RoundResult, MatchResult)):
            if message.match_id != self.current_match_id:
                self.status_bar.config(text="Error: event for an unknown match")
                return
            if isinstance(message, PlaySubmitted):
                if not self.match_screen.show_play(message):
                    self.status_bar.config(text="Error: invalid submitted play")
            elif isinstance(message, TurnStarted):
                if not self.match_screen.set_turn(message):
                    self.status_bar.config(text="Error: invalid turn")
                else:
                    self.status_bar.config(text=f"Round {message.round_number}: {self.match_screen.player_names[message.player]}'s turn")
            elif isinstance(message, RoundResult):
                if not self.match_screen.show_round_result(message):
                    self.status_bar.config(text="Error: invalid round result")
                else:
                    self.status_bar.config(text="Round complete")
            elif self.match_screen.show_match_result(message):
                self.current_match_id = None
                self.queue_screen.set_busy(False)
                self.status_bar.config(text=self.match_screen.player_names[message.winner] + " wins the match")
            else:
                self.status_bar.config(text="Error: invalid match result")
        elif isinstance(message, ErrorMessage):
            self.status_bar.config(text="Error: " + message.reason)
            if self.current_match_id is not None:
                self.match_screen.reject_play(message.reason)
            if self.current_match_id is None:
                self.queue_screen.set_busy(False)
                self.queue_screen.queue_status.config(text="Not in queue")
        elif message is None:
            self.server_status.config(text="Server: disconnected", fg="red")
            self.current_match_id = None
            self.match_screen.stop()
            self.queue_screen.set_busy(False)
            self.queue_screen.queue_status.config(text="Disconnected")
            self.show_screen(self.queue_screen)

    def send_play(self, number: str) -> bool:
        if self.match_client is None or self.current_match_id is None:
            self.status_bar.config(text="Error: no active match")
            return False
        return self.match_client.send_play(number)

    def return_to_queue(self):
        self.match_screen.stop()
        self.show_screen(self.queue_screen)
        self.queue_screen.queue_status.config(text="Not in queue")

    def close(self):
        self.root.after_cancel(self.poll_id)
        self.match_screen.stop()
        if self.match_client:
            self.match_client.disconnect()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    ui = UI(root, "Player " + str(random.randint(1, 100)))
    root.mainloop()