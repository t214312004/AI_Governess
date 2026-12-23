// Build a local, self-contained viewer using only the shipped r25 allowlist.
// Rebundle the built JS as one classic script so file:// needs no module server.
import {build} from 'vite';
import {readFile,writeFile,readdir,mkdir,copyFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {resolve} from 'node:path';
import assert from 'node:assert/strict';

const reports='reports/v2-r25/', sdk='vendor/cubism/CubismSdkForWeb-5-r.5/';
const root='dist/generated/', base='models/v2-anatomy/';
const hash=data=>createHash('sha256').update(data).digest('hex');
const pkg=JSON.parse(await readFile(reports+'package-check.json'));
const model=JSON.parse(await readFile(root+base+'original.model3.json'));
const references=Object.keys(model.FileReferences.Motions)
  .filter(s=>s.startsWith('Reference_')).map(s=>s.slice(10));
assert.equal(references.length,30);
let html=await readFile('dist/v2-anatomy.html','utf8');
const entry=html.match(/<script type="module"[^>]*src="\/(assets\/v2-[^"]+\.js)"/)[1];
const bundle=await build({
  configFile:false,publicDir:false,logLevel:'error',
  build:{write:false,emptyOutDir:false,minify:false,
    lib:{entry:resolve('dist',entry),name:'SophiaViewer',formats:['iife']}},
});
const chunks=bundle[0].output.filter(item=>item.type==='chunk');
assert.equal(chunks.length,1);
const assets={};
async function include(path,checksum){
  assert.ok(!path.includes('..') && /^[a-zA-Z0-9_./-]+$/.test(path));
  const data=await readFile(root+path);
  if(checksum)assert.equal(hash(data),checksum,path);
  assets['/generated/'+path]=data.toString('base64');
}
for(const [name,checksum] of Object.entries(pkg.files))await include(base+name,checksum);
for(const id of [...references,'full-figure'])await include('references/'+id+'.png');
for(const name of (await readdir(root+'shaders')).sort()){
  if(/\.(vert|frag)$/.test(name))await include('shaders/'+name);
}
await include('audio/demo.wav',hash(await readFile('fixtures/audio/demo.wav')));
const core=await readFile(root+'live2dcubismcore.min.js','utf8');
assert.equal(hash(core),hash(await readFile(sdk+'Core/live2dcubismcore.min.js')));
const scripts=[core, chunks[0].code];
for(const code of scripts)assert.ok(!/<\/script/i.test(code));

function offlineFiles(files){
  const cache=new Map();
  function getBlob(path){
    if(cache.has(path))return cache.get(path);
    if(!Object.hasOwn(files,path))throw Error('找不到離線素材 '+path);
    const raw=atob(files[path]);
    const bytes=new Uint8Array(raw.length);
    for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
    const type=({png:'image/png',wav:'audio/wav',json:'application/json',vert:'text/plain',frag:'text/plain'})[path.split('.').pop()]||'application/octet-stream';
    const entry={blob:new Blob([bytes],{type})};
    delete files[path];
    cache.set(path,entry);
    return entry;
  }
  window.sophiaAsset=path=>{
    const entry=getBlob(path);
    return entry.url??=URL.createObjectURL(entry.blob);
  };
  document.querySelector('#audio').src=window.sophiaAsset('/generated/audio/demo.wav');
  // Model file paths can be file:///C:/generated/... or /generated/...
  // Only the in-memory table is consulted. No URL is sent to the network.
  return async input=>{
    const path=new URL(input,location.href).pathname.replace(/^\/[a-z]:\//i,'/');
    return new Response(getBlob(path).blob);
  };
}

const licenses=['LICENSE.md','NOTICE.md','NOTICE.ja.md','Core/LICENSE.md','Core/RedistributableFiles.txt','Framework/LICENSE.md'];
const notices=[];
for(const name of licenses)notices.push(name+'\n\n'+await readFile(sdk+name,'utf8'));
const escape=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
html=html.replace(/<script type="module"[^>]*><\/script>|<link rel="modulepreload"[^>]*>/g,'')
  .replace('<script src="/generated/live2dcubismcore.min.js"></script>','')
  .replace(' src="/generated/audio/demo.wav"','')
  .replace('<meta charset="utf-8">','<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\' \'wasm-unsafe-eval\'; img-src blob: data:; media-src blob:; style-src \'unsafe-inline\'; connect-src data: blob:">')
  .replace('</html>','');
assert.ok(!html.includes('src="/generated/'));
html+='<details><summary>Live2D Cubism SDK for Web 5-r.5 · Notices</summary><pre style="white-space:pre-wrap">'+escape(notices.join('\n\n'))+'</pre></details>';
html+='<script>'+core+'\n</script>\n<script>(function(fetch){\n'+chunks[0].code+
  '\n})(('+offlineFiles.toString()+')('+JSON.stringify(assets)+'));</script>\n</html>';
await writeFile(reports+'Sophia.html',html);
await mkdir(reports+'review-references',{recursive:true});
const poses=JSON.parse(await readFile(root+base+'pose-presets.json'));
for(const key of Object.keys(poses))await copyFile(root+'references/'+key+'.png',reports+'review-references/'+key+'.png');
const summary={entry,moc3:pkg.moc3_sha256,revision:pkg.revision,core:hash(core),
  assetCount:Object.keys(assets).length,referenceCount:references.length,viewer:hash(html)};
await writeFile(reports+'offline-build.json',JSON.stringify(summary,null,2)+'\n');
console.log(entry,summary.assetCount,'assets',(Buffer.byteLength(html)/1048576).toFixed(1),'MiB');
