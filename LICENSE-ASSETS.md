# Fitnit Anatomy asset licence

The code in this repository (pipeline, viewer, scripts, tests, demo) is MIT licensed; see `LICENSE`.

Everything else is licensed under the **Creative Commons Attribution 4.0 International licence (CC BY 4.0)**,
https://creativecommons.org/licenses/by/4.0/ :

- the 3D model: every model built by this repository (`dist/**/*.glb`) and the textures in `assets/`
- the source shapes: `source/bodyparts3d/` (BodyParts3D, see below)
- the animation clips: `dist/**/clips/*.glb` and the clip definitions they are solved from
- the data: `data/` (muscle names, descriptions, exercise mappings, clip timing) and the copies in `dist/**/data/`

Copyright (c) 2026 Caden Burleson, except BodyParts3D, (c) The Database Center for Life Science.

## How to credit it

Put both lines where people will see them (an about screen, credits page, video description or caption):

> Fitnit Anatomy by Caden Burleson (https://github.com/cadenburleson/fitnit-anatomy), licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)
>
> BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International

If you changed the model or the data, say so, for example "adapted from Fitnit Anatomy by Caden Burleson
(CC BY 4.0)". The same text ships in `data/muscles.json` under `attribution`, so an app can show it from there.

## Where the model comes from

The bones and most muscles start from **BodyParts3D** (The Database Center for Life Science, Japan), a set of
anatomical shapes based on whole-body MRI of an adult man, published under CC BY 4.0:
https://dbarchive.biosciencedbc.jp/en/bodyparts3d/desc.html (licence page: https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html).
`source/bodyparts3d/anatomy.npz` holds the parts used, resampled.

Changes made here: every muscle was rebuilt as a clean closed surface, smoothed, separated from its neighbours and given
an athletic bulk; muscles the source lacks were modelled from their attachments (`pipeline/model_missing.py`); fibre
directions, tendons, rig, skin weights, animation, colours, textures and data are original work in this repository.

## Not medical advice

The anatomy (muscle borders, names, descriptions) and the exercise mappings have not been reviewed by an
anatomist or a coach. They are provided as is, without warranty of any kind. See README.md for the known issues.
