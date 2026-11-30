using HarmonyLib;
using SPTarkov.Server.Core.Models.Common;
using SPTarkov.Server.Core.Models.Eft.Ragfair;
using SPTarkov.Server.Core.Models.Enums;
using SPTarkov.Server.Core.Utils;

namespace Hawks.CaseHardened;

internal static class OfferInstances
{
    private static readonly HashSet<string> Supported = Catalog.Variants.Values.ToHashSet();

    internal static void Install()
    {
        new Harmony("team.aminus.akm-case-hardened.market").Patch(
            AccessTools.Method(typeof(RagfairOfferHolder), nameof(RagfairOfferHolder.AddOffer)),
            prefix: new HarmonyMethod(typeof(OfferInstances), nameof(Prepare))
        );
    }

    private static void Prepare(RagfairOffer __0)
    {
        var offer = __0;
        if (
            offer.CreatedBy != OfferCreator.FakePlayer
            || offer.Items is not { Count: > 0 } items
            || !items.Any(item => Supported.Contains(item.Template.ToString()))
        )
            return;

        var ids = items.ToDictionary(item => item.Id.ToString(), _ => new MongoId());
        if (!ids.TryGetValue(offer.Root.ToString(), out var rootId))
            return;
        var copies = items.Select(item => item with { Id = ids[item.Id.ToString()] }).ToList();
        foreach (var item in copies)
        {
            if (item.ParentId is { } parent && ids.TryGetValue(parent, out var newParent))
                item.ParentId = newParent;
            if (!Supported.Contains(item.Template.ToString()))
                continue;
            item.Upd = item.Upd is { } upd ? upd with { } : new();
            item.Upd.ExtensionData = item.Upd.ExtensionData is { } fields ? new(fields) : new();
            item.Upd.ExtensionData["HawksCaseHardenedSeed"] = Patterns.FromId(item.Id);
        }
        offer.Items = copies;
        offer.Root = rootId;
    }
}
