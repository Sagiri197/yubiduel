import tkinter as tk
from typing import Callable


class QueueScreen(tk.Frame):
    def __init__(
        self, parent: tk.Misc, player_name: str, server: str, on_queue: Callable[[], None],
    ):
        super().__init__(parent)
        tk.Label(self, text="Yubi duelos ranked").pack()

        connection_frame = tk.LabelFrame(self, text="Connection")
        connection_frame.pack(fill=tk.X)
        connection_frame.columnconfigure(1, weight=1)

        tk.Label(connection_frame, text="Player").grid(row=0, column=0, sticky=tk.W)
        self.name_entry = tk.Entry(connection_frame)
        self.name_entry.insert(0, player_name)
        self.name_entry.grid(row=0, column=1, sticky=tk.EW)

        tk.Label(connection_frame, text="Server").grid(row=1, column=0, sticky=tk.W)
        self.server_entry = tk.Entry(connection_frame)
        self.server_entry.insert(0, server)
        self.server_entry.grid(row=1, column=1, sticky=tk.EW)

        self.queue_button = tk.Button(self, text="Queue for Match", command=on_queue)
        self.queue_button.pack()
        self.queue_status = tk.Label(self, text="Not in queue")
        self.queue_status.pack()

    def set_busy(self, busy: bool):
        state = tk.DISABLED if busy else tk.NORMAL
        for widget in (self.name_entry, self.server_entry, self.queue_button):
            widget.config(state=state)
