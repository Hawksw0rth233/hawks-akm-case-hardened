"""Bake the three original CS wood charts onto the EFT stock and handguard UVs."""

from pathlib import Path

import cv2
import numpy as np
import UnityPy
from PIL import Image
from scipy.ndimage import distance_transform_edt, median_filter
from UnityPy.helpers.MeshHelper import MeshHandler

from finish_materials import BASE, PKG, fix_links, local_asset


def wood_strip(label):
    atlas = np.array(Image.open(Path(__file__).parent / "Wood" / (label + ".png")))
    if label == "upper":
        atlas = np.rot90(atlas)
    rgb = atlas[:, :, :3].astype(float)
    valid = (
        (atlas[:, :, 3] > 0)
        & (rgb[:, :, 0] > rgb[:, :, 1] * 1.12)
        & (rgb[:, :, 0] > rgb[:, :, 2] * 1.25)
    )
    # Follow the island silhouette without sampling its transparent border or metal end cap.
    columns = np.where(valid.sum(axis=0) > valid.sum(axis=0).max() * 0.28)[0]
    start, end = np.percentile(columns, [4, 96]).astype(int)
    x = np.arange(start, end)
    lo, hi = np.array([np.percentile(np.where(valid[:, i])[0], [9, 91]) for i in x]).T
    y = median_filter(lo, 9) + np.linspace(0, 1, 384)[:, None] * median_filter(
        hi - lo, 9
    )
    idx = distance_transform_edt(~valid, return_distances=False, return_indices=True)
    return cv2.remap(
        atlas[idx[0], idx[1], :3],
        np.broadcast_to(x, y.shape).astype("f"),
        y.astype("f"),
        cv2.INTER_LINEAR,
    )


def bake(mesh, native, kind):
    h = MeshHandler(mesh)
    h.process()
    xyz = np.asarray(h.m_Vertices)
    faces = np.asarray(h.get_triangles()[0])
    uv = np.asarray(h.m_UV0)[:, :2] * [1, -1] + [0, 1]
    result = np.array(native.convert("RGBA"))
    native_pixels = result.copy() if kind == "stock" else None
    height, width = result.shape[:2]
    filled = np.zeros((height, width), bool)
    groups = {"stock": faces}
    if kind == "handguard":
        # Both LODs consist of physically separate upper and lower wooden shells.
        ordered = np.sort(np.unique(xyz[:, 2]))
        middle = ordered[
            (ordered >= np.quantile(ordered, 0.15))
            & (ordered <= np.quantile(ordered, 0.85))
        ]
        # Identify the two islands from topology, independent of LOD origins.
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components

        unique, inverse = np.unique(xyz.round(5), axis=0, return_inverse=True)
        welded = inverse[faces]
        graph = coo_matrix(
            (np.ones(welded.size), (welded.ravel(), welded[:, [1, 2, 0]].ravel())),
            shape=(len(unique), len(unique)),
        )
        count, labels = connected_components(graph, directed=False)
        assert count == 2
        lower, upper = sorted(range(count), key=lambda i: unique[labels == i, 2].mean())
        groups = {
            k: faces[labels[welded[:, 0]] == i]
            for k, i in [("upper", upper), ("lower", lower)]
        }
    for label, triangles in groups.items():
        strip = wood_strip(label)
        bounds = xyz[triangles].reshape(-1, 3)
        lo, hi = bounds.min(0), bounds.max(0)
        for face in triangles:
            p = uv[face] * [width, height] - 0.5
            xmin, ymin = np.maximum(0, np.floor(p.min(0)).astype(int))
            xmax, ymax = np.minimum(
                [width - 1, height - 1], np.ceil(p.max(0)).astype(int)
            )
            if xmin > xmax or ymin > ymax:
                continue
            transform = (p[1:] - p[0]).T
            if abs(np.linalg.det(transform)) < 1e-8:
                continue
            y, x = np.mgrid[ymin : ymax + 1, xmin : xmax + 1]
            bary = (np.stack((x, y), axis=-1) - p[0]) @ np.linalg.inv(transform).T
            mask = (bary.min(-1) >= -1e-6) & (bary.sum(-1) <= 1 + 1e-6)
            pos = xyz[face[0]] + bary @ (xyz[face[1:]] - xyz[face[0]])
            length = (pos[:, :, 1] - lo[1]) / (hi[1] - lo[1])
            across = (pos[:, :, 2] - lo[2]) / (hi[2] - lo[2])
            across += 0.12 * (pos[:, :, 0] - lo[0]) / (hi[0] - lo[0])
            if label == "stock":
                # Sample along the comb. Narrow courses retain the CS figure without
                # stretching one flame across the entire height of the butt.
                course = 4.4 * (across - 0.23 * length)
                along = 0.12 + 0.68 * length + 0.085 * np.sin(np.pi * course / 2.5)
                cross = 0.5 - 0.43 * np.cos(np.pi * course)
            else:
                along, cross = length, 0.04 + 0.82 * across
            color = cv2.remap(
                strip,
                (along * (strip.shape[1] - 1)).astype("f"),
                (cross * (strip.shape[0] - 1)).astype("f"),
                cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_REPLICATE,
            )
            if label == "stock":
                # Retain the original stock's recesses and surface relief underneath the grain.
                base = np.asarray(
                    native_pixels[ymin : ymax + 1, xmin : xmax + 1, :3],
                    dtype=np.float32,
                )
                value = base @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
                tint = np.array([85.0, 48.0, 34.0], dtype=np.float32)
                color = np.clip(
                    (0.70 * color + 0.30 * tint)
                    * np.clip((value + 12) / 83, 0.36, 1.42)[:, :, None] ** 0.36,
                    0,
                    255,
                )
            result[ymin : ymax + 1, xmin : xmax + 1, :3][mask] = color[mask]
            filled[ymin : ymax + 1, xmin : xmax + 1] |= mask
    assert filled.sum() > width * height * 0.01
    dist, nearest = distance_transform_edt(~filled, return_indices=True)
    margin = (dist > 0) & (dist <= 8)
    result[margin, :3] = result[nearest[0][margin], nearest[1][margin], :3]
    return Image.fromarray(result)


def apply_wood(record):
    path = PKG / "bundles" / record["key"]
    kind = path.stem.split("_")[-1]
    env = UnityPy.Environment()
    for dep in record["dependencyKeys"]:
        if "texture" in dep:
            env.load_file(str(BASE / dep))
    bundle = env.load_file(str(path))
    sf = next(v for v in bundle.files.values() if hasattr(v, "objects"))
    meshes = {
        o.peek_name(): o.read() for o in sf.objects.values() if o.type.name == "Mesh"
    }
    added = []
    for obj in list(sf.objects.values()):
        if obj.type.name != "MeshRenderer":
            continue
        renderer = obj.read()
        name = renderer.m_GameObject.read().m_Name
        original = renderer.m_Materials[0].deref()
        tex = dict(original.read().m_SavedProperties.m_TexEnvs)[
            "_MainTex"
        ].m_Texture.deref()
        im = bake(meshes[name], tex.read().image, kind)
        t = tex.read_typetree()
        chain = []
        level = im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        while True:
            chain.append(level.tobytes())
            if level.size == (1, 1):
                break
            level = level.resize(
                tuple(max(1, n // 2) for n in level.size), Image.Resampling.BOX
            )
        data = b"".join(chain)
        tag = "hawks_cs_wood_" + name
        t.update(
            m_Name=tag,
            m_TextureFormat=4,
            m_Width=im.width,
            m_Height=im.height,
            m_MipCount=len(chain),
            m_CompleteImageSize=len(data),
            m_StreamingMipmaps=False,
        )
        t["image data"] = data
        t["m_StreamData"] = {"path": "", "offset": 0, "size": 0}
        texture = local_asset(sf, tex, tag + "_diffuse", t)
        material = original.read_typetree()
        fix_links(material, original.assets_file, sf)
        material["m_Name"] = tag
        dict(material["m_SavedProperties"]["m_TexEnvs"])["_MainTex"]["m_Texture"] = (
            texture
        )
        mat = local_asset(sf, original, tag + "_material", material)
        r = obj.read_typetree()
        r["m_Materials"][0] = mat
        obj.save_typetree(r)
        added.extend([texture, mat])
    assert len(added) == 4
    ab = next(o for o in sf.objects.values() if o.type.name == "AssetBundle")
    d = ab.read_typetree()
    table = d["m_PreloadTable"]
    for _, entry in d["m_Container"]:
        start, size = entry["preloadIndex"], entry["preloadSize"]
        entry["preloadIndex"] = len(table)
        table.extend(table[start : start + size] + added)
        entry["preloadSize"] = size + len(added)
    ab.save_typetree(d)
    path.write_bytes(bundle.save(packer="lz4"))
