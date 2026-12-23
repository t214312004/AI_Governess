"""Bundle the re-opened export with calibrated motions and provenance hashes."""
import hashlib
import json
from pathlib import Path
import zipfile

lab = Path(__file__).resolve().parents[1]
src = lab / "models/v2-anatomy"
out = lab / "reports/v2-r25"
authoring = lab / "authoring/v2-anatomy"
archive = out / "governess-v2-cubism-runtime.zip"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


exclude = {"export-warnings.json", "original.cmo3", "original.can3", "original.psd2live.json"}
# The host chooses framing. Keep the original v11 canvas and ship the
# registered crop rectangles in canvas pixels for other players.
(src / "viewports.json").write_text(json.dumps({
    "coordinateSystem": "Cubism canvas pixels, origin top left, positive y down",
    "portrait": {"left": -258, "top": 38, "width": 1540, "height": 1980},
    "full": {"left": -874, "top": -25, "width": 2772, "height": 3564},
    "legs": {"left": -182, "top": 1735, "width": 1386, "height": 1782}
}, indent=2)+"\n", encoding="utf-8")
material = json.loads((out / "sleeve-material.json").read_bytes())
assert digest(src / material["source"]) == material["sourceSha256"]
assert digest(src / material["material"]) == material["materialSha256"]
assert digest(src / "original.moc3") == material["moc3"]
exclude.add(Path(material["source"]).name)
files = sorted(p for p in src.rglob("*") if p.is_file() and p.name not in exclude)
model = json.loads((src / "original.model3.json").read_bytes())["FileReferences"]
assert model["Textures"][0] == material["material"]
assert all(src / tex in files for tex in model["Textures"])
assert len([k for k in model["Motions"] if k.startswith("Reference_")]) == 30
assert len([k for k in model["Motions"] if k.startswith("Gesture_")]) == 7
assert len([k for k in model["Motions"] if k.startswith("Transition_")]) == 42
assert "Balance" in model["Motions"]
assert "Contemplate" in model["Motions"]
assert digest(src / model["Moc"]) == digest(lab / "public/generated/models/v2-anatomy" / model["Moc"])
with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    for path in files:
        zf.write(path, path.relative_to(src).as_posix())
with zipfile.ZipFile(archive) as zf:
    assert zf.testzip() is None
    for name in model["Textures"] + [row["File"] for group in model["Motions"].values() for row in group]:
        assert name in zf.namelist(), name
meta = {
    "revision": "v2-r25",
    "sleeve_material": material,
    "elbow_shade_sha256": digest(authoring / "parts/ElbowShadeL.png"),
    "listening_ear_sha256": digest(authoring / "parts/ListeningEar.png"),
    "moc3_sha256": digest(src / model["Moc"]),
    "zip_sha256": digest(archive),
    "project_sha256": digest(authoring / "governess-v2-anatomy.psd2live"),
    "jacket_sha256": digest(lab / ".cache/v2-anatomy-envelopes/Jacket.png"),
    "head_neck_sha256": digest(lab / ".cache/v2-anatomy-envelopes/HeadNeck.png"),
    "runtime_file_count": len(files),
    "export_warnings": len(json.loads((src / "export-warnings.json").read_bytes())),
    "full_figure_sha256": digest(authoring / "raw/sophia-full-turn-r5.png"),
    "hand13_sha256": digest(authoring / "parts/Hand13.png"),
    "hand15_sha256": digest(authoring / "parts/Hand15.png"),
    "edge_figure_sha256": digest(authoring / "raw/sophia-full-edge-r7.png"),
    "hand14_sha256": digest(authoring / "parts/Hand14.png"),
    "release_figure_sha256": digest(authoring / "raw/sophia-full-release-r6.png"),
    "lower_body": {name:digest(authoring / "parts" / item["file"])
                   for name,item in json.loads((authoring / "legs-spec.json").read_bytes()).items()},
    "files": {p.relative_to(src).as_posix(): digest(p) for p in files},
}
(out / "package-check.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
print(meta["runtime_file_count"], "files verified", meta["moc3_sha256"])
