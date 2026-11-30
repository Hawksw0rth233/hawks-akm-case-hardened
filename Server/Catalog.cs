using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using SPTarkov.DI.Annotations;
using SPTarkov.Server.Core.DI;
using SPTarkov.Server.Core.Models.Common;
using SPTarkov.Server.Core.Models.Eft.Common.Tables;
using SPTarkov.Server.Core.Models.Spt.Tables;

namespace Hawks.CaseHardened;

[Injectable(TypePriority = OnLoadOrder.TraderRegistration - 1)]
public sealed class Catalog(
    WTTServerCommonLib.WTTServerCommonLib wtt,
    GlobalTable globals,
    TemplateTable templates,
    TradersTable traders
) : IOnLoad
{
    internal static readonly Dictionary<string, string> Variants = new()
    {
        ["59d6088586f774275f37482f"] = "5949af0a411947654f694920",
        ["5ac66bea5acfc43b321d4aec"] = "3cd9f32aa54d3ee6d78c2824",
        ["59d6514b86f774171a068a08"] = "0bb7da8d3a6534d35d5918cb",
        ["59d64f2f86f77417193ef8b3"] = "73d40210f777f18c10773604",
        ["59d6507c86f7741b846413a2"] = "29af9e797c2fa8be5e9447f9",
        ["59d64ec286f774171d1e0a42"] = "da1da2ddf5c33b3b3bb15e82",
        ["59d64fc686f774171b243fe2"] = "3ec597e2aa0cb7183ce84165",
    };
    const string Receiver = "59d6088586f774275f37482f";

    static string Id(string key) =>
        Convert.ToHexStringLower(
            SHA256.HashData(Encoding.UTF8.GetBytes("hawks/akm-case-hardened/" + key))[..12]
        );

    public async Task OnLoadAsync(CancellationToken token)
    {
        OfferInstances.Install();
        await wtt.CustomItemServiceExtended.CreateCustomItems(Assembly.GetExecutingAssembly());
        var variants = Variants.Where(p => p.Key != Receiver).ToArray();
        foreach (var template in templates.Items.Values)
        foreach (var slot in template.Properties?.Slots ?? [])
        foreach (var f in slot.Properties?.Filters ?? [])
        {
            foreach (var (original, variant) in variants)
            {
                if (f.Filter?.Contains(original) == true)
                    f.Filter.Add(variant);
            }
        }
        foreach (
            string shelf in new[]
            {
                "63dbd45917fff4dee40fe16e",
                "65424185a57eea37ed6562e9",
                "6542435ea57eea37ed6562f0",
            }
        )
        foreach (var slot in templates.Items[shelf].Properties!.Slots!)
        {
            if (!(slot.Name!.StartsWith("smallTrophies") || slot.Name.StartsWith("bigTrophies")))
                continue;
            foreach (var f in slot.Properties!.Filters!)
            {
                foreach (var part in variants)
                    f.Filter!.Add(part.Value);
            }
        }
        var originalPreset = globals.ItemPresets.Values.Single(p => p.Encyclopedia == Receiver);
        var native = originalPreset.Items!.ToList();
        var map = native.ToDictionary(i => i.Id.ToString(), i => Id("preset/" + i.Id));
        var build = native
            .Select(i => new Item
            {
                Id = map[i.Id],
                Template = i.SlotId switch
                {
                    "mod_pistol_grip" => "5649ad3f4bdc2df8348b4585",
                    "mod_magazine" => Variants["5ac66bea5acfc43b321d4aec"],
                    _ => Variants.GetValueOrDefault(i.Template.ToString(), i.Template.ToString()),
                },
                ParentId = i.ParentId is { } parent ? map[parent] : null,
                SlotId = i.SlotId,
            })
            .ToList();
        var presetId = Id("preset");
        globals.ItemPresets[presetId] = new Preset
        {
            Id = presetId,
            Type = "Preset",
            Name = "AKM (Case Hardened)",
            Parent = build[0].Id,
            Encyclopedia = Variants[Receiver],
            Items = build,
            ChangeWeaponName = false,
        };
        Offer(build, "rifle");
        foreach (var p in variants)
            Offer([new Item { Id = Id(p.Key), Template = p.Value }], p.Key);
    }

    void Offer(List<Item> parts, string name)
    {
        var assort = traders.GetTrader("54cb50c76803fa8b248b4571")!.Assort!;
        var ids = parts.ToDictionary(i => i.Id.ToString(), i => Id("prapor/" + name + "/" + i.Id));
        foreach (var i in parts)
        {
            bool root = i.ParentId == null;
            assort.Items.Add(
                new Item
                {
                    Id = ids[i.Id],
                    Template = i.Template,
                    ParentId = root ? "hideout" : ids[i.ParentId!],
                    SlotId = root ? "hideout" : i.SlotId,
                    Upd = root
                        ? new Upd { UnlimitedCount = true, StackObjectsCount = 999999 }
                        : null,
                }
            );
        }
        var rootId = ids[parts[0].Id];
        var price = parts.Sum(i =>
            templates.Handbook.Items.Single(x => x.Id == i.Template).Price ?? 0
        );
        assort.BarterScheme[rootId] =
        [
            [new() { Template = "5449016a4bdc2d6f028b456f", Count = price }],
        ];
        assort.LoyalLevelItems[rootId] = 4;
    }
}
