// Prints BattleTags, account levels, and party values for every player.
// The replay itself only stores display names; the full BattleTag lives in
// the replay.server.battlelobby stream, which this helper reads via the
// maintained Heroes.StormReplayParser library.
using System.Text.Json;
using Heroes.StormReplayParser;
using Heroes.StormReplayParser.Player;

if (args.Length < 1)
{
    Console.Error.WriteLine("usage: hotspy-tags <replay.StormReplay>");
    return 1;
}

StormReplayResult result;
try
{
    result = StormReplay.Parse(args[0]);
}
catch (Exception error)
{
    Console.Error.WriteLine(error.Message);
    return 1;
}

StormReplay? replay = result.Replay;
if (replay is null)
{
    Console.Error.WriteLine("parse produced no replay");
    return 1;
}

var players = new List<object>();
foreach (StormPlayer? player in replay.StormPlayersWithObservers)
{
    if (player is null)
        continue;
    players.Add(new
    {
        name = player.Name,
        battle_tag = player.BattleTagName,
        account_level = player.AccountLevel,
        party_value = player.PartyValue?.ToString(),
        team = player.Team.ToString(),
        hero = player.PlayerHero?.HeroName,
        hero_level = player.PlayerHero?.HeroLevel,
        owner = player.IsReplayOwner,
    });
}

Console.WriteLine(JsonSerializer.Serialize(new
{
    file = Path.GetFileName(args[0]),
    players,
}));
return 0;