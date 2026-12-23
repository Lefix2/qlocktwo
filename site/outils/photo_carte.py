"""Photo de l'electronique (dos de la carte), calculee par Blender a partir du modele 3D exporte par KiCad.

    python site/outils/photo_carte.py

Il faut KiCad 10 et Blender 4. Le fichier KiCad est seulement lu. La lumiere vient d'une
photo de salon (salon.py). Ecrit site/src/assets/carte_photo.webp.
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve()
ROOT = HERE.parents[2]
BOARD = ROOT / "pcb" / "main" / "qlocktwo_main.kicad_pcb"
KICAD_CLI = shutil.which("kicad-cli") or r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe"
BLENDER = shutil.which("blender") or r"C:\Program Files\Blender Foundation\Blender 4.1\blender.exe"

# zone texturee : x0, y0, x1, y1 depuis l'angle haut gauche de la carte vue de face (mm), et finesse
ZONE, PX_PER_MM = (120, 220, 418, 418), 22


def prepare(tmp: pathlib.Path) -> None:
    """Modele 3D des composants, et cuivre / vernis du dos en images."""
    glb = tmp / "carte.glb"
    subprocess.run([KICAD_CLI, "pcb", "export", "glb", "--subst-models", "--include-pads", "--include-silkscreen", "--include-soldermask",
                    "--force", "--output", str(glb), str(BOARD)], check=True, capture_output=True)
    for name in ("B.Cu", "B.Mask"):
        subprocess.run([KICAD_CLI, "pcb", "export", "svg", "--output", str(tmp / f"{name}.svg"), "--layers", name, "--mode-single", "--page-size-mode", "2",
                        "--exclude-drawing-sheet", "--black-and-white", "--drill-shape-opt", "0", str(BOARD)], check=True, capture_output=True)
    code = f"""
import pathlib, re, resvg_py
for n in ("B.Cu", "B.Mask"):
    s = pathlib.Path(r"{tmp}", n + ".svg").read_text(encoding="utf-8")
    s = re.sub(r'width="[^"]+" height="[^"]+" viewBox="[^"]+"', 'width="{(ZONE[2] - ZONE[0]) * PX_PER_MM}" height="{(ZONE[3] - ZONE[1]) * PX_PER_MM}" viewBox="{ZONE[0]} {ZONE[1]} {ZONE[2] - ZONE[0]} {ZONE[3] - ZONE[1]}"', s, count=1)
    pathlib.Path(r"{tmp}", n + ".png").write_bytes(bytes(resvg_py.svg_to_bytes(svg_string=s, dpi=96, background="white")))
"""
    subprocess.run(["uv", "run", "--no-project", "--with", "resvg-py", "python", "-c", code], check=True)


def scene(tmp: str, hdr: str, out: str, width: int, samples: int) -> None:
    """Dans Blender : matieres, lumiere, camera macro, calcul."""
    import math

    import bpy
    from mathutils import Matrix, Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=f"{tmp}/carte.glb")
    # le dos vers le haut : demi-tour autour de l'axe vertical de la carte
    turn = Matrix.Rotation(math.pi, 4, "Y")
    for o in bpy.data.objects:
        if o.parent is None:
            o.matrix_world = turn @ o.matrix_world

    def rgb(m):
        return m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value[:3]

    for m in bpy.data.materials:
        if not m.use_nodes:
            continue
        b = m.node_tree.nodes["Principled BSDF"]
        r, g, bl = rgb(m)
        lum, sat = 0.3 * r + 0.6 * g + 0.1 * bl, max(r, g, bl) - min(r, g, bl)
        board = b.inputs["Metallic"].default_value < 0.5
        metal = not board and ((0.36 < lum < 0.86 and sat < 0.2) or (0.3 < lum < 0.75 and r > g > bl and sat > 0.4))
        b.inputs["Metallic"].default_value = 1.0 if metal else 0.0
        b.inputs["Roughness"].default_value = 0.26 if metal else 0.5
        if metal and sat < 0.2:
            b.inputs["Base Color"].default_value = (0.62, 0.62, 0.61, 1)
        elif board and lum > 0.9:                              # serigraphie
            b.inputs["Base Color"].default_value = (0.75, 0.76, 0.73, 1)
        elif board and g > r and g > bl and sat < 0.2 and lum < 0.3:   # vernis : cuivre visible dessous, relief des pistes
            nt = m.node_tree
            geo, sep = nt.nodes.new("ShaderNodeNewGeometry"), nt.nodes.new("ShaderNodeSeparateXYZ")
            nt.links.new(geo.outputs["Position"], sep.inputs[0])
            com = nt.nodes.new("ShaderNodeCombineXYZ")
            # scene (m) -> image : x_carte = -X - (-4 mm) ; y_carte = 6 mm - Y
            for axis, k, c in (("X", -1, 4), ("Y", -1, 6)):
                ma = nt.nodes.new("ShaderNodeMapRange")
                a0, a1 = (ZONE[0], ZONE[2]) if axis == "X" else (ZONE[3], ZONE[1])
                ma.clamp = False
                ma.inputs["From Min"].default_value = (c - a0) / 1000 if axis == "Y" else -(a0 - c) / 1000
                ma.inputs["From Max"].default_value = (c - a1) / 1000 if axis == "Y" else -(a1 - c) / 1000
                nt.links.new(sep.outputs[axis], ma.inputs["Value"])
                nt.links.new(ma.outputs["Result"], com.inputs[axis])
            img = nt.nodes.new("ShaderNodeTexImage")
            img.image = bpy.data.images.load(f"{tmp}/B.Cu.png")
            img.image.colorspace_settings.name = "Non-Color"
            img.extension = "EXTEND"
            nt.links.new(com.outputs[0], img.inputs["Vector"])
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.inputs[6].default_value, mix.inputs[7].default_value = (0.012, 0.088, 0.042, 1), (0.005, 0.036, 0.018, 1)
            nt.links.new(img.outputs["Color"], mix.inputs[0])
            nt.links.new(mix.outputs[2], b.inputs["Base Color"])
            bump = nt.nodes.new("ShaderNodeBump")
            bump.invert = True
            bump.inputs["Distance"].default_value = 0.000016
            nt.links.new(img.outputs["Color"], bump.inputs["Height"])
            nt.links.new(bump.outputs[0], b.inputs["Normal"])
            b.inputs["Roughness"].default_value = 0.28
    # etabli clair sous la carte, visible par la decoupe de l'antenne
    bpy.ops.mesh.primitive_plane_add(size=3, location=(-0.2, -0.2, -0.012))
    table = bpy.data.materials.new("etabli")
    table.use_nodes = True
    table.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.42, 0.40, 0.37, 1)
    table.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.7
    bpy.context.object.data.materials.append(table)
    # lumiere du salon : la fenetre en contre-jour, a gauche
    world = bpy.data.worlds.new("salon")
    bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(hdr)
    mapping, coord = nt.nodes.new("ShaderNodeMapping"), nt.nodes.new("ShaderNodeTexCoord")
    mapping.inputs["Rotation"].default_value = (0, 0, math.radians(WORLD_TURN))
    nt.links.new(coord.outputs["Generated"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs[0], env.inputs["Vector"])
    nt.links.new(env.outputs["Color"], nt.nodes["Background"].inputs["Color"])
    nt.nodes["Background"].inputs["Strength"].default_value = 0.9

    at = Vector(LOOK_AT) / 1000
    az, el = math.radians(CAM_AZ), math.radians(CAM_EL)
    pos = at + Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el))) * CAM_DIST / 1000
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    bpy.context.collection.objects.link(cam)
    cam.location = pos
    cam.rotation_euler = (at - pos).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens, cam.data.sensor_width, cam.data.clip_start = CAM_LENS, 36, 0.005
    cam.data.dof.use_dof = True
    cam.data.dof.focus_distance = (Vector(FOCUS) / 1000 - pos).dot((at - pos).normalized())
    cam.data.dof.aperture_fstop = CAM_LENS / 1000 / (2 * APERTURE / 1000)
    cam.data.dof.aperture_blades = 9

    sc = bpy.context.scene
    sc.camera = cam
    sc.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA", "HIP", "METAL"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        if any(d.type == kind for d in prefs.devices):
            for d in prefs.devices:
                d.use = d.type == kind
            sc.cycles.device = "GPU"
            break
    sc.cycles.samples, sc.cycles.use_denoising = samples, True
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
    sc.render.resolution_x, sc.render.resolution_y = width, round(width * 10 / 16)
    sc.view_settings.view_transform, sc.view_settings.look = "AgX", "AgX - High Contrast"
    sc.view_settings.exposure = 0.45
    sc.render.image_settings.file_format, sc.render.image_settings.quality = "WEBP", 84
    sc.render.filepath = out
    bpy.ops.render.render(write_still=True)


# scene retournee, en mm : X = 16 - x_horloge + 4, Y = 22 - y_horloge (l'ESP32 est vers -274, -356)
WORLD_TURN = 238
LOOK_AT, FOCUS = (-258, -345, 0), (-272, -352, 2)
CAM_AZ, CAM_EL, CAM_DIST, CAM_LENS, APERTURE = -128, 33, 170, 62, 3.2

if __name__ == "__main__":
    if "--" in sys.argv:                                       # appele par Blender
        a = sys.argv[sys.argv.index("--") + 1:]
        scene(a[0], a[1], a[2], int(a[3]), int(a[4]))
    else:
        from salon import photo

        room = photo("reading_room")
        with tempfile.TemporaryDirectory() as t:
            prepare(pathlib.Path(t))
            subprocess.run([BLENDER, "-b", "--factory-startup", "-P", str(HERE), "--", t, str(room),
                            str(ROOT / "site" / "src" / "assets" / "carte_photo.webp"), "2000", "400"], check=True, stdout=subprocess.DEVNULL)
