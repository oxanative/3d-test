import struct, json, os

SRC = r"T:\NOVELS\3d\model\ComfyUI_00003.glb"
OUT_DIR = r"T:\NOVELS\3d\model_split"

def read_glb(path):
    with open(path, "rb") as f:
        magic, version, length = struct.unpack("<III", f.read(12))
        assert magic == 0x46546C67 and version == 2
        clen, ctype = struct.unpack("<II", f.read(8))
        assert ctype == 0x4E4F534A
        gltf = json.loads(f.read(clen))
        clen, ctype = struct.unpack("<II", f.read(8))
        assert ctype == 0x004E4942
        bin_data = f.read(clen)
    return gltf, bin_data

def get_bytes(gltf, bin_data, accessor_idx):
    acc = gltf["accessors"][accessor_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    comp = {5126: 4, 5125: 4, 5123: 2, 5121: 1}[acc["componentType"]]
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    return bin_data[start:start + acc["count"] * ncomp * comp]

def write_glb(path, gltf, bin_data):
    # three.js の GLTFLoader は JSON チャンクのパディング \x00 を許容しないため、
    # JSON チャンクはパディングなしで書き込む（BIN チャンクは4バイト単位でパディング）
    j = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    b = bin_data + b"\x00" * ((4 - len(bin_data) % 4) % 4)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(j) + 8 + len(b)))
        f.write(struct.pack("<II", len(j), 0x4E4F534A)); f.write(j)
        f.write(struct.pack("<II", len(b), 0x004E4942)); f.write(b)

def main():
    gltf, bin_data = read_glb(SRC)
    prim = gltf["meshes"][0]["primitives"][0]
    pos_raw = get_bytes(gltf, bin_data, prim["attributes"]["POSITION"])
    idx_raw = get_bytes(gltf, bin_data, prim["indices"])
    attr_raw = {k: get_bytes(gltf, bin_data, v) for k, v in prim["attributes"].items() if k != "POSITION"}
    ys = struct.unpack(f"<{len(pos_raw)//4}f", pos_raw)
    pos_y = [ys[i*3+1] for i in range(len(ys)//3)]
    indices = struct.unpack(f"<{len(idx_raw)//4}I", idx_raw)
    ymin, ymax = min(pos_y), max(pos_y)
    t1 = ymin + (ymax - ymin) / 3.0
    t2 = ymin + 2 * (ymax - ymin) / 3.0
    print(f"Y range {ymin:.6f} .. {ymax:.6f}, thresholds {t1:.6f}, {t2:.6f}")

    parts = [[], [], []]
    for i in range(0, len(indices), 3):
        tri = indices[i:i+3]
        cy = (pos_y[tri[0]] + pos_y[tri[1]] + pos_y[tri[2]]) / 3.0
        parts[0 if cy < t1 else 1 if cy < t2 else 2].append(tri)

    # 画像バッファ（テクスチャ）をそのままコピー
    image_blobs = []
    for img in gltf.get("images", []):
        bv = gltf["bufferViews"][img["bufferView"]]
        image_blobs.append(bin_data[bv.get("byteOffset", 0): bv.get("byteOffset", 0) + bv["byteLength"]])

    os.makedirs(OUT_DIR, exist_ok=True)
    for pi, tris in enumerate(parts):
        used = []
        remap = {}
        for tri in tris:
            for v in tri:
                if v not in remap:
                    remap[v] = len(used); used.append(v)
        new_indices = [remap[v] for tri in tris for v in tri]
        buffers, views, accessors = [], [], []
        def add_buffer(raw, target=None):
            off = len(b"".join(buffers))
            buffers.append(raw)
            views.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw), **({"target": target} if target else {})})
            return len(views) - 1
        def add_accessor(raw, comp, typ, count, target=None, mn=None, mx=None):
            bv = add_buffer(raw, target)
            a = {"bufferView": bv, "byteOffset": 0, "componentType": comp, "count": count, "type": typ}
            if mn is not None: a["min"] = mn
            if mx is not None: a["max"] = mx
            accessors.append(a); return len(accessors) - 1

        pos = struct.pack(f"<{len(used)*3}f", *[struct.unpack_from("<f", pos_raw, (v*3+k)*4)[0] for v in used for k in range(3)])
        pos_vals = struct.unpack(f"<{len(used)*3}f", pos)
        pmin = [min(pos_vals[0::3]), min(pos_vals[1::3]), min(pos_vals[2::3])]
        pmax = [max(pos_vals[0::3]), max(pos_vals[1::3]), max(pos_vals[2::3])]
        pos_acc = add_accessor(pos, 5126, "VEC3", len(used), 34902, pmin, pmax)
        attr_acc = {}
        for name, raw in attr_raw.items():
            ncomp = {"TEXCOORD_0": 2, "NORMAL": 3, "TANGENT": 4}[name]
            raw2 = b"".join(struct.pack("<" + "f"*ncomp, *struct.unpack_from("<" + "f"*ncomp, raw, v*ncomp*4)) for v in used)
            mn = mx = None
            if name == "NORMAL":
                vals = struct.unpack(f"<{len(used)*3}f", raw2)
                mn = [min(vals[0::3]), min(vals[1::3]), min(vals[2::3])]
                mx = [max(vals[0::3]), max(vals[1::3]), max(vals[2::3])]
            attr_acc[name] = add_accessor(raw2, 5126, "VEC"+str(ncomp), len(used), 34902, mn, mx)
        idx_acc = add_accessor(struct.pack(f"<{len(new_indices)}I", *new_indices), 5125, "SCALAR", len(new_indices), 34913)

        images = []
        for i, blob in enumerate(image_blobs):
            images.append({"bufferView": add_buffer(blob), "mimeType": gltf["images"][i]["mimeType"]})

        out = {
            "asset": {"version": "2.0", "generator": "split_glb.py"},
            "scene": 0, "scenes": [{"nodes": [0]}],
            "nodes": [{"mesh": 0}],
            "meshes": [{"name": f"part_{pi+1}", "primitives": [{
                "attributes": {"POSITION": pos_acc, **{k: v for k, v in attr_acc.items()}},
                "indices": idx_acc, "mode": 4, "material": 0}]}],
            "materials": gltf["materials"], "textures": gltf["textures"],
            "samplers": gltf.get("samplers", [{"name": "default"}]),
            "images": images, "accessors": accessors, "bufferViews": views,
            "buffers": [{"byteLength": sum(len(b) for b in buffers)}],
        }
        path = os.path.join(OUT_DIR, f"part_{pi+1}.glb")
        write_glb(path, out, b"".join(buffers))
        print(f"{path}: {len(tris)} triangles, {len(used)} vertices, {os.path.getsize(path)} bytes")

if __name__ == "__main__":
    main()
