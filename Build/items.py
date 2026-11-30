import hashlib, json, re
from pathlib import Path
import os
import vpk

root = Path(__file__).resolve().parents[1]
dest = root / "Package"
directory = dest / "db/CustomItems"
directory.mkdir(parents=True, exist_ok=True)
db = Path(os.environ["SPTRoot"]) / "SPT_Runtime/SPT_Data/database"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def identity(name):
    return hashlib.sha256(("team.aminus.akmcasehardened/" + name).encode()).hexdigest()[
        :24
    ]


vanilla = read(db / "templates/items.json")
handbook = {row["Id"]: row for row in read(db / "templates/handbook.json")["Items"]}
strings = {
    lang: read(db / f"locales/global/{lang}.json") for lang in ("en", "ch", "jp")
}
vpkfile = vpk.open(os.environ["CS2_VPK"])
cs = {}
for lang, key in [("en", "english"), ("ch", "schinese"), ("jp", "japanese")]:
    raw = vpkfile["resource/csgo_" + key + ".txt"].read()
    s = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    cs[lang] = re.search(r'"PaintKit_aq_oiled"\s*"([^"]+)"', s, re.I)[1].replace(
        r"\n", "\n"
    )
tail = {
    "en": "The blued finish makes it look even cooler.",
    "ch": "经过烤蓝工艺更炫酷了。",
    "jp": "ブルーイング仕上げで、さらに格好良くなった。",
}
metal = {
    "en": "For some reason, this one is made of metal. ",
    "ch": "不知为何是金属制作的。",
    "jp": "なぜか金属でできている。",
}
parts = {
    "akm": "59d6088586f774275f37482f",
    "mag": "5ac66bea5acfc43b321d4aec",
    "stock": "59d6514b86f774171a068a08",
    "cover": "59d6507c86f7741b846413a2",
    "brake": "59d64fc686f774171b243fe2",
    "gas": "59d64ec286f774171d1e0a42",
    "handguard": "59d64f2f86f77417193ef8b3",
}
out = {}
for key, orig in parts.items():
    tpl = vanilla[orig]
    row = handbook[orig]
    locales = {}
    for lang, loc in strings.items():
        desc = (
            cs[lang]
            if key == "akm"
            else (metal[lang] if key == "mag" else "") + tail[lang]
        )
        locales[lang] = {
            "name": loc[orig + " Name"] + " (Case Hardened)",
            "shortName": loc[orig + " ShortName"] + " (Case Hardened)",
            "description": loc[orig + " Description"] + "\n\n" + desc,
        }
        if key == "gas" and lang == "jp":
            locales[lang]["name"] = "AKM ガスチューブ (Case Hardened)"
            locales[lang]["shortName"] = "AKM ガスチューブ (Case Hardened)"
            locales[lang]["description"] = (
                "AKM用の標準的な6P1 Sb.1-2ガスチューブ。ガスピストンの動きを案内する。"
                + chr(10) * 2
                + tail[lang]
            )
    out[identity(key)] = {
        "itemTplToClone": orig,
        "parentId": tpl["_parent"],
        "handbookParentId": row["ParentId"],
        "handbookPriceRoubles": row["Price"] * 3,
        "fleaPriceRoubles": row["Price"] * 3,
        "locales": locales,
        "overrideProperties": {
            "Prefab": {
                "path": "hawks_ch_"
                + key
                + ("_container" if key == "akm" else "")
                + ".bundle",
                "rcid": "",
            },
            "BackgroundColor": "violet",
            "CanSellOnRagfair": False,
        },
    }
(directory / "case-hardened.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
)
print({k: identity(k) for k in parts})
