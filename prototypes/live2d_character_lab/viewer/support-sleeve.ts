// Source-pixel outline of the visible left sleeve in speaking_3. The ear,
// bodice and hand lie outside it. The transparent outer edge comes from the PNG.
const outline = [
  [1277,731],[1340,743],[1433,765],[1510,790],[1510,1360],[1450,1352],
  [1425,1360],[1405,1366],[1380,1372],[1355,1376],[1325,1380],[1295,1384],
  [1265,1387],[1235,1390],[1200,1394],[1194,1393],[1188,1382],[1187,1365],
  [1185,1340],[1183,1312],[1179,1280],[1175,1253],[1175,1248],[1179,1245],
  [1190,1243],[1220,1239],[1250,1235],[1270,1231],[1290,1226],[1310,1217],
  [1337,1211],[1337,1200],[1338,1191],[1342,1182],[1345,1175],[1343,1162],
  [1342,1145],[1341,1130],[1345,1080],[1350,1030],
  [1349,990],[1345,975],[1333,948],[1315,917],[1298,893],[1282,863],
  [1274,830],[1274,770],
];
type Arm = {shoulder:number[]; elbow:number[]; wrist:number[]};
const origin=[1030,700], width=500,height=730;
const step=16;
const smooth = (a:number,b:number,y:number) => {
  const t = Math.max(0,Math.min(1,(y-a)/(b-a)));
  return t*t*(3-2*t);
};

export function makeSupportSleeve(source:HTMLImageElement,yoke:HTMLImageElement,yokeOrigin:number[],rest:Arm) {
  const material=document.createElement('canvas');
  material.width=width;material.height=height;
  const paint=material.getContext('2d')!;
  paint.save();paint.translate(-origin[0],-origin[1]);paint.beginPath();
  outline.forEach(([x,y],i)=>i?paint.lineTo(x,y):paint.moveTo(x,y));
  paint.closePath();paint.clip();paint.drawImage(source,0,0);paint.restore();
  // Reuse the shoulder cap cut with SharedTorso. The neckline belongs to
  // this registered pair even when the elbow moves below it.
  const cap=document.createElement('canvas');cap.width=width;cap.height=height;
  const top=cap.getContext('2d')!;
  top.drawImage(yoke,yokeOrigin[0]-origin[0],yokeOrigin[1]-origin[1]);
  const mask=document.createElement('canvas');mask.width=width;mask.height=height;
  const m=mask.getContext('2d')!;
  const fade=m.createLinearGradient(0,806-origin[1],0,857-origin[1]);
  fade.addColorStop(0,'white');fade.addColorStop(1,'transparent');
  m.fillStyle=fade;m.fillRect(0,0,width,height);
  const collar=m.createLinearGradient(1290-origin[0],0,1320-origin[0],0);
  collar.addColorStop(0,'white');collar.addColorStop(1,'transparent');
  m.globalCompositeOperation='destination-in';m.fillStyle=collar;m.fillRect(0,0,width,height);
  top.globalCompositeOperation='destination-in';top.drawImage(mask,0,0);
  paint.globalCompositeOperation='destination-out';paint.drawImage(mask,0,0);
  paint.globalCompositeOperation='lighter';paint.drawImage(cap,0,0);

  const layer=document.createElement('canvas');
  layer.width=width;layer.height=height;
  const gl=layer.getContext('webgl',{alpha:true,premultipliedAlpha:true,antialias:false});
  if(!gl) return null;
  const program=gl.createProgram()!;
  for(const [type,code] of [
    [gl.VERTEX_SHADER,'attribute vec2 position,uv; varying vec2 tex; void main(){tex=uv;gl_Position=vec4(position,0.,1.);}'],
    [gl.FRAGMENT_SHADER,'precision mediump float; varying vec2 tex; uniform sampler2D fabric; void main(){gl_FragColor=texture2D(fabric,tex);}'],
  ] as const) {
    const shader=gl.createShader(type)!;gl.shaderSource(shader,code);gl.compileShader(shader);
    if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader) || 'sleeve shader');
    gl.attachShader(program,shader);gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if(!gl.getProgramParameter(program,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program) || 'sleeve shader link');
  gl.useProgram(program);
  const cols=Math.ceil(width/step)+1,rows=Math.ceil(height/step)+1;
  const uv=new Float32Array(cols*rows*2),indices=[];
  for(let j=0;j<rows;j++) for(let i=0;i<cols;i++){
    const v=j*cols+i;
    uv[2*v]=Math.min(i*step,width)/width;uv[2*v+1]=Math.min(j*step,height)/height;
    if(i<cols-1 && j<rows-1) indices.push(v,v+1,v+cols,v+cols,v+1,v+cols+1);
  }
  const index=gl.createBuffer();gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,index);
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint16Array(indices),gl.STATIC_DRAW);
  const position=new Float32Array(uv.length);
  function attribute(name:string,data:Float32Array,usage:number){
    const buffer=gl!.createBuffer();gl!.bindBuffer(gl!.ARRAY_BUFFER,buffer);
    gl!.bufferData(gl!.ARRAY_BUFFER,data,usage);
    const id=gl!.getAttribLocation(program,name);gl!.enableVertexAttribArray(id);gl!.vertexAttribPointer(id,2,gl!.FLOAT,false,0,0);
    return buffer;
  }
  attribute('uv',uv,gl.STATIC_DRAW);
  const dynamic=attribute('position',position,gl.DYNAMIC_DRAW);
  gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,true);
  for(const id of [gl.TEXTURE_MAG_FILTER,gl.TEXTURE_MIN_FILTER]) gl.texParameteri(gl.TEXTURE_2D,id,gl.LINEAR);
  for(const id of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D,id,gl.CLAMP_TO_EDGE);
  gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,material);
  const basis=(a:number[],b:number[])=>Math.atan2(b[1]-a[1],b[0]-a[0]);
  const lower=basis(rest.elbow,rest.wrist);
  const cached=document.createElement('canvas');cached.width=width;cached.height=height;
  const copy=cached.getContext('2d')!;let last:Arm|undefined;
  return (ctx:CanvasRenderingContext2D,arm:Arm)=>{
    if(arm===last){ctx.drawImage(cached,origin[0],origin[1]);return;}
    const l=basis(arm.elbow,arm.wrist)-lower;
    const cl=Math.cos(l),sl=Math.sin(l);
    for(let k=0;k<uv.length;k+=2){
      const x=origin[0]+uv[k]*width,y=origin[1]+uv[k+1]*height;
      // The collar stays attached to the torso. Carry the elbow displacement
      // through the entire cloth span so the outer edge has no extra hinge.
      const shoulderWeight=smooth(805,945,y);
      const ux=x+shoulderWeight*(arm.shoulder[0]-rest.shoulder[0]);
      const uy=y+shoulderWeight*(arm.shoulder[1]-rest.shoulder[1]);
      const fx=x-rest.wrist[0],fy=y-rest.wrist[1];
      const lx=arm.wrist[0]+cl*fx-sl*fy,ly=arm.wrist[1]+sl*fx+cl*fy;
      const fold=smooth(rest.shoulder[1],1220,y);
      position[k]=2*(ux+fold*(lx-ux)-origin[0])/width-1;
      position[k+1]=1-2*(uy+fold*(ly-uy)-origin[1])/height;
    }
    gl.bindBuffer(gl.ARRAY_BUFFER,dynamic);gl.bufferSubData(gl.ARRAY_BUFFER,0,position);
    gl.clear(gl.COLOR_BUFFER_BIT);gl.drawElements(gl.TRIANGLES,indices.length,gl.UNSIGNED_SHORT,0);
    copy.clearRect(0,0,width,height);copy.drawImage(layer,0,0);last=arm;
    ctx.drawImage(cached,origin[0],origin[1]);
  };
}
