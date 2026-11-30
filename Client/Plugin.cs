using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.CompilerServices;
using System.Threading.Tasks;
using BepInEx;
using EFT;
using EFT.InventoryLogic;
using HarmonyLib;
using Newtonsoft.Json;
using SPT.Common.Http;
using UnityEngine;
using Object = UnityEngine.Object;

namespace Hawks.CaseHardened.Client
{
    [BepInPlugin("team.aminus.akm-case-hardened.client", "Hawks's AKM (Case Hardened)", "0.1.0")]
    public sealed class Plugin : BaseUnityPlugin
    {
        internal static readonly Dictionary<string, string> Kinds = new Dictionary<string, string>
        {
            { "da1da2ddf5c33b3b3bb15e82", "gas" },
            { "5949af0a411947654f694920", "akm" },
            { "3cd9f32aa54d3ee6d78c2824", "mag" },
            { "0bb7da8d3a6534d35d5918cb", "stock" },
            { "29af9e797c2fa8be5e9447f9", "cover" },
            { "3ec597e2aa0cb7183ce84165", "brake" },
        };

        sealed class PreviewOrigin
        {
            public Item Item;
        }

        static readonly ConditionalWeakTable<Item, PreviewOrigin> PreviewOrigins =
            new ConditionalWeakTable<Item, PreviewOrigin>();

        static void RememberVisibleParts(Item originalItem, Item __result)
        {
            if (originalItem == null || __result == null || ReferenceEquals(originalItem, __result))
                return;
            if (Kinds.ContainsKey(originalItem.StringTemplateId))
                PreviewOrigins.GetValue(__result, _ => new PreviewOrigin { Item = originalItem });
            if (
                !(originalItem is ContainerCollection source)
                || !(__result is ContainerCollection copy)
            )
                return;
            foreach (var container in source.Containers)
            {
                if (!(container is Slot sourceSlot) || sourceSlot.ContainedItem == null)
                    continue;
                if (
                    copy.GetContainer(container.ID) is Slot copySlot
                    && copySlot.ContainedItem != null
                )
                    RememberVisibleParts(sourceSlot.ContainedItem, copySlot.ContainedItem);
            }
        }

        static DateTime retryAfter;
        static readonly object SnapshotLock = new object();
        static Task<Dictionary<string, int>> seedSnapshot;
        internal static Plugin Instance;
        internal static Material Composite;
        internal static Texture2D Pattern;

        void Awake()
        {
            Instance = this;
            string directory = Path.GetDirectoryName(Info.Location);
            var bundle = AssetBundle.LoadFromFile(
                Path.Combine(directory, "case-hardened-shader.bundle")
            );
            if (!bundle)
                throw new InvalidDataException("Missing Case Hardened shader bundle");
            try
            {
                var shader = bundle.LoadAsset<Shader>("Assets/Composite.shader");
                if (!shader || !shader.isSupported)
                    throw new InvalidDataException("Unsupported Case Hardened shader");
                Composite = new Material(shader);
            }
            finally
            {
                bundle.Unload(false);
            }
            Pattern = new Texture2D(2, 2, TextureFormat.RGB24, false);
            if (
                !ImageConversion.LoadImage(
                    Pattern,
                    File.ReadAllBytes(Path.Combine(directory, "Case Hardened.png")),
                    true
                )
            )
                throw new InvalidDataException("Invalid Case Hardened pattern");
            Pattern.filterMode = FilterMode.Point;
            Pattern.wrapMode = TextureWrapMode.Repeat;
            Composite.SetTexture("_Pattern", Pattern);
            var h = new Harmony(Info.Metadata.GUID);
            h.Patch(
                AccessTools.Method(typeof(ObjectsFactory), "CreateItemAsync"),
                postfix: new HarmonyMethod(typeof(Plugin), nameof(Model))
            );
            h.Patch(
                AccessTools
                    .Method(typeof(EFT.InventoryLogic.ItemExtensions), "CloneVisibleItem")
                    .MakeGenericMethod(typeof(Item)),
                postfix: new HarmonyMethod(typeof(Plugin), nameof(RememberVisibleParts))
            );
            h.Patch(
                AccessTools.Method(typeof(IconsHash), nameof(IconsHash.HashForItem)),
                postfix: new HarmonyMethod(typeof(Plugin), nameof(Icon))
            );
        }

        static readonly Dictionary<string, int> EmptySeeds = new Dictionary<string, int>();

        static Task<Dictionary<string, int>> Snapshot()
        {
            // Icons and models share one in-flight request. No network wait inside the lock.
            lock (SnapshotLock)
            {
                if (
                    seedSnapshot == null
                    || (
                        seedSnapshot.IsCompleted
                        && seedSnapshot.Result == EmptySeeds
                        && DateTime.UtcNow >= retryAfter
                    )
                )
                    seedSnapshot = LoadSnapshot();
                return seedSnapshot;
            }
        }

        static async Task<Dictionary<string, int>> LoadSnapshot()
        {
            try
            {
                var json = await Task.Run(() =>
                    RequestHandler.PostJson("/hawks/case-hardened/seed-snapshot", "{}")
                );
                return JsonConvert.DeserializeObject<Dictionary<string, int>>(json)
                    ?? throw new InvalidDataException("Missing pattern snapshot");
            }
            catch (Exception ex)
            {
                retryAfter = DateTime.UtcNow.AddSeconds(5);
                Instance.Logger.LogWarning("Pattern service: " + ex.GetBaseException().Message);
                return EmptySeeds;
            }
        }

        static int Seed(Item item, Dictionary<string, int> exceptions)
        {
            while (
                PreviewOrigins.TryGetValue(item, out var source)
                && !ReferenceEquals(item, source.Item)
            )
                item = source.Item;
            string id = item.Id.ToString();
            if (exceptions.TryGetValue(id, out var saved))
                return saved;
            uint hash = 2166136261;
            foreach (char c in id)
                hash = unchecked((hash ^ c) * 16777619);
            return (int)(hash % 1000);
        }

        static void Icon(Item item, ref int __result)
        {
            if (item == null || !Kinds.ContainsKey(item.StringTemplateId))
                return;
            var snapshot = Snapshot();
            // Pending snapshots get a separate per-instance provisional icon key.
            // The corresponding renderer waits asynchronously for the authoritative seed.
            if (!snapshot.IsCompleted)
            {
                var origin = item;
                while (
                    PreviewOrigins.TryGetValue(origin, out var source)
                    && !ReferenceEquals(origin, source.Item)
                )
                    origin = source.Item;
                __result ^= unchecked((int)0xbacf712d ^ origin.Id.ToString().GetHashCode());
                return;
            }
            __result ^= unchecked((int)0x518e2d47 * (Seed(item, snapshot.Result) + 1));
        }

        static void Model(Item item, ref Task<GameObject> __result)
        {
            if (item != null && Kinds.TryGetValue(item.StringTemplateId, out var k))
                __result = Finish(__result, k, item);
        }

        static async Task<GameObject> Finish(Task<GameObject> task, string kind, Item item)
        {
            var go = await task;
            if (go == null)
                return go;
            try
            {
                var seeds = await Snapshot();
                if (go)
                    Coating.Bind(go, kind, Seed(item, seeds));
            }
            catch (Exception ex)
            {
                Instance.Logger.LogError(ex);
            }
            return go;
        }
    }

    public sealed class Coating : MonoBehaviour
    {
        static readonly int Main = Shader.PropertyToID("_MainTex");

        // Sample the central third of each seeded UV window for a 3x larger pattern.
        const float PatternUvScale = 1f / 3f;

        // Keep the source alpha in model UV space. Only the finish RGB is seeded.
        internal static RenderTexture MakeFinish(Texture2D original, int seed)
        {
            var rng = new System.Random(seed);
            var inset = (1 - PatternUvScale) / 2;
            var window = new Vector4(
                (float)(rng.NextDouble() + inset),
                (float)(rng.NextDouble() + inset),
                PatternUvScale,
                0
            );
            var texture = new RenderTexture(
                original.width,
                original.height,
                0,
                RenderTextureFormat.ARGB32,
                RenderTextureReadWrite.sRGB
            )
            {
                useMipMap = true,
                autoGenerateMips = false,
                wrapMode = TextureWrapMode.Repeat,
                filterMode = FilterMode.Trilinear,
                anisoLevel = 4,
            };
            var previousTarget = RenderTexture.active;
            bool previousWrite = GL.sRGBWrite;
            try
            {
                if (!texture.Create())
                    throw new InvalidOperationException(
                        "Cannot allocate Case Hardened render target"
                    );
                GL.sRGBWrite =
                    texture.sRGB && QualitySettings.activeColorSpace == ColorSpace.Linear;
                Plugin.Composite.SetVector("_PatternWindow", window);
                Graphics.Blit(original, texture, Plugin.Composite, 0);
                texture.GenerateMips();
                return texture;
            }
            catch
            {
                Object.Destroy(texture);
                throw;
            }
            finally
            {
                RenderTexture.active = previousTarget;
                GL.sRGBWrite = previousWrite;
            }
        }

        // Serialize only stable inputs so Unity preview clones acquire their own lease.
        [SerializeField]
        Renderer surface;

        [SerializeField]
        Texture2D original;

        [SerializeField]
        int materialIndex;

        [SerializeField]
        int seed;
        FinishCache.Entry lease;
        MaterialPropertyBlock previous;
        MaterialPropertyBlock working;

        internal static void Bind(GameObject model, string kind, int seed)
        {
            string prefix = "hawks_case_hardened_" + kind + "_";
            foreach (var renderer in model.GetComponentsInChildren<Renderer>(true))
            {
                var materials = renderer.sharedMaterials;
                for (int index = 0; index < materials.Length; index++)
                {
                    var material = materials[index];
                    if (!material || !material.name.StartsWith(prefix, StringComparison.Ordinal))
                        continue;
                    if (!(material.GetTexture(Main) is Texture2D native))
                        continue;

                    Coating binding = null;
                    foreach (var candidate in renderer.GetComponents<Coating>())
                        if (candidate.surface == renderer && candidate.materialIndex == index)
                        {
                            binding = candidate;
                            break;
                        }
                    if (!binding)
                        binding = renderer.gameObject.AddComponent<Coating>();
                    binding.Configure(renderer, index, native, seed);
                }
            }
        }

        void Configure(Renderer target, int index, Texture2D native, int patternSeed)
        {
            if (
                surface != target
                || original != native
                || seed != patternSeed
                || materialIndex != index
            )
            {
                Unbind();
                surface = target;
                materialIndex = index;
                original = native;
                seed = patternSeed;
            }
            if (isActiveAndEnabled)
                BindTexture();
        }

        void BindTexture()
        {
            if (!surface || !original || lease != null)
                return;
            lease = FinishCache.Acquire(original, seed);
            try
            {
                if (previous == null)
                    previous = new MaterialPropertyBlock();
                if (working == null)
                    working = new MaterialPropertyBlock();
                surface.GetPropertyBlock(previous, materialIndex);
                // A clone may inherit an already-coated renderer's property block.
                // Never keep a borrowed cache texture as its restoration target.
                if (FinishCache.Owns(previous.GetTexture(Main)))
                    previous.SetTexture(Main, original);
                surface.GetPropertyBlock(working, materialIndex);
                if (working.isEmpty)
                    surface.GetPropertyBlock(working);
                working.SetTexture(Main, lease.Texture);
                surface.SetPropertyBlock(working, materialIndex);
            }
            catch
            {
                FinishCache.Release(lease);
                lease = null;
                throw;
            }
        }

        void Unbind()
        {
            if (lease == null)
                return;
            if (surface && materialIndex < surface.sharedMaterials.Length)
            {
                surface.GetPropertyBlock(working, materialIndex);
                if (working.GetTexture(Main) == lease.Texture)
                    surface.SetPropertyBlock(previous.isEmpty ? null : previous, materialIndex);
            }
            FinishCache.Release(lease);
            lease = null;
        }

        void OnEnable() => BindTexture();

        void OnDisable() => Unbind();

        void OnDestroy() => Unbind();
    }
}
