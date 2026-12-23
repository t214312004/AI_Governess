// Installed before the viewer loads. Count live audio nodes, including scheduled responses.
export async function observeAudio(p) {
  await p.addInitScript(()=>{
    const usage=window.usage={created:0,connected:0,maxConnected:0,decodes:0,contexts:0};
    const contexts=new WeakSet();
    const create=AudioContext.prototype.createBufferSource;
    AudioContext.prototype.createBufferSource=function(){
      if(!contexts.has(this)){contexts.add(this);usage.contexts++}
      usage.created++;
      const node=create.call(this),connect=node.connect,disconnect=node.disconnect;
      node.connect=function(...args){
        const result=connect.apply(this,args);
        usage.maxConnected=Math.max(usage.maxConnected,++usage.connected);
        return result;
      };
      node.disconnect=function(...args){disconnect.apply(this,args);usage.connected--};
      return node;
    };
    const decode=AudioContext.prototype.decodeAudioData;
    AudioContext.prototype.decodeAudioData=function(...args){
      usage.decodes++;
      return decode.apply(this,args);
    };
  });
}