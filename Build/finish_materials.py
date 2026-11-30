"""Give every finished submesh a dedicated native material before EFT creates the model."""

import copy
import hashlib
import json
from pathlib import Path
import os

import numpy as np
import UnityPy
from PIL import Image
from UnityPy.files.ObjectReader import ObjectReader

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "Package"
BASE = Path(os.environ["SPTRoot"]) / "EscapeFromTarkov_Data/StreamingAssets/Windows"
SOURCE = Path(os.environ["CASE_HARDENED_PATTERN"])
MARKER = "hawks_case_hardened_"
MANIFEST = json.loads((PKG / "bundles.json").read_text())["manifest"]


def prepare_pattern():
    # CS's pattern is an input to a finish shader, not a ready-lit diffuse map.
    rgb = np.asarray(Image.open(SOURCE).convert("RGB"), dtype=float) / 255
    luminance = rgb @ [0.2126, 0.7152, 0.0722]
    color = np.clip(luminance[:, :, None] + 1.27 * (rgb - luminance[:, :, None]), 0, 1)
    out = Image.fromarray((255 * 0.58 * color**1.15).round().astype("uint8"))
    out.save(ROOT / "Client" / "Case Hardened.png")
    return out


def local_asset(sf, prototype, name, data):
    pid = int.from_bytes(
        hashlib.sha256(name.encode()).digest()[:8], "little", signed=True
    )
    assert pid not in sf.objects
    typ = next((t for t in sf.types if t.class_id == prototype.class_id), None)
    if typ is None:
        typ = prototype.serialized_type
        sf.types.append(typ)
    obj = ObjectReader(
        sf,
        prototype.reader,
        pid,
        sf.types.index(typ),
        typ,
        prototype.class_id,
        prototype.type,
        0,
        0,
        None,
        None,
    )
    sf.objects[pid] = obj
    obj.save_typetree(data)
    return {"m_FileID": 0, "m_PathID": pid}


def fix_links(node, src, dst):
    if isinstance(node, list) or isinstance(node, tuple):
        for x in node:
            fix_links(x, src, dst)
    elif isinstance(node, dict):
        if "m_FileID" in node and node.get("m_PathID") and src is not dst:
            old = node["m_FileID"]
            if old:
                ext = src.externals[old - 1]
            else:
                ext = copy.copy(dst.externals[0])
                cab = src.name
                ext.path = f"archive:/{cab}/{cab}"
                ext.guid = bytes(16)
            idx = next(
                (
                    i
                    for i, e in enumerate(dst.externals)
                    if e.path.lower() == ext.path.lower()
                ),
                None,
            )
            if idx is None:
                idx = len(dst.externals)
                dst.externals.append(copy.copy(ext))
            node["m_FileID"] = idx + 1
        else:
            for v in node.values():
                fix_links(v, src, dst)


def channel(kind, name):
    if kind == "akm":
        if name.startswith("weapon_izhmash_akm_762x39_LOD"):
            return 1
        if "kolodka_LOD" in name or name.split("_")[0] in (
            "trigger",
            "release",
            "selector",
        ):
            return 0
        return None
    return 1 if kind == "stock" else 0


def rebuild(record, pattern):
    path = PKG / "bundles" / record["key"]
    kind = path.stem.split("_")[2]
    if kind in ("receiver", "handguard"):
        return
    env = UnityPy.Environment()
    for key in record["dependencyKeys"]:
        dep = BASE / key
        if dep.is_file() and ("texture" in key or "weapons/akm/client_assets" in key):
            env.load_file(str(dep))
    bundle = env.load_file(str(path))
    sf = next(v for v in bundle.files.values() if hasattr(v, "objects"))
    materials = {}
    textures = {}
    for obj in list(sf.objects.values()):
        if obj.type.name not in ("MeshRenderer", "SkinnedMeshRenderer"):
            continue
        render = obj.read()
        name = render.m_GameObject.read().m_Name
        slot = channel(kind, name)
        if slot is None:
            continue
        ptr = render.m_Materials[slot]
        proto = ptr.deref()
        mat = proto.read_typetree()
        if mat["m_Name"].startswith(MARKER):
            raise RuntimeError("Rebuild the base bundles first")
        label = MARKER + kind + "_" + mat["m_Name"]
        if label not in materials:
            original = dict(proto.read().m_SavedProperties.m_TexEnvs)[
                "_MainTex"
            ].m_Texture.deref()
            if original.path_id not in textures:
                t = original.read_typetree()
                size = (1024, 1024)
                im = pattern.resize(size, Image.Resampling.LANCZOS).convert("RGBA")
                mask = (
                    original.read()
                    .image.convert("RGBA")
                    .getchannel("A")
                    .resize(size, Image.Resampling.BOX)
                )
                im.putalpha(mask)
                levels = []
                im = im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                while True:
                    levels.append(im.tobytes())
                    if im.width == 1:
                        break
                    im = im.resize(
                        (im.width // 2, im.height // 2), Image.Resampling.BOX
                    )
                data = b"".join(levels)
                t.update(
                    m_Name=MARKER + kind,
                    m_Width=size[0],
                    m_Height=size[1],
                    m_IsReadable=True,
                    m_TextureFormat=4,
                    m_MipCount=len(levels),
                    m_CompleteImageSize=len(data),
                    m_StreamingMipmaps=False,
                    m_ColorSpace=1,
                )
                t["image data"] = data
                t["m_StreamData"] = {"offset": 0, "size": 0, "path": ""}
                textures[original.path_id] = local_asset(
                    sf, original, label + "_texture", t
                )
            texptr = textures[original.path_id]
            fix_links(mat, proto.assets_file, sf)
            mat["m_Name"] = label
            properties = mat["m_SavedProperties"]
            dict(properties["m_TexEnvs"])["_MainTex"]["m_Texture"] = texptr
            properties["m_Floats"] = [
                (k, (v * 0.62 if k == "_Specularness" else v))
                for k, v in properties["m_Floats"]
            ]
            materials[label] = local_asset(sf, proto, label, mat)
        d = obj.read_typetree()
        d["m_Materials"][slot] = materials[label]
        obj.save_typetree(d)
    assert materials
    ab = next(o for o in sf.objects.values() if o.type.name == "AssetBundle")
    d = ab.read_typetree()
    old = d["m_PreloadTable"]
    new = list(old)
    for _, entry in d["m_Container"]:
        start = entry["preloadIndex"]
        size = entry["preloadSize"]
        entry["preloadIndex"] = len(new)
        new += old[start : start + size] + [*textures.values(), *materials.values()]
        entry["preloadSize"] = size + len(textures) + len(materials)
    d["m_PreloadTable"] = new
    ab.save_typetree(d)
    path.write_bytes(bundle.save(packer="lz4"))
    print(kind, len(materials))


if __name__ == "__main__":
    pattern = prepare_pattern()
    for record in MANIFEST:
        rebuild(record, pattern)
