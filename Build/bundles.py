from pathlib import Path
import os
import copy, json, uuid
import numpy as np
import UnityPy
from UnityPy.helpers.MeshHelper import MeshHandler
from UnityPy.helpers.ResourceReader import get_resource_data
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from items import parts, identity, vanilla, directory, out

root = Path(__file__).resolve().parents[1]
pkg = root / "Package"
bundles = pkg / "bundles"
bundles.mkdir(exist_ok=True)
base = Path(os.environ["SPTRoot"]) / "EscapeFromTarkov_Data/StreamingAssets/Windows"
catalog = json.loads((base / "Windows.json").read_text(encoding="utf-8-sig"))
manifest = []


def cabname(key):
    return "CAB-" + uuid.uuid5(uuid.NAMESPACE_URL, "hawks-akm-case/" + key).hex


def env_for(path):
    e = UnityPy.load(str(base / path))
    b = next(iter(e.files.values()))
    cab = next(k for k in b.files if not k.endswith(".resS"))
    return e, b, cab, b.files[cab]


def split(o, part):
    h = MeshHandler(o.read())
    h.process()
    verts = np.asarray(h.m_Vertices)
    raw = o.read_typetree()
    assert len(raw["m_SubMeshes"]) == 1
    indices = np.asarray(h.get_triangles()[0])
    unique, ix = np.unique(verts.round(5), axis=0, return_inverse=True)
    geom = ix[indices]
    _, labels = connected_components(
        coo_matrix(
            (np.ones(geom.size), (geom.ravel(), geom[:, [1, 2, 0]].ravel())),
            shape=(len(unique), len(unique)),
        ),
        directed=False,
    )
    pos = verts[indices] * 1000
    center = pos.mean(1)
    normals = np.cross(pos[:, 1] - pos[:, 0], pos[:, 2] - pos[:, 0])
    normals /= np.maximum(1e-8, np.linalg.norm(normals, axis=1)[:, None])
    groups = labels[geom[:, 0]]
    paint = np.zeros(len(indices), bool)
    if part == "stock":
        # Exclude the connected wooden core, which spans the entire length of the stock.
        for i in set(groups):
            mask = groups == i
            pts = pos[mask].reshape(-1, 3)
            paint[mask] = np.ptp(pts[:, 1]) < 180
    else:
        for i in set(groups):
            q = groups == i
            pts = pos[q].reshape(-1, 3)
            lo = pts.min(0)
            hi = pts.max(0)
            span = hi - lo
            # Start with the receiver finish; add the exterior hardware below.
            if len(indices) == 795 and span[1] > 600:
                # The distant LOD welds the barrel, sights and receiver into one island.
                y = center[q, 1]
                z = center[q, 2]
                x = center[q, 0]
                paint[q] = ((y < -505) & (z >= -9.8) & (z <= 8.5)) | (
                    (y >= -505) & ((np.abs(x) > 14) | (z < -30))
                )
            elif o.path_id in (9191402471903501511, -1558865870673571309) and i in (
                11,
                31,
                34,
            ):
                # The two detailed meshes share topology. 31 and 34 are the two exposed
                # barrel sections; 11 includes the muzzle end. Island 43 is the cleaning rod.
                paint[q] = True
            elif span[1] > 170 and span[0] > 28 and hi[2] < 12:
                paint[q] = (
                    (np.abs(center[q, 0]) > 14) & (center[q, 0] * normals[q, 0] > 0)
                ) | ((center[q, 2] < -30) & (normals[q, 2] < -0.3))
            elif lo[2] < -65 and hi[2] < -25:
                paint[q] = True  # trigger guard
            elif np.all(np.abs(pts[:, 0]) > 15) and lo[1] > -505 and hi[1] < -225:
                paint[q] = True  # outer rivets
        # Strip the upper band from the initial mask before selecting individual exterior pieces.
        paint[(center[:, 2] > 8) & (center[:, 1] > -495)] = False
        paint[(center[:, 2] > 12) & (center[:, 1] < -495)] = False
        if o.path_id in (9191402471903501511, -1558865870673571309):
            # Both detailed meshes have identical islands for the sight blocks, sight
            # hardware, exposed barrel and cleaning rod. Keep the spring islands native.
            exterior = (
                24,
                26,
                28,
                29,
                30,
                31,
                33,
                34,
                37,
                38,
                39,
                43,
                46,
                47,
                50,
                51,
                52,
                53,
                60,
            )
            paint |= np.isin(groups, exterior)
            assert not paint[np.isin(groups, (35, 36, 42, 48))].any()
        else:
            # On the distant mesh the base/sight blocks join the receiver; the rod
            # and front sight details remain separate islands.
            paint |= (groups == 0) & (center[:, 1] < -490)
            paint |= np.isin(groups, (3, 4, 5, 6, 9))
    assert paint.any() and (~paint).any(), o.path_id
    idx = np.asarray(raw["m_IndexBuffer"], dtype="uint8").tobytes()
    dtype = "<u2" if raw["m_IndexFormat"] == 0 else "<u4"
    src = np.frombuffer(idx, dtype=dtype).reshape(-1, 3)
    assert np.array_equal(src, indices)
    raw["m_IndexBuffer"] = list(
        np.concatenate((src[~paint], src[paint])).astype(dtype).tobytes()
    )
    old = raw["m_SubMeshes"][0]
    other = copy.deepcopy(old)
    old["indexCount"] = int((~paint).sum() * 3)
    other["firstByte"] = old["indexCount"] * np.dtype(dtype).itemsize
    other["indexCount"] = int(paint.sum() * 3)
    raw["m_SubMeshes"] = [old, other]
    print(part, o.path_id, int(paint.sum()), "of", len(paint))
    return raw


meshids = {9191402471903501511, -1558865870673571309, -1734188481646388025}
geokey = "hawks_ch_receiver_geometry.bundle"
e, b, cab, sf = env_for("assets/content/weapons/akm/client_assets.bundle")
gcab = cabname(geokey)
keep = {}
for o in list(e.objects):
    if o.path_id in meshids:
        d = split(o, "akm")
        stream = d["m_StreamData"]
        d["m_VertexData"]["m_DataSize"] = get_resource_data(
            stream["path"], sf, stream["offset"], stream["size"]
        )
        d["m_StreamData"] = {"offset": 0, "size": 0, "path": ""}
        o.save_typetree(d)
        keep[o.path_id] = o
    elif o.type.name == "AssetBundle":
        d = o.read_typetree()
        d["m_Name"] = d["m_AssetBundleName"] = geokey
        d["m_Dependencies"] = []
        d["m_PreloadTable"] = []
        d["m_Container"] = []
        for i, pid in enumerate(sorted(meshids)):
            ptr = {"m_FileID": 0, "m_PathID": pid}
            d["m_PreloadTable"].append(ptr)
            d["m_Container"].append(
                (
                    f"assets/hawks/ch/mesh{i}.asset",
                    {"preloadIndex": i, "preloadSize": 1, "asset": ptr},
                )
            )
        o.save_typetree(d)
        keep[o.path_id] = o
sf.objects = keep
b.files = {gcab: sf}
(bundles / geokey).write_bytes(b.save(packer="lz4"))
manifest.append({"key": geokey, "dependencyKeys": []})
for kind, original in parts.items():
    native = vanilla[original]["_props"]["Prefab"]["path"]
    e, b, cab, sf = env_for(native)
    old = Path(native).stem
    key = "hawks_ch_" + kind + ("_container" if kind == "akm" else "") + ".bundle"
    new = cabname(key)
    deps = list(catalog[native]["Dependencies"])
    if kind == "akm":
        ext = copy.copy(sf.externals[0])
        ext.path = f"archive:/{gcab}/{gcab}"
        ext.guid = bytes(16)
        sf.externals.append(ext)
        fid = len(sf.externals)
        deps.append(geokey)
    for o in list(e.objects):
        name = o.type.name
        if name == "AssetBundle":
            d = o.read_typetree()
            d["m_Name"] = d["m_AssetBundleName"] = key
            d["m_Container"] = [
                (addr.replace(old, Path(key).stem), entry)
                for addr, entry in d["m_Container"]
            ]
            if kind == "akm":
                d["m_Dependencies"].append(gcab.lower())
                for ptr in d["m_PreloadTable"]:
                    if ptr["m_PathID"] in meshids:
                        ptr["m_FileID"] = fid
        elif name == "Mesh" and kind == "stock":
            d = split(o, "stock")
        elif name in ("MeshFilter", "SkinnedMeshRenderer", "MeshRenderer"):
            d = o.read_typetree()
            goname = sf.objects[d["m_GameObject"]["m_PathID"]].peek_name()
            if kind == "akm" and d.get("m_Mesh", {}).get("m_PathID") in meshids:
                d["m_Mesh"]["m_FileID"] = fid
            if "m_Materials" in d and (
                kind == "stock"
                or (
                    kind == "akm" and goname.startswith("weapon_izhmash_akm_762x39_LOD")
                )
            ):
                assert len(d["m_Materials"]) == 1
                d["m_Materials"] *= 2
        elif name in ("Texture2D", "Mesh", "AudioClip"):
            d = o.read_typetree()
        else:
            continue
        stream = d.get("m_StreamData", d.get("m_Resource", {}))
        for prop in ("path", "m_Source"):
            if cab in stream.get(prop, ""):
                stream[prop] = stream[prop].replace(cab, new)
        o.save_typetree(d)
    b.files = {k.replace(cab, new): v for k, v in b.files.items()}
    (bundles / key).write_bytes(b.save(packer="lz4"))
    manifest.append({"key": key, "dependencyKeys": deps})
    out[identity(kind)]["overrideProperties"]["Prefab"] = {"path": key, "rcid": ""}
(pkg / "bundles.json").write_text(json.dumps({"manifest": manifest}, indent=2))
(directory / "case-hardened.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
)

from finish_materials import prepare_pattern, rebuild

pattern = prepare_pattern()
for record in manifest:
    rebuild(record, pattern)

from wood import apply_wood

for record in manifest:
    if record["key"] in ("hawks_ch_stock.bundle", "hawks_ch_handguard.bundle"):
        apply_wood(record)
