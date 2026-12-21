// Run only in the private temporary build tree created by install.py.
import {build} from 'vite';
import {resolve} from 'node:path';
import {writeFile} from 'node:fs/promises';

const [result] = await build({
  configFile: false, publicDir: false, envDir: false,
  resolve: {alias: {'@cubism': resolve('sdk/Framework/src')}},
  build: {write: false, lib: {entry: resolve('viewer/v2-session.ts'), name:'SophiaSession', formats:['iife']}},
});
if (result.output.length !== 1 || result.output[0].type !== 'chunk') throw Error('Unexpected stage output');
await writeFile('runtime/session.js',result.output[0].code);
