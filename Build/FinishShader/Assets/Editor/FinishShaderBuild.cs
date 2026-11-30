using System.IO;
using UnityEditor;

public static class FinishShaderBuild
{
    public static void Run()
    {
        var output = Path.GetFullPath("../../Client");
        var shader = AssetDatabase.LoadAssetAtPath<UnityEngine.Shader>("Assets/Composite.shader");
        if (!shader || ShaderUtil.ShaderHasError(shader))
            throw new System.Exception("Invalid composite shader");
        var build = new AssetBundleBuild
        {
            assetBundleName = "case-hardened-shader.bundle",
            assetNames = new[] { "Assets/Composite.shader" },
        };
        var folder = Path.GetFullPath("Library/FinishBundle");
        Directory.CreateDirectory(folder);
        var result = BuildPipeline.BuildAssetBundles(
            folder,
            new[] { build },
            BuildAssetBundleOptions.ForceRebuildAssetBundle
                | BuildAssetBundleOptions.ChunkBasedCompression
                | BuildAssetBundleOptions.StrictMode,
            BuildTarget.StandaloneWindows64
        );
        if (!result)
            throw new System.Exception("Shader bundle build failed");
        File.Copy(
            Path.Combine(folder, build.assetBundleName),
            Path.Combine(output, build.assetBundleName),
            true
        );
    }
}
