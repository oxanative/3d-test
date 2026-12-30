import struct, json, glob, os
for p in sorted(glob.glob(r"T:\NOVELS\3d\model_split\*.glb")):
    with open(p, "rb") as f:
        magic, version, length = struct.unpack("<III", f.read(12))
        clen, ctype = struct.unpack("<II", f.read(8))
        gltf = json.loads(f.read(clen))
        print(os.path.basename(p), "OK", "meshes=", len(gltf["meshes"]),
              "accessors=", len(gltf["accessors"]), "file_len=", length)
