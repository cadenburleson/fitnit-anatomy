# Fitnit Anatomy asset licence

The code in this repository (pipeline, viewer, scripts, tests, demo) is MIT licensed; see `LICENSE`.

Everything else is licensed under the **Creative Commons Attribution 4.0 International licence (CC BY 4.0)**,
https://creativecommons.org/licenses/by/4.0/ :

- the 3D model: `source/own/body_v2.glb` and every model built from it (`dist/**/*.glb`)
- the muscle labels: `source/own/labels/`
- the animation clips: `dist/**/clips/*.glb` and the clip definitions they are solved from
- the data: `data/` (muscle names, descriptions, exercise mappings, clip timing) and the copies in `dist/**/data/`

Copyright (c) 2026 Caden Burleson.

## How to credit it

Put this line where people will see it (an about screen, credits page, video description or caption):

> Fitnit Anatomy by Caden Burleson (https://github.com/cadenburleson/fitnit-anatomy), licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)

If you changed the model or the data, say so, for example "adapted from Fitnit Anatomy by Caden Burleson
(CC BY 4.0)". The same text ships in `data/muscles.json` under `attribution`, so an app can show it from there.

## Where the model comes from

The surface mesh was generated with Tripo (H3.1 multiview-to-3D) through a paid fal.ai account, from reference
images generated for this project. Under the providers' terms the output belongs to the account holder, who
releases it here under CC BY 4.0. The muscle split, rig, skin weights, animation, labels and data are original
work in this repository. No third-party anatomy model or scan was used.

## Not medical advice

The anatomy (muscle borders, names, descriptions) and the exercise mappings have not been reviewed by an
anatomist or a coach. They are provided as is, without warranty of any kind. See README.md for the known issues.
