// Local installation only. Never package the review viewer or its recordings.
import {build} from 'vite';
import {readFile, writeFile, readdir, mkdir} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {resolve, dirname} from 'node:path';
import assert from 'node:assert/strict';

const sdk = 'vendor/cubism/CubismSdkForWeb-5-r.5/';
const out = '../../ai_voice_assistant/assets/live2d/';
const revision = 'v3-r7';
const pkg = JSON.parse(await readFile('reports/' + revision + '/package-check.json'));
assert.equal(pkg.revision, revision);
const files = new Map();
const hash = data => createHash('sha256').update(data).digest('hex');
async function checked(name) {
  const data = await readFile('models/v2-anatomy/' + name);
  assert.equal(hash(data), pkg.files[name], name);
  return data;
}
const {Moc, Textures} = JSON.parse(await checked('original.model3.json')).FileReferences;
files.set('model.json', JSON.stringify({FileReferences: {Moc, Textures}}));
for (const name of [Moc, ...Textures, 'pose-presets.json']) files.set(name, await checked(name));

const shaders = sdk + 'Framework/Shaders/WebGL/';
for (const name of await readdir(shaders)) {
  if (/\.(vert|frag)$/.test(name)) files.set('shaders/' + name, await readFile(shaders + name));
}
files.set('core.js', await readFile(sdk + 'Core/live2dcubismcore.min.js'));
const notices = ['LICENSE.md','NOTICE.md','NOTICE.ja.md','Core/LICENSE.md','Core/RedistributableFiles.txt','Framework/LICENSE.md'];
files.set('NOTICES.txt', (await Promise.all(notices.map(async name =>
  name + '\n\n' + await readFile(sdk + name, 'utf8')))).join('\n\n'));

const [bundle] = await build({
  configFile: false, publicDir: false,
  resolve: {alias: {'@cubism': resolve(sdk + 'Framework/src')}},
  build: {write: false, lib: {entry: resolve('viewer/v2-session.ts'), name: 'SophiaSession', formats: ['iife']}},
});
assert.equal(bundle.output.length, 1);
files.set('session.js', bundle.output[0].code);
files.set('index.html', '<!doctype html><meta charset="utf-8"><title>Sophia</title>' +
  '<link rel="stylesheet" href="/stage.css"><canvas></canvas><script src="/core.js"></script><script src="/session.js"></script>');
files.set('stage.css', 'body{margin:0;background:#fffdfa;display:grid;place-items:center;height:100vh;overflow:hidden}' +
  'canvas{width:min(100vw,100vh * 2109 / 1909);aspect-ratio:2109/1909;background:center/100% 100% url(/background.png)}');
const manifest = {revision, files: {}};
for (const [name, data] of files) {
  await mkdir(dirname(out + name), {recursive: true});
  await writeFile(out + name, data);
  manifest.files[name] = hash(data);
}
await writeFile(out + 'manifest.json', JSON.stringify(manifest, null, 2));
console.log(revision, files.size, 'files installed in', resolve(out));
