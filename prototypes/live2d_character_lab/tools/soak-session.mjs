// Measure submitted WebGL frames in unmodified session.js, without screen access.
import {chromium} from 'playwright';
import {writeFile} from 'node:fs/promises';
const [url, seconds, report] = process.argv.slice(2);
const browser = await chromium.launch({channel:'msedge',headless:true});
const data = {edge:browser.version(), seconds:+seconds, errors:[], samples:[], moc:0, streams:0};
try {
  const page = await browser.newPage({viewport:{width:1276,height:1074}});
  page.on('pageerror', e=>data.errors.push(e.message));
  page.on('request', r=>{
    if (r.url().endsWith('.moc3')) data.moc++;
    if (r.url().endsWith('/events')) data.streams++;
  });
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Performance.enable');
  await page.addInitScript(()=>{
    const stats = window.audit = {frames:[],states:{},last:'',lost:0};
    const NativeStream = window.EventSource;
    window.EventSource = class extends NativeStream {
      constructor(...args) {
        super(...args);
        this.addEventListener('message', e=>{
          const {state} = JSON.parse(e.data);
          if(state!==stats.last) stats.states[state]=(stats.states[state]||0)+1;
          stats.last=state;
        });
      }
    };
    document.addEventListener('webglcontextlost',()=>stats.lost++, true);
    const proto = WebGL2RenderingContext.prototype;
    const clear = proto.clear;
    let rendered=false;
    proto.clear=function(...args){rendered=true;return clear.apply(this,args)};
    const raf = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = cb=>raf(time=>{
      rendered=false;
      cb(time);
      if(rendered) stats.frames.push(performance.now());
    });
  });
  await page.goto(url);
  await page.waitForFunction(()=>window.audit.frames.length>=60);
  await page.waitForTimeout(4000);
  data.canvas=await page.evaluate(()=>{
    window.audit.frames.length=0;
    window.audit.states={};
    const canvas=document.querySelector('canvas'),gl=canvas.getContext('webgl2');
    const ext=gl.getExtension('WEBGL_debug_renderer_info');
    return [canvas.width,canvas.height,ext && gl.getParameter(ext.UNMASKED_RENDERER_WEBGL)];
  });
  const start=performance.now();
  let last;
  const intervals=[];
  while(true){
    const elapsed=performance.now()-start;
    await page.waitForTimeout(Math.max(0,Math.min(30000,+seconds*1000-elapsed)));
    const {frames,states,lost}=await page.evaluate(()=>({...window.audit,frames:window.audit.frames.splice(0)}));
    const times=[];
    for(const t of frames){
      if(last!==undefined) times.push(t-last);
      last=t;
    }
    intervals.push(...times);
    const metrics=(await cdp.send('Performance.getMetrics')).metrics;
    const get=name=>metrics.find(x=>x.name===name)?.value;
    const entry={t:(performance.now()-start)/1000,frames:frames.length,states,lost,
      jsBytes:get('JSHeapUsedSize'),nodes:get('Nodes'),listeners:get('JSEventListeners'),
      taskSeconds:get('TaskDuration'),maxMs:Math.max(...times,0)};
    data.samples.push(entry);
    const sorted=intervals.slice().sort((a,b)=>a-b);
    data.intervals={n:sorted.length,p50:sorted[Math.floor(.5*sorted.length)],p95:sorted[Math.floor(.95*sorted.length)],
      p99:sorted[Math.floor(.99*sorted.length)],max:sorted.at(-1),over40:sorted.filter(n=>n>40).length};
    await writeFile(report,JSON.stringify(data,null,2));
    if(entry.t>=+seconds)break;
  }
} finally {await browser.close()}
