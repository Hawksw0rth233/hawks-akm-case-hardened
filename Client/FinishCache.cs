using System.Collections.Generic;
using UnityEngine;

namespace Hawks.CaseHardened.Client
{
    // Called from Unity model/renderer callbacks, on the Unity thread.
    internal static class FinishCache
    {
        const long IdleBudget = 96L * 1024 * 1024;

        internal sealed class Entry
        {
            internal (Texture2D, int) Key;
            internal RenderTexture Texture;
            internal long Bytes;
            internal int Users;
            internal LinkedListNode<Entry> IdleNode;
        }

        static readonly Dictionary<(Texture2D, int), Entry> entries =
            new Dictionary<(Texture2D, int), Entry>();
        static readonly HashSet<Texture> generated = new HashSet<Texture>();
        static readonly LinkedList<Entry> idle = new LinkedList<Entry>();
        static long idleBytes;

        internal static bool Owns(Texture texture) => texture && generated.Contains(texture);

        internal static Entry Acquire(Texture2D original, int seed)
        {
            var key = (original, seed);
            if (!entries.TryGetValue(key, out var entry))
            {
                var texture = Coating.MakeFinish(original, seed);
                long bytes = 0;
                for (int mip = 0; mip < texture.mipmapCount; mip++)
                    bytes +=
                        4L
                        * System.Math.Max(1, texture.width >> mip)
                        * System.Math.Max(1, texture.height >> mip);
                entry = new Entry
                {
                    Key = key,
                    Texture = texture,
                    Bytes = bytes,
                };
                entries.Add(key, entry);
                generated.Add(texture);
            }
            if (entry.IdleNode != null)
            {
                idle.Remove(entry.IdleNode);
                entry.IdleNode = null;
                idleBytes -= entry.Bytes;
            }
            entry.Users++;
            return entry;
        }

        internal static void Release(Entry entry)
        {
            if (--entry.Users != 0)
                return;
            entry.IdleNode = idle.AddLast(entry);
            idleBytes += entry.Bytes;
            while (idleBytes > IdleBudget)
            {
                var oldest = idle.First.Value;
                idle.RemoveFirst();
                idleBytes -= oldest.Bytes;
                entries.Remove(oldest.Key);
                generated.Remove(oldest.Texture);
                Object.Destroy(oldest.Texture);
            }
        }
    }
}
