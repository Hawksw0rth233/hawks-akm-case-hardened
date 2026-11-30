using System;
using System.IO;
using UnityEditor;
using UnityEngine;

public static class FinishShaderCheck
{
    public static void Run()
    {
        var bundle = AssetBundle.LoadFromFile(
            Path.GetFullPath("../../Client/case-hardened-shader.bundle")
        );
        var mat = new Material(bundle.LoadAsset<Shader>("Assets/Composite.shader"));
        const int n = 64;
        var pattern = new Texture2D(n, n, TextureFormat.RGBA32, false);
        var mask = new Texture2D(n, n, TextureFormat.RGBA32, false);
        var a = new Color32[n * n];
        var b = new Color32[n * n];
        for (int i = 0; i < a.Length; i++)
        {
            a[i] = new Color32((byte)(3 * (i % n)), (byte)(3 * (i / n)), 117, 255);
            b[i] = new Color32(0, 0, 0, (byte)((19 * i) % 256));
        }
        pattern.SetPixels32(a);
        pattern.Apply();
        pattern.filterMode = FilterMode.Point;
        mask.SetPixels32(b);
        mask.Apply();
        mask.filterMode = FilterMode.Point;
        mat.SetTexture("_Pattern", pattern);
        var rt = new RenderTexture(n, n, 0, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB)
        {
            useMipMap = true,
            autoGenerateMips = false,
        };
        rt.Create();
        var read = new Texture2D(n, n, TextureFormat.RGBA32, false);
        foreach (int seed in new[] { 0, 661, 999 })
        {
            var rng = new System.Random(seed);
            const float scale = 1f / 3f;
            double ox = rng.NextDouble() + (1 - scale) / 2,
                oy = rng.NextDouble() + (1 - scale) / 2;
            mat.SetVector("_PatternWindow", new Vector4((float)ox, (float)oy, scale, 0));
            GL.sRGBWrite = rt.sRGB && QualitySettings.activeColorSpace == ColorSpace.Linear;
            Graphics.Blit(mask, rt, mat, 0);
            rt.GenerateMips();
            RenderTexture.active = rt;
            read.ReadPixels(new Rect(0, 0, n, n), 0, 0);
            read.Apply();
            var actual = read.GetPixels32();
            for (int i = 0; i < a.Length; i++)
            {
                var want = a[
                    ((int)((oy + (i / n + .5) / n * scale) * n) % n) * n
                        + (int)((ox + (i % n + .5) / n * scale) * n) % n
                ];
                var got = actual[i];
                if (
                    Math.Abs(got.r - want.r) > 1
                    || Math.Abs(got.g - want.g) > 1
                    || Math.Abs(got.b - want.b) > 1
                    || got.a != b[i].a
                )
                    throw new Exception(
                        $"Mismatch seed={seed} pixel={i}: {got} vs {want}, alpha {b[i].a}"
                    );
            }
        }
        Debug.Log("FINISH GPU PASS: 3 seeds, 12288 pixels, matching RGB and original alpha");
    }
}
