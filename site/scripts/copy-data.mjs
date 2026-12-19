// Copy the pipeline's JSON into public/data so the dev server and the build can read it.
// Order of preference: live run (../data/site), NOAA back-test (../data/backtest/site),
// then the committed sample (sample-data/, a real NOAA back-test run, labelled as such).
import { cpSync, existsSync, mkdirSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const site = join(here, '..');
const candidates = [join(site, '../data/site'), join(site, '../data/backtest/site'),
  join(site, 'sample-data')];
const src = candidates.find((p) => existsSync(join(p, 'latest.json')));
const dest = join(site, 'public/data');
rmSync(dest, { recursive: true, force: true });
mkdirSync(dest, { recursive: true });
cpSync(src, dest, { recursive: true });
console.log(`site data: ${src} -> public/data`);
