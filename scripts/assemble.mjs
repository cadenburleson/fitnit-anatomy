// Finish dist/ after scripts/optimize.mjs: copy the data files (minified) and the asset licence next to the models.
//   dist/site/anatomy/   what a website serves at /anatomy/
//   dist/app/anatomy/    what the React Native app bundles
//
// node scripts/assemble.mjs [--dist dist] [--data data]
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const arg = (name, fallback) => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : fallback; };
const DIST = path.resolve(ROOT, arg('--dist', 'dist'));
const DATA = path.resolve(ROOT, arg('--data', 'data'));

for (const out of ['site/anatomy', 'app/anatomy']) {
  const dir = path.join(DIST, out);
  if (!fs.existsSync(path.join(dir, 'body.mobile.glb'))) throw new Error(`${dir}: no body.mobile.glb (run scripts/optimize.mjs first)`);
  fs.mkdirSync(path.join(dir, 'data'), { recursive: true });
  for (const f of ['muscles.json', 'exercises.json', 'clips.json']) {
    fs.writeFileSync(path.join(dir, 'data', f), JSON.stringify(JSON.parse(fs.readFileSync(path.join(DATA, f), 'utf8'))));
  }
  fs.copyFileSync(path.join(ROOT, 'LICENSE-ASSETS.md'), path.join(dir, 'LICENSE.md'));
}

const size = (dir) => fs.readdirSync(dir, { recursive: true }).reduce((n, f) => { const s = fs.statSync(path.join(dir, f)); return n + (s.isFile() ? s.size : 0); }, 0);
console.log(`site: ${(size(path.join(DIST, 'site')) / 1e6).toFixed(2)} MB   app: ${(size(path.join(DIST, 'app')) / 1e6).toFixed(2)} MB`);
