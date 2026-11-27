using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using Mono.Data.Sqlite;

namespace YubiDuel.Server
{
    public sealed class PlayerAccount
    {
        public string Id { get; private set; }
        public string DisplayName { get; private set; }

        public PlayerAccount(string id, string displayName)
        {
            Id = id;
            DisplayName = displayName;
        }
    }

    public sealed class AccountStore
    {
        private readonly string connectionString;

        public AccountStore(string path)
        {
            path = Path.GetFullPath(path);
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            connectionString = new SqliteConnectionStringBuilder { DataSource = path, Version = 3 }.ToString();
            using (var connection = Open())
            using (var command = connection.CreateCommand())
            {
                command.CommandText = @"
                    CREATE TABLE IF NOT EXISTS players (
                        id TEXT PRIMARY KEY,
                        display_name TEXT NOT NULL,
                        created_at INTEGER NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS sessions (
                        token_hash TEXT PRIMARY KEY,
                        player_id TEXT NOT NULL REFERENCES players(id)
                    );";
                command.ExecuteNonQuery();
                command.CommandText = "PRAGMA table_info(sessions)";
                bool hasExpiry = false;
                using (var reader = command.ExecuteReader())
                    while (reader.Read())
                        if (reader.GetString(1) == "expires_at")
                            hasExpiry = true;
                if (hasExpiry)
                {
                    using (var transaction = connection.BeginTransaction())
                    {
                        command.Transaction = transaction;
                        command.CommandText = @"
                            CREATE TABLE sessions_without_expiry (
                                token_hash TEXT PRIMARY KEY,
                                player_id TEXT NOT NULL REFERENCES players(id)
                            );
                            INSERT INTO sessions_without_expiry (token_hash, player_id)
                                SELECT token_hash, player_id FROM sessions;
                            DROP TABLE sessions;
                            ALTER TABLE sessions_without_expiry RENAME TO sessions;";
                        command.ExecuteNonQuery();
                        transaction.Commit();
                    }
                }
            }
        }

        public PlayerAccount Register(string displayName, out string token)
        {
            var bytes = new byte[32];
            using (var random = RandomNumberGenerator.Create())
                random.GetBytes(bytes);
            token = Hex(bytes);
            var player = new PlayerAccount(Guid.NewGuid().ToString("N"), displayName);
            long now = Now();
            using (var connection = Open())
            using (var transaction = connection.BeginTransaction())
            using (var command = connection.CreateCommand())
            {
                command.Transaction = transaction;
                command.CommandText = "INSERT INTO players (id, display_name, created_at) VALUES (@id, @name, @now)";
                command.Parameters.AddWithValue("@id", player.Id);
                command.Parameters.AddWithValue("@name", displayName);
                command.Parameters.AddWithValue("@now", now);
                command.ExecuteNonQuery();
                command.CommandText = "INSERT INTO sessions (token_hash, player_id) VALUES (@hash, @id)";
                command.Parameters.AddWithValue("@hash", Hash(token));
                command.ExecuteNonQuery();
                transaction.Commit();
            }
            return player;
        }

        public PlayerAccount Authenticate(string token, string displayName)
        {
            if (token == null || token.Length != 64)
                return null;
            foreach (char character in token)
                if (!((character >= '0' && character <= '9') || (character >= 'a' && character <= 'f')))
                    return null;
            using (var connection = Open())
            using (var transaction = connection.BeginTransaction())
            using (var command = connection.CreateCommand())
            {
                command.Transaction = transaction;
                command.CommandText = "SELECT player_id FROM sessions WHERE token_hash = @hash";
                command.Parameters.AddWithValue("@hash", Hash(token));
                var playerId = command.ExecuteScalar() as string;
                if (playerId == null)
                    return null;
                command.CommandText = "UPDATE players SET display_name = @name WHERE id = @id";
                command.Parameters.AddWithValue("@name", displayName);
                command.Parameters.AddWithValue("@id", playerId);
                command.ExecuteNonQuery();
                transaction.Commit();
                return new PlayerAccount(playerId, displayName);
            }
        }

        private SqliteConnection Open()
        {
            var connection = new SqliteConnection(connectionString);
            try
            {
                connection.Open();
                using (var command = connection.CreateCommand())
                {
                    command.CommandText = "PRAGMA foreign_keys = ON";
                    command.ExecuteNonQuery();
                }
                return connection;
            }
            catch (SqliteException)
            {
                connection.Dispose();
                throw;
            }
        }

        private static long Now()
        {
            return (long)(DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds;
        }

        private static string Hash(string token)
        {
            using (var sha = SHA256.Create())
                return Hex(sha.ComputeHash(Encoding.ASCII.GetBytes(token)));
        }

        private static string Hex(byte[] bytes)
        {
            return BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant();
        }
    }
}
