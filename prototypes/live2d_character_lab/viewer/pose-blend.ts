import field from '../design/clasp-ink-flow.json';

type Registration={key:keyof typeof field.maps;basis:number[][]};

const fragmentSource=`
precision highp float;
varying vec2 uv;
uniform sampler2D oldPose,newPose,flow;
uniform vec2 wrist,along,across,gridOrigin,gridSize;
uniform float weight,spacing,registered;
vec2 offsetAt(vec2 p){
  vec2 cell=(p-gridOrigin)/spacing;
  if(any(lessThan(cell,vec2(0.)))||any(greaterThan(cell,gridSize-1.)))return vec2(0.);
  return (texture2D(flow,(cell+.5)/gridSize).ra*255.-128.)*.5;
}
void main(){
  vec4 a=texture2D(oldPose,uv), b=texture2D(newPose,uv);
  vec4 normal=mix(a,b,weight);
  if(registered<.5){gl_FragColor=normal;return;}
  vec2 d=uv-wrist;
  float det=along.x*across.y-along.y*across.x;
  vec2 p=vec2(d.x*across.y-d.y*across.x,along.x*d.y-along.y*d.x)/det;
  vec2 move=offsetAt(p);
  if(dot(move,move)<.01){gl_FragColor=normal;return;}
  for(int i=0;i<8;i++)move=offsetAt(p+(.5-weight)*move);
  vec2 shift=along*move.x+across*move.y;
  vec2 ua=uv-weight*shift,ub=uv+(1.-weight)*shift;
  gl_FragColor=mix(texture2D(oldPose,ua),texture2D(newPose,ub),weight);
}`;

export class PoseBlend {
  private frames:WebGLTexture[]=[];
  private flows=new Map<string,WebGLTexture>();
  private program:WebGLProgram;
  private buffer:WebGLBuffer;
  private position:number;
  private uniforms:Record<string,WebGLUniformLocation|null>={};
  private width=0;
  private height=0;
  constructor(private gl:WebGLRenderingContext){
    const shader=(type:number,source:string)=>{
      const handle=gl.createShader(type)!;
      gl.shaderSource(handle,source);gl.compileShader(handle);
      if(!gl.getShaderParameter(handle,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(handle)??'Pose shader');
      return handle;
    };
    const vertex=shader(gl.VERTEX_SHADER,'attribute vec2 p; varying vec2 uv; void main(){uv=p*.5+.5;gl_Position=vec4(p,0.,1.);}');
    const fragment=shader(gl.FRAGMENT_SHADER,fragmentSource);
    this.program=gl.createProgram()!;
    gl.attachShader(this.program,vertex);gl.attachShader(this.program,fragment);gl.linkProgram(this.program);
    gl.deleteShader(vertex);gl.deleteShader(fragment);
    if(!gl.getProgramParameter(this.program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(this.program)??'Pose blend');
    this.position=gl.getAttribLocation(this.program,'p');
    for(const name of ['oldPose','newPose','flow','wrist','along','across','weight','registered','spacing','gridSize','gridOrigin']){
      this.uniforms[name]=gl.getUniformLocation(this.program,name);
    }
    this.buffer=gl.createBuffer()!;
    gl.bindBuffer(gl.ARRAY_BUFFER,this.buffer);
    gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
    for(let i=0;i<2;i++)this.frames.push(this.texture());
    for(const [key,data] of Object.entries(field.maps)){
      const texture=this.texture();
      const bytes=Uint8Array.from(atob(data),c=>c.charCodeAt(0));
      const align=gl.getParameter(gl.UNPACK_ALIGNMENT);
      gl.pixelStorei(gl.UNPACK_ALIGNMENT,1);
      gl.texImage2D(gl.TEXTURE_2D,0,gl.LUMINANCE_ALPHA,field.width,field.height,0,gl.LUMINANCE_ALPHA,gl.UNSIGNED_BYTE,bytes);
      gl.pixelStorei(gl.UNPACK_ALIGNMENT,align);
      this.flows.set(key,texture);
    }
  }
  private texture(){
    const gl=this.gl,tex=gl.createTexture()!;
    gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,tex);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
    return tex;
  }
  render(weight:number,draw:(incoming:boolean|null)=>void,registration:Registration|undefined,matrix:Float32Array,drawLayer:(layer:'under'|'over'|'outgoing'|'incoming')=>void){
    const gl=this.gl,loc=this.uniforms;
    const width=gl.drawingBufferWidth,height=gl.drawingBufferHeight;
    if(width!==this.width||height!==this.height){
      gl.activeTexture(gl.TEXTURE0);
      for(const texture of this.frames){
        gl.bindTexture(gl.TEXTURE_2D,texture);
        gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,width,height,0,gl.RGBA,gl.UNSIGNED_BYTE,null);
      }
      this.width=width;this.height=height;
    }
    const clear=gl.getParameter(gl.COLOR_CLEAR_VALUE) as Float32Array;
    for(let i=0;i<2;i++){
      if(registration)gl.clearColor(0,0,0,0);
      else gl.clearColor(clear[0],clear[1],clear[2],clear[3]);
      gl.clear(gl.COLOR_BUFFER_BIT);
      if(registration)drawLayer(i===0?'outgoing':'incoming');
      else draw(i===1);
      gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,this.frames[i]);
      gl.copyTexSubImage2D(gl.TEXTURE_2D,0,0,0,0,0,width,height);
    }
    if(registration){
      gl.clearColor(clear[0],clear[1],clear[2],clear[3]);gl.clear(gl.COLOR_BUFFER_BIT);
      drawLayer('under');
    }
    gl.disable(gl.DEPTH_TEST);gl.disable(gl.STENCIL_TEST);gl.disable(gl.CULL_FACE);gl.disable(gl.SCISSOR_TEST);
    if(registration){gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);}
    else gl.disable(gl.BLEND);
    gl.useProgram(this.program);
    const textures=[...this.frames,this.flows.get(registration?.key??'chin')!];
    ['oldPose','newPose','flow'].forEach((name,i)=>{
      gl.activeTexture(gl.TEXTURE0+i);gl.bindTexture(gl.TEXTURE_2D,textures[i]);gl.uniform1i(loc[name],i);
    });
    gl.uniform1f(loc.weight,weight);gl.uniform1f(loc.registered,Number(Boolean(registration)));
    if(registration){
      const [o,u,v]=registration.basis.map(([x,y])=>[(1+matrix[0]*x+matrix[4]*y+matrix[12])/2,(1+matrix[1]*x+matrix[5]*y+matrix[13])/2]);
      gl.uniform2f(loc.wrist,o[0],o[1]);gl.uniform2f(loc.along,u[0]-o[0],u[1]-o[1]);
      gl.uniform2f(loc.across,v[0]-o[0],v[1]-o[1]);
      gl.uniform2fv(loc.gridOrigin,field.origin);gl.uniform2f(loc.gridSize,field.width,field.height);gl.uniform1f(loc.spacing,field.spacing);
    }
    gl.bindBuffer(gl.ARRAY_BUFFER,this.buffer);gl.enableVertexAttribArray(this.position);
    gl.vertexAttribPointer(this.position,2,gl.FLOAT,false,0,0);gl.drawArrays(gl.TRIANGLES,0,3);
    gl.disableVertexAttribArray(this.position);gl.activeTexture(gl.TEXTURE0);
    gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
    if(registration)drawLayer('over');
  }
  dispose(){
    for(const texture of [...this.frames,...this.flows.values()])this.gl.deleteTexture(texture);
    this.gl.deleteBuffer(this.buffer);this.gl.deleteProgram(this.program);
  }
}
