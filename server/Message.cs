using System;
using System.Collections.Generic;

namespace YubiDuel.Server
{
    public class Message
    {
        public string Type { get; set; }
        public string PlayerId { get; set; }
        public Dictionary<string, object> Data { get; set; }

        public static Message TryParse(string json)
        {
            try
            {
                var msg = new Message();
                var parts = json.Split(new[] { '|' }, StringSplitOptions.None);
                
                if (parts.Length < 2)
                    return null;

                msg.Type = parts[0].Trim().ToLower();
                msg.PlayerId = parts[1].Trim();
                msg.Data = new Dictionary<string, object>();

                for (int i = 2; i < parts.Length; i++)
                {
                    var kv = parts[i].Split(new[] { '=' }, 2, StringSplitOptions.None);
                    if (kv.Length == 2)
                        msg.Data[kv[0].Trim()] = kv[1];
                }

                return msg;
            }
            catch
            {
                return null;
            }
        }
    }
}
