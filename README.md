# Hawks's AKM (Case Hardened)

Adds a Case Hardened AKM and matching parts to SPT 4.1.6. Prapor sells the default rifle and individual parts at loyalty level IV. The finish is seeded per item instance. Inventory icons reflect the pattern, and the factory grip on the preset is the AK-74 bakelite grip.

## Installation

Install WTT-ServerCommonLib 3.x (3.0.8 or newer). Extract the release ZIP into the SPT game directory, merging the BepInEx and SPT_Runtime folders. Restart the client and server.

## Building the code

Set the SPTRoot environment variable to an SPT 4.1.6 installation with WTT-ServerCommonLib installed. Use the .NET 10 SDK and .NET Framework 4.7.2 targeting pack.

    dotnet build Client -c Release
    dotnet build Server -c Release

Build/FinishShader is a Unity 2022.3.43f1 project. Run FinishShaderBuild.Run for Windows x64 to produce Client/case-hardened-shader.bundle. FinishShaderCheck.Run checks the GPU composite against the original pattern sampling and alpha mask.

The optional asset preparation scripts use UnityPy, numpy, scipy, Pillow, OpenCV and vpk. They take SPTRoot, CS2_VPK (the pak01_dir.vpk file), CASE_HARDENED_PATTERN (the original pattern PNG), and extracted wood charts in Build/Wood. Run Build/bundles.py, Build/finish_materials.py and Build/wood.py in that order to prepare game assets. The release ZIP includes the prepared installation resources.

Mod code is licensed under MIT. Third-party game assets are excluded from that license.
