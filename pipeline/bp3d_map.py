"""Which BodyParts3D parts make up each Fitnit muscle and bone. Pure Python (no bpy).

SRC: muscle id -> part names, "{s}" = left/right. Ids not listed here are modelled by pipeline/model_missing.py.
"""
HAND = ("second", "third", "fourth", "fifth")
S = "{s} "
SRC = {k: [S + k.replace("_", " ")] for k in """sternocleidomastoid sternohyoid omohyoid sternothyroid mylohyoid
scalenus_anterior scalenus_medius scalenus_posterior levator_scapulae splenius_capitis splenius_cervicis longus_capitis
pectoralis_minor serratus_anterior subclavius rhomboid_major rhomboid_minor teres_major teres_minor supraspinatus
subscapularis iliocostalis_lumborum iliocostalis_thoracis longissimus_thoracis longissimus_cervicis longissimus_capitis
spinalis_thoracis serratus_posterior_superior serratus_posterior_inferior brachialis coracobrachialis anconeus
brachioradialis extensor_carpi_radialis_longus extensor_carpi_radialis_brevis extensor_digitorum extensor_digiti_minimi
flexor_carpi_radialis palmaris_longus flexor_digitorum_profundus flexor_pollicis_longus pronator_quadratus supinator
abductor_pollicis_longus extensor_pollicis_brevis extensor_pollicis_longus extensor_indicis abductor_pollicis_brevis
opponens_pollicis external_oblique psoas_major iliacus tensor_fasciae_latae iliotibial_tract pectineus piriformis
gemellus_superior gemellus_inferior obturator_internus obturator_externus quadratus_femoris gluteus_maximus
gluteus_medius gluteus_minimus rectus_femoris vastus_lateralis vastus_medialis vastus_intermedius sartorius gracilis
adductor_longus adductor_brevis semitendinosus semimembranosus soleus plantaris tibialis_anterior
extensor_digitorum_longus extensor_hallucis_longus fibularis_longus fibularis_brevis fibularis_tertius
tibialis_posterior flexor_digitorum_longus flexor_hallucis_longus popliteus abductor_hallucis flexor_digitorum_brevis
extensor_hallucis_brevis""".split()}
SRC.update({
    "infraspinatus": ["{s} infraspinatus muscle"],
    "semispinalis": ["{s} semispinalis cervicis", "{s} semispinalis thoracis", "{s} semispinalis capitis"],
    "longus_colli": [f"{p} part of {{s}} longus colli" for p in ("superior oblique", "inferior oblique", "vertical intermediate")],
    "calcaneal_tendon": ["{s} calcaneal tendon"],
    "adductor_magnus": ["{s} adductor magnus", "{s} adductor minimus"],
    "pectoralis_major_clavicular": ["clavicular part of {s} pectoralis major"],
    "pectoralis_major_sternocostal": ["sternocostal part of {s} pectoralis major"],
    "pectoralis_major_abdominal": ["abdominal part of {s} pectoralis major"],
    "trapezius_upper": ["descending part of {s} trapezius"],
    "trapezius_middle": ["transverse part of {s} trapezius"],
    "trapezius_lower": ["ascending part of {s} trapezius"],
    "deltoid_anterior": ["clavicular part of {s} deltoid"],
    "deltoid_lateral": ["acromial part of {s} deltoid"],
    "deltoid_posterior": ["spinal part of {s} deltoid"],
    "external_intercostals": ["external intercostal muscle"],     # one part per side: split by the sign of x
    "internal_intercostals": ["internal intercostal muscle", "innermost intercostal muscle"],
    "extensor_carpi_ulnaris": ["{s} extensor carpi ulnaris"],
    "flexor_carpi_ulnaris": ["humeral head of {s} flexor carpi ulnaris", "ulnar head of {s} flexor carpi ulnaris"],
    "pronator_teres": ["humeral head of {s} pronator teres", "ulnar head of {s} pronator teres"],
    "flexor_digitorum_superficialis": ["{s} flexor digitorum superficialis"],
    "digastric": ["{s} digastric"],
    "flexor_pollicis_brevis": ["superficial head of {s} flexor pollicis brevis", "{s} flexor pollicis brevis"],
    "adductor_pollicis": ["oblique head of {s} adductor pollicis", "transverse head of {s} adductor pollicis"],
    "abductor_digiti_minimi_hand": ["abductor digiti minimi of {s} hand"],
    "flexor_digiti_minimi_hand": ["flexor digiti minimi brevis of {s} hand"],
    "opponens_digiti_minimi_hand": ["opponens digiti minimi of {s} hand"],
    "lumbricals_hand": ["set of lumbricals of {s} hand"],
    "dorsal_interossei_hand": ["set of dorsal interossei of {s} hand"],
    "palmar_interossei": ["set of palmar interossei of {s} hand"],
    "biceps_femoris_long_head": ["long head of {s} biceps femoris"],
    "biceps_femoris_short_head": ["short head of {s} biceps femoris"],
    "gastrocnemius_medial_head": ["medial head of {s} gastrocnemius"],
    "gastrocnemius_lateral_head": ["lateral head of {s} gastrocnemius"],
    "abductor_digiti_minimi_foot": ["abductor digiti minimi of {s} foot"],
    "quadratus_plantae": ["{s} flexor accessorius"],
    "flexor_hallucis_brevis": ["medial head of {s} flexor hallucis brevis", "lateral head of {s} flexor hallucis brevis"],
    "adductor_hallucis": ["oblique head of {s} adductor hallucis", "transverse head of {s} adductor hallucis"],
    "flexor_digiti_minimi_foot": ["flexor digiti minimi brevis of {s} foot"],
    "plantar_interossei": [f"{n} plantar interosseous of {{s}} foot" for n in ("first", "second", "third")],
    "lumbricals_foot": [f"{n} lumbrical of {{s}} foot" for n in ("first", "second", "third", "fourth")],
    "diaphragm": ["diaphragm"],
})
for k in ("long", "short"):
    SRC[f"biceps_brachii_{k}_head"] = [f"{k} head of {{s}} biceps brachii"]
for k in ("long", "lateral", "medial"):
    SRC[f"triceps_brachii_{k}_head"] = [f"{k} head of {{s}} triceps brachii"]

ORD = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split()
FINGERS = ("index", "middle", "ring", "little")


def bones():
    """(node name, part name, rig bone) for every skeleton part."""
    out = []
    for i, o in enumerate(ORD):
        if i < 5:
            out.append((f"Vertebra L{i + 1}", f"{o} lumbar vertebra", "Spine1" if i < 3 else "Spine"))
            out.append((f"Disc L{i + 1}", f"intervertebral disk of {o} lumbar vertebra", "Spine1" if i < 3 else "Spine"))
        out.append((f"Vertebra T{i + 1}", f"{o} thoracic vertebra", "Spine2"))
        out.append((f"Disc T{i + 1}", f"intervertebral disk of {o} thoracic vertebra", "Spine2"))
        if 2 <= i < 7:
            out.append((f"Vertebra C{i + 1}", f"{o} cervical vertebra", "Neck"))
            out.append((f"Disc C{i + 1}", f"intervertebral disk of {o} cervical vertebra", "Neck"))
    out += [("Atlas (C1)", "atlas", "Head"), ("Axis (C2)", "axis", "Head"), ("Disc C2", "intervertebral disk of axis", "Neck"),
            ("Sacrum", "sacrum", "Hips"), ("Pubic symphysis", "intervertebral symphysis", None),
            ("Manubrium", "manubrium", "Spine2"), ("Sternum", "body of sternum", "Spine2"),
            ("Xiphoid process", "xiphoid process", "Spine2"), ("Hyoid bone", "hyoid bone", "Neck"),
            ("Thyroid cartilage", "thyroid cartilage", "Neck"), ("Mandible", "mandible", "Head"),
            ("Frontal bone", "frontal bone", "Head"), ("Occipital bone", "occipital bone", "Head"),
            ("Sphenoid", "sphenoid bone", "Head"), ("Ethmoid", "ethmoid", "Head"), ("Vomer", "vomer", "Head"),
            ("Septal cartilage", "septal nasal cartilage", "Head"), ("External ears", "external ear", "Head")]
    for s, S_ in (("left", "Left"), ("right", "Right")):
        x = "." + s[0]
        for i, o in enumerate(ORD):
            out.append((f"Rib {i + 1}{x}", f"{s} {o} rib", "Spine2"))
            if i < 7:
                out.append((f"Costal cartilage {i + 1}{x}", f"{s} {o} costal cartilage", "Spine2"))
            if i < 5:
                out.append((f"{o.capitalize()} metacarpal bone{x}", f"{s} {o} metacarpal bone", S_ + ("Thumb1" if i == 0 else "Hand")))
                out.append((f"{o.capitalize()} metatarsal bone{x}", f"{s} {o} metatarsal bone", S_ + "Foot"))
        for n, b in (("clavicle", "Shoulder"), ("scapula", "Shoulder"), ("humerus", "Arm"), ("radius", "ForeArm"), ("ulna", "ForeArm"),
                     ("femur", "UpLeg"), ("patella", "Leg"), ("tibia", "Leg"), ("fibula", "Leg"), ("talus", "Foot"),
                     ("calcaneus", "Foot"), ("cuboid bone", "Foot"), ("medial cuneiform bone", "Foot"),
                     ("intermediate cuneiform bone", "Foot"), ("lateral cuneiform bone", "Foot"), ("scaphoid", "Hand"),
                     ("lunate", "Hand"), ("triquetral", "Hand"), ("pisiform", "Hand"), ("trapezium", "Hand"),
                     ("trapezoid", "Hand"), ("capitate", "Hand"), ("hamate", "Hand")):
            out.append((n.capitalize() + x, f"{s} {n}", S_ + b))
        out += [(f"Sclera{x}", f"{s} sclera", "Head"), (f"Cornea{x}", f"{s} cornea", "Head")]
        out.append((f"Navicular{x}", f"navicular bone of {s} foot", S_ + "Foot"))
        out.append((f"Hip bone{x}", f"{s} hip bone", "Hips"))
        for n in ("parietal bone", "temporal bone", "zygomatic bone", "maxilla", "nasal bone", "lacrimal bone",
                  "palatine bone", "inferior nasal concha", "lateral nasal cartilage", "major alar cartilage"):
            out.append((n.capitalize() + x, f"{s} {n}", "Head"))
        for row in ("upper", "lower"):
            for t in ("central secondary incisor", "lateral secondary incisor", "secondary canine", "first secondary premolar",
                      "second secondary premolar", "first secondary molar", "second secondary molar"):
                out.append((f"Tooth {row} {t}{x}", f"{s} {row} {t} tooth", "Head"))
        for k, seg in enumerate(("proximal", "middle", "distal")):
            for i, f in enumerate(FINGERS):
                out.append((f"{seg.capitalize()} phalanx of {HAND[i]} finger of hand{x}", f"{seg} phalanx of {s} {f} finger", f"{S_}Fingers{k + 1}"))
            if k != 1:
                out.append((f"{seg.capitalize()} phalanx of first finger of hand{x}", f"{seg} phalanx of {s} thumb", f"{S_}Thumb{2 if k == 0 else 3}"))
                out.append((f"{seg.capitalize()} phalanx of first toe of foot{x}", f"{seg} phalanx of {s} big toe", S_ + "ToeBase"))
            for i, f in enumerate(("second", "third", "fourth", "little")):
                out.append((f"{seg.capitalize()} phalanx of toe {i + 2} of foot{x}", f"{seg} phalanx of {s} {f} toe", S_ + "ToeBase"))
    return [(a, b, c or "Hips") for a, b, c in out]
