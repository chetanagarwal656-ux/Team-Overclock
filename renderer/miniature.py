"""Render a scored, practical miniature. Run inside Blender 3.6+ or 4/5."""
import json
import math
from pathlib import Path
import random
import sys

import bpy
from mathutils import Vector


argv = sys.argv[sys.argv.index("--") + 1:]
plan = json.loads(Path(argv[0]).read_text(encoding="utf-8-sig"))
output = Path(argv[1])
output.mkdir(parents=True, exist_ok=True)
fps = int(plan.get("fps", 24))
duration = float(plan["duration"])
total = max(1, round(duration * fps))
theme = plan.get("theme", "station")
genre = plan.get("genre", "").lower()
rng = random.Random(plan.get("title", theme))
scene = bpy.context.scene
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
if plan.get("cpu_render") or plan.get("engine") in ("cpu","cycles"):
    scene.render.engine = "CYCLES"
else:
    # EEVEE ships under different identifiers across Blender versions.
    try:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    except TypeError:
        scene.render.engine = "BLENDER_EEVEE"
if scene.render.engine == "CYCLES":
    scene.cycles.samples = 8 if plan.get("preview") else 24
    scene.cycles.use_denoising = True
elif hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
    scene.eevee.taa_render_samples = 8 if plan.get("preview") else 24
scene.render.resolution_x = int(plan.get("width", 1280))
scene.render.resolution_y = int(plan.get("height", 720))
scene.render.resolution_percentage = 100
scene.render.fps = fps
scene.frame_start, scene.frame_end = 1, total
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.compression = 22
scene.render.filepath = str(output.resolve()) + "/"
scene.world.color = (.16, .14, .12)
scene.world.use_nodes = True
scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (.19, .24, .27, 1)
scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = .45


def material(name, color, metal=0., rough=.4, glow=0., grain=False):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1.)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    shader = nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = rough
    if glow:
        key = "Emission Color" if "Emission Color" in shader.inputs else "Emission"
        shader.inputs[key].default_value = (*color, 1)
        shader.inputs["Emission Strength"].default_value = glow
    if grain:
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 95
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = .14
        bump.inputs["Distance"].default_value = .018
        mat.node_tree.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        mat.node_tree.links.new(bump.outputs["Normal"], shader.inputs["Normal"])
    return mat


brass = material("Satin brass", (.59,.30,.071), .76, .27, grain=True)
gold = material("Polished edges", (.88,.56,.19), .72,.2)
steel = material("Blued iron", (.039,.065,.078), .68,.32)
wood = material("Walnut", (.155,.066,.032), .08,.38,grain=True)
ivory = material("Cream lacquer", (.85,.68,.42), .18,.35)
dark = material("Velvet", (.012,.026,.033), .02,.83)
color = (.046,.26,.24)
if any(k in genre for k in ["romance","comedy","fantasy"]):
    color = (.49,.084,.089)
elif any(k in genre for k in ["noir","horror","thriller","mystery"]):
    color = (.036,.104,.16)
paint = material("Enamel", color,.31,.31,grain=True)
amber = material("Amber lamp", (1,.33,.036), .13,.25,3.2)
glass = material("Mint lamp", (.37,.86,.71),.16,.24,1.6)


def shape(obj, name, mat, bevel=0):
    obj.name = name
    obj.data.materials.append(mat)
    if bevel:
        mod = obj.modifiers.new("Hand-rounded edges","BEVEL")
        mod.width, mod.segments = bevel, 3
        obj.modifiers.new("Face normals","WEIGHTED_NORMAL")
    return obj


def box(name, pos, size, mat, bevel=.025):
    bpy.ops.mesh.primitive_cube_add(size=1, location=pos)
    obj = bpy.context.object
    for vert in obj.data.vertices:
        for axis in range(3):
            vert.co[axis] *= size[axis]
    return shape(obj, name, mat, bevel)


def cylinder(name, pos, radius, height, mat, rotation=(0,0,0)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=40, radius=radius, depth=height,
                                        location=pos, rotation=rotation)
    obj = bpy.context.object
    for face in obj.data.polygons:
        face.use_smooth = len(face.vertices) == 4
    return shape(obj, name, mat, min(.018, radius*.12,height*.12))


def globe(name, pos, radius, mat, scales=(1,1,1)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=radius, location=pos)
    obj = bpy.context.object
    obj.scale = scales
    for face in obj.data.polygons:
        face.use_smooth = True
    return shape(obj,name,mat)


def ring(name,pos,radius,tube,mat,rotation=(0,0,0)):
    bpy.ops.mesh.primitive_torus_add(major_segments=64,minor_segments=10,location=pos,
                                     major_radius=radius,minor_radius=tube,rotation=rotation)
    return shape(bpy.context.object, name, mat)


def rod(name, a, b, radius, mat):
    a,b = Vector(a),Vector(b)
    obj = cylinder(name, (a+b)/2, radius, (b-a).length, mat)
    obj.rotation_euler = (b-a).to_track_quat("Z","Y").to_euler()
    return obj


def textplate(name, text, pos, size, mat):
    curve = bpy.data.curves.new(name,"FONT")
    curve.body,curve.size,curve.align_x = text,size,"CENTER"
    curve.extrude = .001
    obj = bpy.data.objects.new(name,curve)
    bpy.context.collection.objects.link(obj)
    obj.location, obj.rotation_euler = pos,(math.pi/2,0,0)
    obj.data.materials.append(mat)
    return obj


def frame(t):
    return max(1,min(total, round(t*fps)+1))


def key(obj, prop, t, value):
    setattr(obj,prop,value)
    obj.keyframe_insert(data_path=prop,frame=frame(t))


def point(obj, target):
    obj.rotation_euler = (Vector(target)-obj.location).to_track_quat("-Z","Y").to_euler()


def area(name,pos,energy,color,size,aim=(0,0,.4)):
    lamp = bpy.data.lights.new(name,"AREA")
    lamp.energy,lamp.color,lamp.shape,lamp.size=energy,color,"DISK",size
    obj=bpy.data.objects.new(name,lamp)
    bpy.context.collection.objects.link(obj)
    obj.location=pos
    point(obj,aim)


area("Amber softbox",(-3.8,-3.3,6.5),780,(1,.77,.53),5)
area("Cool bounce",(3.7,-2.6,3.8),460,(.58,.78,1),4)
area("Back edge",(1.4,4.3,5.4),880,(1,.72,.4),3)
box("Cyclorama floor",(0,0,-.73),(200,200,.18),dark,.0)
box("Floating walnut cabinet",(0,0,-.32),(6.7,3.7,.55),wood,.13)
box("Cabinet golden reveal",(0,0,-.09),(6.66,3.66,.065),gold)
box("Enamel lid",(0,0,-.025),(6.56,3.57,.17),paint,.08)
for x in (-2.84,2.84):
    for y in (-1.47,1.47):
        cylinder("Brass foot",(x,y,-.57),.18,.16,brass)
        cylinder("Inlay stud",(x,y,.07),.038,.024,gold)
box("Maker plate",(0,-1.86,-.31),(2.95,.046,.28),brass,.025)
legend={"station":"NIGHT  RAILWAY","observatory":"CELESTIAL  INSTRUMENT","stage":"PAPER  THEATRE"}.get(theme,"PAPER  THEATRE")
textplate("Engraved legend",legend,(0,-1.888,-.355),.15,dark)
for x in (-1.37,1.37):
    cylinder("Plate screw",(x,-1.893,-.31),.029,.018,gold,(math.pi/2,0,0))

# The moving subject has a single animation channel regardless of shot count.
bpy.ops.object.empty_add(type="PLAIN_AXES")
hero=bpy.context.object
hero.name="Hero assembly"
hero_start = (0,0,.09)
if theme=="station":
    for x in range(-8,9):
        box("Sleeper",(x*.35,-.20,.11),(.12,.9,.10),wood,.014)
    for y in (-.51,.12):
        box("Rail",(0,y,.19),(6.14,.055,.065),gold,.013)
    parts=[box("Carriage body",(0,0,.58),(1.63,.78,.67),paint,.095),
           box("Curved carriage roof",(0,0,.96),(1.83,.91,.14),ivory,.057),
           box("Brass sill",(0,0,.32),(1.77,.83,.1),brass)]
    for x in (-.57,-.19,.19,.57):
        parts.append(box("Lit carriage window",(x,-.395,.68),(.245,.045,.29),amber,.035))
    for x in (-.58,.58):
        for y in (-.34,.34):
            parts.append(cylinder("Wheel",(x,y,.22),.179,.085,steel,(math.pi/2,0,0)))
            parts.append(cylinder("Hub",(x,y*1.12,.22),.067,.08,brass,(math.pi/2,0,0)))
    # A lacquered brass locomotive. The front steps, boiler hoops, and drive
    # rods give the moving silhouette readable structure in medium shots.
    parts.extend([
        box("Engine running board",(1.19,0,.31),(.93,.74,.1),steel),
        cylinder("Steam boiler",(1.19,0,.56),.245,.81,paint,(0,math.pi/2,0)),
        cylinder("Smokebox cap",(1.606,0,.56),.252,.05,steel,(0,math.pi/2,0)),
        cylinder("Funnel",(1.42,0,.87),.079,.25,steel),
        cylinder("Flared funnel rim",(1.42,0,.99),.111,.054,brass),
        globe("Steam dome",(1.04,0,.79),.114,brass,(1,1,1.24)),
        globe("Locomotive lantern",(1.64,0,.63),.079,amber,(.62,1,1)),
        box("Connecting rod",(1.17,-.355,.22),(.67,.034,.048),brass,.012),
    ])
    for x in (.87,1.14,1.48):
        parts.append(cylinder("Boiler hoop",(x,0,.56),.249,.03,brass,(0,math.pi/2,0)))
    for x in (.93,1.48):
        for y in (-.28,.28):
            parts.append(cylinder("Drive wheel",(x,y,.205),.159,.10,steel,(math.pi/2,0,0)))
            parts.append(cylinder("Axle boss",(x,y*1.20,.205),.044,.04,gold,(math.pi/2,0,0)))
    for x in (-.71,.72):
        parts.append(box("Cab corner strip",(x,-.399,.60),(.037,.029,.52),brass,.009))
    for part in parts:
        part.parent=hero
    hero_start=(-1.45,-.20,.12)
    box("Station rear platform",(0,.99,.20),(5.7,1.03,.28),ivory,.04)
    for x in (-2.4,2.4):
        rod("Canopy post",(x,1.22,.27),(x,1.22,1.94),.067,brass)
    box("Canopy",(0,1.24,1.96),(5.47,.98,.13),paint,.042)
    box("Canopy fascia",(0,.738,1.90),(5.47,.061,.13),gold,.016)
    box("Station board",(.53,1.27,1.47),(1.9,.12,.38),steel)
    textplate("Station sign","N I G H T   L I N E",(.53,1.197,1.42),.16,ivory)
    for x in (-2.4,2.4):
        for dx in (-.36,.36):
            rod("Canopy gusset",(x,1.22,1.58),(x+dx,1.22,1.91),.026,gold)
    for x in (-1.49,-1.30):
        box("Bench shoe",(x,.98,.48),(.056,.34,.29),steel,.01)
    for y in (.89,1.0,1.11):
        box("Bench seat",(-1.40,y,.64),(1.08,.095,.06),wood,.017)
    for z in (.78,.91):
        box("Seat back",(-1.4,1.14,z),(1.08,.053,.095),wood)
    for x in (-1.79,-1.05):
        rod("Bench frame",(x,1.15,.45),(x,1.15,.94),.019,brass)
    clock=(1.90,1.13,1.54)
    cylinder("Station clock",clock,.193,.082,brass,(math.pi/2,0,0))
    cylinder("Clock dial",(clock[0],1.079,clock[2]),.171,.024,ivory,(math.pi/2,0,0))
    for h in range(12):
        a=h*math.tau/12
        rod("Clock index",(clock[0]+.142*math.sin(a),1.06,clock[2]+.142*math.cos(a)),
            (clock[0]+.157*math.sin(a),1.06,clock[2]+.157*math.cos(a)),.005,steel)
    for a,length in ((1.04,.124),(-1.10,.085)):
        rod("Clock hand",(clock[0],1.05,clock[2]),
            (clock[0]+length*math.sin(a),1.05,clock[2]+length*math.cos(a)),.008,steel)
elif theme=="observatory":
    cylinder("Azimuth pedestal",(0,0,.18),1.06,.25,steel)
    cylinder("Azimuth scale",(0,0,.34),.96,.07,brass)
    for j in range(24):
        a=j*math.tau/24
        tick=box("Azimuth tick",(.86*math.sin(a),.86*math.cos(a),.38),(.026,.12,.021),ivory,.003)
        tick.rotation_euler.z=-a
    cylinder("Column",(0,0,.61),.22,.53,paint)
    parts=[globe("Celestial sphere",(0,0,1.36),.51,paint),
           ring("Ecliptic",(0,0,1.36),.82,.046,gold,(1.16,.36,0)),
           ring("Equator",(0,0,1.36),.55,.022,ivory,(.15,0,0)),
           ring("Meridian",(0,0,1.36),.64,.026,brass,(1.55,-.31,0)),
           globe("Satellite",(.74,0,1.65),.13,amber)]
    for part in parts:
        part.parent=hero
    hero_start=(0,-.05,.05)
    for j in range(7):
        x=-2.55+j*.84
        h=rng.uniform(.7,1.65)
        rod("Star pin",(x,1.13,.08),(x,1.13,h),.019,brass)
        globe("Constellation",(x,1.13,h),.067,glass)
else:
    cylinder("Turntable",(0,0,.16),1.24,.19,brass)
    cylinder("Stage floor",(0,0,.28),1.16,.09,wood)
    # A paper moon, suspended in the proscenium, rides on a visible mechanical arm.
    parts=[cylinder("Moon disc",(0,0,1.13),.59,.13,ivory,(math.pi/2,0,0)),
           rod("Moon shaft",(0,.17,.28),(0,.17,1.18),.045,brass)]
    for x,z,r in ((-.19,1.34,.095),(.15,1.43,.061),(.19,.92,.14),(-.26,.99,.05)):
        parts.append(cylinder("Embossed lunar basin",(x,-.081,z),r,.018,brass,(math.pi/2,0,0)))
    for part in parts:
        part.parent=hero
    for x in (-2.21,2.21):
        box("Theatre column",(x,.75,1.17),(.36,.45,2.15),paint,.061)
        for k in range(3):
            cylinder("Column band",(x,.75,.39+k*.81),.29,.08,brass)
    box("Proscenium",(0,.75,2.29),(4.83,.43,.26),wood,.08)
    for j in range(15):
        globe("Marquee bulb",(-2.22+j*.32,.515,2.29),.043,amber)

# A signal lamp and resonant gong make impulses readable from the wide view.
signal=(-2.26,-.97)
cylinder("Lamp base",(*signal,.16),.19,.17,brass)
cylinder("Lamp standard",(*signal,.48),.065,.57,steel)
lamp=globe("Signal lens",(*signal,.87),.17,amber,(1,1,1.16))
ring("Lamp guard",(*signal,.78),.15,.018,gold)
gong_pos=(2.19,-.78,1.15)
cylinder("Bell base",(2.19,-.71,.17),.35,.18,brass)
rod("Bell stand",(2.19,-.56,.19),(2.19,-.56,1.39),.044,steel)
gong=cylinder("Resonator",gong_pos,.48,.085,brass,(math.pi/2,0,0))
ring("Bell edge",gong_pos,.47,.034,gold,(math.pi/2,0,0))
globe("Bell boss",(2.19,-.834,1.15),.12,gold,(1,.34,1))
beater=globe("Beater",(2.19,-1.21,1.15),.094,wood)
# A moving-coil receiver gives speech its own physical source. Its needle
# swings in response to measured peaks even when the words are unfamiliar.
radio_x,radio_y=-.73,-1.15
box("Receiver cabinet",(radio_x,radio_y,.30),(.97,.30,.43),wood,.045)
box("Receiver face",(radio_x,radio_y-.16,.30),(.87,.032,.36),brass,.018)
box("Tuning dial",(radio_x-.14,radio_y-.181,.32),(.46,.022,.23),ivory,.014)
needle=rod("Meter needle",(radio_x-.14,radio_y-.202,.22),
           (radio_x-.14,radio_y-.202,.4),.012,steel)
for j in range(4):
    box("Speaker slot",(radio_x+.23,radio_y-.185,.21+j*.058),
        (.21,.019,.021),steel,.006)
key(hero,"location",0,hero_start)
key(hero,"rotation_euler",0,(0,0,0))
cuts=[(0,"wide")]
for index,cue in enumerate(plan.get("cues",[])):
    start=float(cue["start"])
    end=min(duration,float(cue["end"]))
    kind=cue.get("kind","texture")
    hits=sorted(t for t in cue.get("hits",[]) if start<=t<=end) or [start]
    action=cue.get("action",{"impact":"bell","voice":"receiver"}.get(kind,"motion"))
    view={"bell":"bell","receiver":"receiver","signal":"signal"}.get(action,"hero")
    cuts.append((max(0,start-.23),view))
    if action=="bell":
        for hit in hits:
            key(beater,"location",hit-.13,(2.19,-1.25,1.15))
            key(beater,"location",hit,(2.19,-.94,1.15))
            key(beater,"location",hit+.12,(2.19,-1.20,1.16))
    elif action=="receiver":
        for hit in hits:
            key(needle,"rotation_euler",hit-.09,(0,-.44,0))
            key(needle,"rotation_euler",hit,(0,.53,0))
            key(needle,"rotation_euler",hit+.18,(0,-.18,0))
    elif action=="motion":
        if theme=="station":
            current=tuple(hero.location)
            key(hero,"location",start,current)
            next_x=1.12 if current[0]<0 else -1.12
            key(hero,"location",end,(next_x,hero_start[1],hero_start[2]))
        else:
            current=hero.rotation_euler.z
            key(hero,"rotation_euler",start,(0,0,current))
            key(hero,"rotation_euler",end,(0,0,current+(1.09 if theme=="observatory" else .50)))
    for hit in hits:
        key(lamp,"scale",hit-.08,(.72,.72,.84))
        key(lamp,"scale",hit,(1.16,1.16,1.31))
        key(lamp,"scale",hit+.19,(.86,.86,1.0))
cuts.append((max(0,duration-1.16),"wide"))


def camera(name, pos, target, lens):
    data=bpy.data.cameras.new(name)
    data.lens=lens
    data.clip_start=.045
    obj=bpy.data.objects.new(name,data)
    bpy.context.collection.objects.link(obj)
    obj.location=pos
    point(obj,target)
    return obj


cams={
    "wide":camera("Opening master",(6.4,-10.8,5.75),(0,0,.65),48),
    "signal":camera("Signal close-up",tuple(Vector(lamp.location)+Vector((1.25,-4.0,1.3))),tuple(lamp.location),65),
    "bell":camera("Bell insert",(3.1,-4.3,1.94),(2.12,-.74,.99),78),
    "receiver":camera("Receiver insert",(-1.28,-3.67,1.06),(radio_x,radio_y,.32),75),
    "hero":camera("Tracking medium",(-2.35,-7.5,2.7),(0,.05,1.02),58),
}
for name,cam in cams.items():
    cam.keyframe_insert(data_path="location",frame=1)
    cam.location += Vector((.14 if name!="wide" else -.36,.12,.04))
    cam.keyframe_insert(data_path="location",frame=total)
scene.camera=cams["wide"]
used=set()
for t,name in sorted(cuts):
    f=frame(t)
    if f in used or (f<fps//2 and name!="wide"):
        continue
    used.add(f)
    marker=scene.timeline_markers.new(name,frame=f)
    marker.camera=cams[name]
scene.frame_set(1)
if "repair_range" in plan:
    first,last=plan["repair_range"]
    scene.timeline_markers.clear()
    scene.camera=cams["wide"]
    scene.frame_start=first
    scene.frame_end=last
bpy.ops.render.render(animation=True)
