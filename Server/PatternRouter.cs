using System.Text.Json;
using SPTarkov.DI.Annotations;
using SPTarkov.Server.Core.DI;
using SPTarkov.Server.Core.Extensions;
using SPTarkov.Server.Core.Models.Common;
using SPTarkov.Server.Core.Models.Eft.Common.Tables;
using SPTarkov.Server.Core.Servers;
using SPTarkov.Server.Core.Services.Ragfair;
using SPTarkov.Server.Core.Utils;
using Path = System.IO.Path;

namespace Hawks.CaseHardened;

public record Lookup : SPTarkov.Server.Core.Models.Utils.IRequestData
{
    public string Id { get; set; } = "";
    public string Template { get; set; } = "";
}

[Injectable]
public sealed class PatternRouter(JsonUtil json, Patterns patterns)
    : StaticRouter(
        json,
        [
            new RouteAction<Lookup>(
                "/hawks/case-hardened/seeds",
                (url, req, session, output, token) =>
                    new ValueTask<string>(JsonSerializer.Serialize(patterns.Resolve(req, session)))
            ),
            new RouteAction<Lookup>(
                "/hawks/case-hardened/seed-snapshot",
                (url, req, session, output, token) =>
                    new ValueTask<string>(JsonSerializer.Serialize(patterns.Resolve(null, session)))
            ),
        ]
    ) { }

[Injectable(InjectionType.Singleton)]
public sealed class Patterns(SaveServer saves, RagfairOfferService market)
{
    const string Field = "HawksCaseHardenedSeed";
    readonly object gate = new();
    readonly string path = Path.Combine(
        AppContext.BaseDirectory,
        "user",
        "mod-data",
        "hawks-case-hardened",
        "patterns.json"
    );
    Dictionary<string, int>? exceptions;
    static readonly HashSet<string> Supported = Catalog.Variants.Values.ToHashSet();

    internal static int FromId(string id)
    {
        uint hash = 2166136261;
        foreach (char c in id)
            hash = unchecked((hash ^ c) * 16777619);
        return (int)(hash % 1000);
    }

    public Dictionary<string, int> Resolve(Lookup? request, MongoId session)
    {
        var result = new Dictionary<string, int>();
        if (
            request != null
            && (
                !Supported.Contains(request.Template)
                || request.Id.Length != 24
                || !request.Id.All(Uri.IsHexDigit)
            )
        )
            return result;
        lock (gate)
        {
            exceptions ??= File.Exists(path)
                ? JsonSerializer.Deserialize<Dictionary<string, int>>(File.ReadAllText(path))!
                : new();
            bool changed = false;
            void Visit(Item item)
            {
                if (!Supported.Contains(item.Template.ToString()))
                    return;
                string id = item.Id.ToString();
                int derived = FromId(id);
                var upd = item.Upd ??= new Upd();
                var ext = upd.ExtensionData ??= new();
                int seed = exceptions.GetValueOrDefault(id, derived);
                if (
                    ext.TryGetValue(Field, out var raw)
                    && int.TryParse(raw?.ToString(), out var stored)
                    && stored is >= 0 and < 1000
                )
                    seed = stored;
                ext[Field] = seed;
                if (seed != derived && (!exceptions.TryGetValue(id, out var old) || old != seed))
                {
                    exceptions[id] = seed;
                    changed = true;
                }
                if (seed == derived && exceptions.Remove(id))
                    changed = true;
                if (request != null || seed != derived)
                    result[id] = seed;
            }
            // Inspect the requesting player's inventory and public offers only on a cache miss.
            if (saves.ProfileExists(session))
                foreach (
                    var item in saves.GetProfile(session).CharacterData?.PmcData?.Inventory?.Items
                        ?? []
                )
                    Visit(item);
            foreach (var offer in market.GetOffers())
                if (
                    offer.Items?.Any(i => Supported.Contains(i.Template.ToString())) == true
                    && !offer.IsTraderOffer()
                )
                    foreach (var item in offer.Items)
                        Visit(item);
            if (request != null)
                result.TryAdd(
                    request.Id,
                    exceptions.GetValueOrDefault(request.Id, FromId(request.Id))
                );
            else
                foreach (var saved in exceptions)
                    result.TryAdd(saved.Key, saved.Value);
            if (changed)
            {
                Directory.CreateDirectory(Path.GetDirectoryName(path)!);
                File.WriteAllText(path + ".tmp", JsonSerializer.Serialize(exceptions));
                File.Move(path + ".tmp", path, true);
            }
        }
        return result;
    }
}
