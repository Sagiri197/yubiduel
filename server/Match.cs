using System;
using System.Collections.Generic;
using System.Diagnostics;

namespace YubiDuel.Server
{
    public enum MatchStatus
    {
        Pending,
        Deciding,
        Started,
        Finished
    }

    public class Play
    {
        public string Player { get; private set; }
        public DateTime Timestamp { get; private set; }
        public string Number { get; private set; }

        public Play(string player, string number)
        {
            Player = player;
            Number = number;
            Timestamp = DateTime.UtcNow;
        }
    }

    public class Round
    {
        public Play Player1 { get; internal set; }
        public Play Player2 { get; internal set; }
        public string Winner { get; internal set; }
        public string Reason { get; internal set; }
        public bool IsComplete { get; internal set; }
    }

    public class Match
    {
        public const int TurnTimeoutMilliseconds = 5000;
        private readonly Stopwatch clock = Stopwatch.StartNew();
        private long turnDeadline;
        private int roundStarter;

        public string Id { get; private set; } = Guid.NewGuid().ToString("N");
        public List<string> Players { get; private set; } = new List<string>();
        public int MaxPlayers { get; private set; } = 2;
        public MatchStatus Status { get; private set; } = MatchStatus.Pending;
        public int CurrentTurn { get; private set; }
        public List<Round> Rounds { get; private set; } = new List<Round>();
        public int CurrentRound { get; private set; }
        public int Player1Score { get; private set; }
        public int Player2Score { get; private set; }
        public string Winner { get; private set; }

        public int RemainingTurnMilliseconds
        {
            get { return (int)Math.Max(0, turnDeadline - clock.ElapsedMilliseconds); }
        }

        public bool DecideFirstTurn()
        {
            if (Status != MatchStatus.Deciding)
                throw new InvalidOperationException("Match is not deciding the first turn");
            
            roundStarter = new Random().Next(0, 2);
            Status = MatchStatus.Started;
            StartRound();
            return CurrentTurn == 0;
        }

        public void AddPlayer(string player)
        {
            if (Status != MatchStatus.Pending || Players.Count >= MaxPlayers)
                throw new InvalidOperationException("Match is full");
            
            Players.Add(player);

            if (Players.Count == MaxPlayers)
                Status = MatchStatus.Deciding;
        }

        public bool TryAddPlay(string player, string number, out string error)
        {
            error = null;
            if (Status != MatchStatus.Started)
                error = "Match is not accepting plays";
            else if (Players[CurrentTurn] != player)
                error = "Not your turn";
            else if (RemainingTurnMilliseconds == 0)
                error = "Turn has expired";
            else if (number == null || number.Length != 6)
                error = "Number must contain exactly six digits";
            else
            {
                foreach (char digit in number)
                    if (digit < '0' || digit > '9')
                    {
                        error = "Number must contain exactly six digits";
                        break;
                    }
            }
            if (error != null)
                return false;

            var round = Rounds[CurrentRound];
            var play = new Play(player, number);
            if (CurrentTurn == 0)
                round.Player1 = play;
            else
                round.Player2 = play;

            if (round.Player1 != null && round.Player2 != null)
            {
                int comparison = string.CompareOrdinal(round.Player1.Number, round.Player2.Number);
                CompleteRound(comparison == 0 ? null : Players[comparison > 0 ? 0 : 1], "numbers");
            }
            else
            {
                CurrentTurn = 1 - CurrentTurn;
                turnDeadline = clock.ElapsedMilliseconds + TurnTimeoutMilliseconds;
            }
            return true;
        }

        public bool TryExpireTurn()
        {
            if (Status != MatchStatus.Started || RemainingTurnMilliseconds > 0)
                return false;
            CompleteRound(Players[1 - CurrentTurn], "timeout");
            return true;
        }

        private void StartRound()
        {
            Rounds.Add(new Round());
            CurrentRound = Rounds.Count - 1;
            CurrentTurn = roundStarter;
            turnDeadline = clock.ElapsedMilliseconds + TurnTimeoutMilliseconds;
        }

        private void CompleteRound(string winner, string reason)
        {
            var round = Rounds[CurrentRound];
            round.Winner = winner;
            round.Reason = reason;
            round.IsComplete = true;
            if (winner == Players[0])
                Player1Score++;
            else if (winner == Players[1])
                Player2Score++;

            if (Player1Score == 2 || Player2Score == 2)
            {
                Winner = winner;
                Status = MatchStatus.Finished;
            }
            else
            {
                roundStarter = 1 - roundStarter;
                StartRound();
            }
        }
    }
}
