using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using System.Linq;
using System.IO;
using Fleck;
using Mono.Data.Sqlite;

namespace YubiDuel.Server
{
    internal static class Program
    {
        private static readonly Dictionary<string, Match> PlayerMatches = new Dictionary<string, Match>();
        private static readonly Dictionary<Match, Timer> MatchTimers = new Dictionary<Match, Timer>();
        private static readonly Dictionary<IWebSocketConnection, string> Players = new Dictionary<IWebSocketConnection, string>();
        private static readonly object MatchLock = new object();
        private static readonly Dictionary<IWebSocketConnection, PlayerAccount> AuthenticatedPlayers =
            new Dictionary<IWebSocketConnection, PlayerAccount>();
        private static AccountStore Accounts;

        private static void Main()
        {
            try
            {
                string databasePath = Environment.GetEnvironmentVariable("YUBIDUEL_DB_PATH")
                    ?? Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "..", "accounts.sqlite3"));
                Accounts = new AccountStore(databasePath);
                using (var server = new WebSocketServer("ws://127.0.0.1:8080"))
                {
                    server.Start(socket =>
                    {
                        socket.OnOpen = () => Console.WriteLine("WebSocket connected");
                        socket.OnClose = () => Disconnect(socket);
                        socket.OnError = error =>
                        {
                            Console.Error.WriteLine("WebSocket error: " + error);
                            Disconnect(socket);
                        };
                        socket.OnMessage = message =>
                        {
                            lock (MatchLock)
                                HandleMessage(socket, message);
                        };
                        socket.OnBinary = message => ObserveSend(socket.Send(message));
                    });

                    Console.WriteLine("Listening on ws://127.0.0.1:8080/");
                    Thread.Sleep(Timeout.Infinite);
                }
            }
            catch (Exception exception)
            {
                Console.Error.WriteLine(exception);
                Environment.ExitCode = 1;
            }
        }

        private static void HandleMessage(IWebSocketConnection socket, string text)
        {
            var msg = Message.TryParse(text);
            if (msg == null)
            {
                ObserveSend(socket.Send("ERROR|Invalid format. Use: queue|playerid"));
                return;
            }

            if (msg.Type == "register" || msg.Type == "auth")
            {
                try
                {
                    HandleAuthentication(socket, msg);
                }
                catch (SqliteException error)
                {
                    Console.Error.WriteLine("Account database operation failed: " + error.ErrorCode);
                    ObserveSend(socket.Send("ERROR|Account storage is unavailable"));
                }
                return;
            }
            if (!AuthenticatedPlayers.ContainsKey(socket))
            {
                ObserveSend(socket.Send("ERROR|Authenticate before queueing or playing"));
                return;
            }
            switch (msg.Type)
            {
                case "queue":
                    HandleQueue(socket);
                    break;
                case "cancel":
                    CancelMatch(socket, "Player cancelled");
                    break;
                case "play":
                    HandlePlay(socket, msg);
                    break;
                default:
                    ObserveSend(socket.Send("ERROR|Unknown command: " + msg.Type));
                    break;
            }
        }

        private static void HandleAuthentication(IWebSocketConnection socket, Message message)
        {
            if (AuthenticatedPlayers.ContainsKey(socket))
            {
                ObserveSend(socket.Send("ERROR|Already authenticated"));
                return;
            }
            object requestedName;
            string displayName = message.Type == "register" ? message.PlayerId
                : message.Data.TryGetValue("name", out requestedName) ? requestedName as string : null;
            if (string.IsNullOrWhiteSpace(displayName) || displayName.Length > 40
                || displayName.Any(c => c == '|' || char.IsControl(c)))
            {
                ObserveSend(socket.Send("ERROR|Display name must be 1-40 characters without control characters or '|'"));
                return;
            }
            PlayerAccount player;
            string token = "";
            if (message.Type == "register")
                player = Accounts.Register(displayName, out token);
            else
                player = Accounts.Authenticate(message.PlayerId, displayName);
            if (player == null)
            {
                ObserveSend(socket.Send("ERROR|Saved login is invalid or revoked. Clear it explicitly to create a new guest."));
                return;
            }
            AuthenticatedPlayers[socket] = player;
            ObserveSend(socket.Send("AUTHENTICATED|" + player.Id + "|name=" + player.DisplayName + "|token=" + token));
        }

        private static void HandleQueue(IWebSocketConnection socket)
        {
            string playerId = AuthenticatedPlayers[socket].Id;
            if (PlayerMatches.ContainsKey(playerId) || Players.ContainsKey(socket))
            {
                ObserveSend(socket.Send("ERROR|Player already in a match"));
                return;
            }

            var match = PlayerMatches.Values.FirstOrDefault(m => m.Status == MatchStatus.Pending)
                ?? new Match();

            match.AddPlayer(playerId);
            PlayerMatches[playerId] = match;
            Players[socket] = playerId;

            if (match.Status == MatchStatus.Pending)
            {
                ObserveSend(socket.Send("MATCH_CREATED|" + match.Id + "|waiting for opponent"));
                Console.WriteLine("Match created for player: " + playerId);
            }
            else
            {
                string player1 = match.Players[0], player2 = match.Players[1];
                var names = Players.Where(p => match.Players.Contains(p.Value))
                    .ToDictionary(p => p.Value, p => AuthenticatedPlayers[p.Key].DisplayName);
                Broadcast(match, "MATCH_STARTED|" + match.Id
                    + "|player1=" + player1 + "|name1=" + names[player1]
                    + "|player2=" + player2 + "|name2=" + names[player2]);
                
                Console.WriteLine("Match started: " + string.Join(" vs ", match.Players));

                Schedule(match, 1000, () =>
                {
                    match.DecideFirstTurn();
                    Broadcast(match, "FIRST_TURN|" + match.Id + "|" + match.Players[match.CurrentTurn]);
                    AnnounceTurn(match);
                });
            }
        }

        private static void HandlePlay(IWebSocketConnection socket, Message message)
        {
            string playerId;
            if (!Players.TryGetValue(socket, out playerId))
            {
                ObserveSend(socket.Send("ERROR|Not in a match"));
                return;
            }
            var match = PlayerMatches[playerId];
            if (match.Status == MatchStatus.Started && match.RemainingTurnMilliseconds == 0)
            {
                ExpireTurn(match);
                ObserveSend(socket.Send("ERROR|Turn has expired"));
                return;
            }
            object number;
            if (!message.Data.TryGetValue("number", out number) || !(number is string))
            {
                ObserveSend(socket.Send("ERROR|Number required"));
                return;
            }
            int roundIndex = match.CurrentRound;
            string error;
            if (!match.TryAddPlay(playerId, (string)number, out error))
            {
                ObserveSend(socket.Send("ERROR|" + error));
                return;
            }
            Broadcast(match, "PLAY_SUBMITTED|" + match.Id + "|player=" + playerId
                + "|round=" + (roundIndex + 1) + "|number=" + (string)number);
            PublishProgress(match, roundIndex);
        }

        private static void PublishProgress(Match match, int roundIndex)
        {
            var round = match.Rounds[roundIndex];
            if (round.IsComplete)
                Broadcast(match, "ROUND_RESULT|" + match.Id + "|round=" + (roundIndex + 1)
                    + "|winner=" + (round.Winner ?? "") + "|reason=" + round.Reason
                    + "|number1=" + (round.Player1 == null ? "" : round.Player1.Number)
                    + "|number2=" + (round.Player2 == null ? "" : round.Player2.Number)
                    + "|score1=" + match.Player1Score + "|score2=" + match.Player2Score);
            if (match.Status == MatchStatus.Finished)
            {
                Broadcast(match, "MATCH_RESULT|" + match.Id + "|winner=" + match.Winner
                    + "|score1=" + match.Player1Score + "|score2=" + match.Player2Score);
                RemoveMatch(match);
            }
            else
                AnnounceTurn(match);
        }

        private static void AnnounceTurn(Match match)
        {
            Broadcast(match, "TURN_STARTED|" + match.Id + "|player=" + match.Players[match.CurrentTurn]
                + "|round=" + (match.CurrentRound + 1) + "|timeout=" + match.RemainingTurnMilliseconds);
            Schedule(match, Math.Max(1, match.RemainingTurnMilliseconds), () => ExpireTurn(match));
        }

        private static void ExpireTurn(Match match)
        {
            int roundIndex = match.CurrentRound;
            if (match.TryExpireTurn())
                PublishProgress(match, roundIndex);
            else if (match.Status == MatchStatus.Started)
                Schedule(match, Math.Max(1, match.RemainingTurnMilliseconds), () => ExpireTurn(match));
        }

        private static void Schedule(Match match, int delay, Action action)
        {
            Timer previous;
            if (MatchTimers.TryGetValue(match, out previous))
                previous.Dispose();
            Timer timer = null;
            timer = new Timer(_ =>
            {
                lock (MatchLock)
                {
                    Timer current;
                    if (!MatchTimers.TryGetValue(match, out current) || current != timer)
                        return;
                    MatchTimers.Remove(match);
                    timer.Dispose();
                    action();
                }
            }, null, delay, Timeout.Infinite);
            MatchTimers[match] = timer;
        }

        private static void Broadcast(Match match, string message)
        {
            foreach (var player in Players.Where(p => match.Players.Contains(p.Value)).ToList())
                ObserveSend(player.Key.Send(message));
        }

        private static void RemoveMatch(Match match)
        {
            Timer timer;
            if (MatchTimers.TryGetValue(match, out timer))
            {
                MatchTimers.Remove(match);
                timer.Dispose();
            }
            foreach (var player in Players.Where(p => match.Players.Contains(p.Value)).ToList())
            {
                Players.Remove(player.Key);
                PlayerMatches.Remove(player.Value);
            }
        }

        private static void Disconnect(IWebSocketConnection socket)
        {
            lock (MatchLock)
            {
                CancelMatch(socket, "Player disconnected", false);
                AuthenticatedPlayers.Remove(socket);
            }
            Console.WriteLine("WebSocket disconnected");
        }

        private static void CancelMatch(IWebSocketConnection socket, string reason, bool notifySender = true)
        {
            string playerId;
            if (!Players.TryGetValue(socket, out playerId))
            {
                if (notifySender)
                    ObserveSend(socket.Send("ERROR|Not in a match"));
                return;
            }

            var match = PlayerMatches[playerId];
            var participants = Players.Where(p => match.Players.Contains(p.Value)).ToList();
            RemoveMatch(match);

            foreach (var player in participants)
            {
                if (player.Key.IsAvailable && (notifySender || player.Key != socket))
                    ObserveSend(player.Key.Send("MATCH_CANCELLED|" + match.Id + "|" + reason));
            }
        }

        private static void ObserveSend(Task send)
        {
            send.ContinueWith(
                task => Console.Error.WriteLine("Send failed: " + task.Exception),
                TaskContinuationOptions.OnlyOnFaulted);
        }
    }
}
