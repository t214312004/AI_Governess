"""Prepare reusable source-space layers for the standalone Cubism pose rig."""
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import distance_transform_edt, gaussian_filter, map_coordinates
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import maximum_flow

lab = Path(__file__).resolve().parents[1]
out = lab / 'authoring/seven-poses'
out.mkdir(exist_ok=True)
poses = json.loads((lab/'design/transition-endpoints.json').read_text(encoding='utf8'))
library = lab/'authoring/standard-hands/elbow-length'
art = json.loads((library/'registration.json').read_text())
parts = {}


def save(name, image, origin, **spec):
    box = image.getchannel('A').getbbox()
    image.crop(box).save(out/(name+'.png'))
    parts[name] = dict(x=origin[0]+box[0], y=origin[1]+box[1],
                       w=box[2]-box[0], h=box[3]-box[1], **spec)


for name, folder, src, side, order in [
    ('SharedTorso','gesture-g2d','SharedTorso','',0),
    ('UpperR','gesture-g2e','ClaspUpperActive','right',4),
]:
    directory = lab/'authoring'/folder
    rect = json.loads((directory/'parts.json').read_text())[src]
    im=Image.open(directory/(src+'.png')).convert('RGBA')
    if name=='SharedTorso':
        # Carry the coat's blue interior into the previously occluded side
        # margins. The legacy torso contains pieces of the black sleeve edge.
        values=np.array(im);height,width=values.shape[:2]
        xs=np.arange(width)
        for row in range(162,568):
            y=rect['top']+row
            mix=np.clip(min((y-892)/50,(1298-y)/55),0,1)
            source_row=values[row].copy()
            occupied=np.flatnonzero(source_row[:,3]>150)
            for i,sign in ((occupied[0],1),(occupied[-1],-1)):
                dist=sign*(xs-i)
                border=(dist>=0)&(dist<31)
                w=(mix*np.clip((31-dist[border])/14,0,1))[:,None]
                color=source_row[i+sign*31,:3].astype(float)
                shade=(.84+.16*np.clip(dist[border]/20,0,1))[:,None]
                fabric=color*shade
                ink=np.clip(2.3-dist[border],0,1)[:,None]
                fabric=fabric*(1-ink)+np.array([57,61,65])*ink
                values[row,border,:3]=np.rint(source_row[border,:3]*(1-w)+fabric*w)
                values[row,border,3]=np.maximum(values[row,border,3],np.rint(mix*255).astype('uint8'))
        im=Image.fromarray(values)
    save(name, im,
         (600+rect['left'],rect['top']), side=side,order=order)

for row in art:
    code = row['id'][:2]
    if code == '06':
        continue  # Same left fist as 10.
    image = Image.open(library/row['texture']).convert('RGBA')
    wrist = row['sourceWrist']
    origin = (round(wrist[0])-768,round(wrist[1])-768)
    if code=='10':
        # The three poses expose different amounts of the same forearm. Carry
        # the skin under the cuff, in material space, before rigging the cloth.
        values = np.array(image)
        x = round(1155-origin[0])
        skin = values[:,x].copy()
        keep = np.zeros_like(skin[:,3])
        keep[round(1245-origin[1]):round(1363-origin[1])]=255
        skin[:,3] = np.minimum(skin[:,3],keep)
        values[:,x:,:]=0
        for col in range(x,min(image.width,x+184)):
            values[:,col] = skin
        image=Image.fromarray(values)
    elif code not in ('01','02'):
        # Only the hand/skin goes on the rigid distal bone. The complete sleeve
        # is a separate continuous mesh and covers the proximal cut.
        dx,dy=np.subtract(row['sourceElbow'],wrist)
        yy,xx=np.ogrid[:image.height,:image.width]
        along=((xx-768)*dx+(yy-768)*dy)/(dx*dx+dy*dy)
        start={'03':.36,'04':.10,'05':.31,'07':.30,'08':.29,'09':.32,'11':.36,'12':.29}[code]
        values=np.array(image)
        rows,cols=np.nonzero((along>start)&(along<start+.37)&(np.abs((xx-768)*dy-(yy-768)*dx)<85*np.hypot(dx,dy)))
        t=along[rows,cols]-start
        sample=[rows-t*dy,cols-t*dx]
        section=np.column_stack([map_coordinates(values[:,:,j],sample,order=1) for j in range(4)])
        values[along>start]=0;values[rows,cols]=section
        image=Image.fromarray(values)
    save('Hand'+code,image,origin,side=row['side'],order=884 if row['side']=='right' else 878,
         wrist=wrist,elbow=row['sourceElbow'])

# A single sleeve, including the elbow crease and cuff, reused in all three
# fist poses. The skin underneath and the opening of the sleeve can move apart.
source = lab.parents[1]/'ai_voice_assistant/assets/states/layers/speaking_3.png'
im=Image.open(source).convert('RGBA')
outline=[(1277,731),(1340,743),(1433,765),(1510,790),(1510,1360),(1450,1352),
 (1425,1360),(1405,1366),(1380,1372),(1355,1376),(1325,1380),(1295,1384),
 (1265,1387),(1235,1390),(1200,1394),(1194,1393),(1188,1382),(1187,1365),
 (1185,1340),(1183,1312),(1179,1280),(1175,1253),(1175,1248),(1179,1245),
 (1190,1243),(1220,1239),(1250,1235),(1270,1231),(1290,1226),(1310,1217),
 (1325,1212),(1337,1211),(1337,1200),(1338,1191),(1342,1182),(1345,1175),
 (1343,1162),(1342,1145),(1341,1130),(1345,1080),(1350,1030),(1349,990),
 (1345,975),(1333,948),(1315,917),(1298,893),(1282,863),(1274,830),(1274,770)]
mask=Image.new('L',im.size)
ImageDraw.Draw(mask).polygon(outline,fill=255)
im.putalpha(Image.fromarray(np.minimum(np.array(im.getchannel('A')),np.array(mask))))
save('FistSleeve',im,(0,0),side='left',order=880)


def sleeve(name,frame,outline,side,order):
    # Snap a narrow band around the traced seam to source ink. Outside that
    # band the traced ownership is fixed; untouched transparent pixels stay so.
    im=Image.open(source.with_name(frame+'.png')).convert('RGBA')
    x0=min(x for x,y in outline)-20;y0=min(y for x,y in outline)-20
    x1=max(x for x,y in outline)+20;y1=max(y for x,y in outline)+20
    im=im.crop((x0,y0,x1,y1))
    matte=Image.new('L',im.size)
    ImageDraw.Draw(matte).polygon([(x-x0,y-y0) for x,y in outline],fill=255)
    inside=np.array(matte)>0
    distance=distance_transform_edt(inside)-distance_transform_edt(~inside)
    band=np.abs(distance)<14
    yy,xx=np.nonzero(band)
    ids=np.full(inside.shape,-1,int);ids[yy,xx]=np.arange(len(yy))
    start,end=len(yy),len(yy)+1
    fg=np.maximum(distance[band],0)*1.2;bg=np.maximum(-distance[band],0)*1.2
    rgb=np.array(im,dtype=float)
    rgb[:,:,:3]=rgb[:,:,:3]*rgb[:,:,3:4]/255 + 225*(1-rgb[:,:,3:4]/255)
    rows=[];cols=[];caps=[]
    for dy,dx in ((1,0),(0,1),(-1,0),(0,-1)):
        ny=yy+dy;nx=xx+dx
        cost=2+700/(1+np.sum((rgb[yy,xx]-rgb[ny,nx])**2,axis=1)/120)
        edge=ids[ny,nx]
        fg+=np.where((edge<0)&inside[ny,nx],cost,0)
        bg+=np.where((edge<0)&~inside[ny,nx],cost,0)
        chosen=edge>=0
        rows.extend(ids[yy[chosen],xx[chosen]]);cols.extend(edge[chosen]);caps.extend(cost[chosen])
    rows.extend([start]*start);cols.extend(range(start));caps.extend(fg)
    rows.extend(range(start));cols.extend([end]*start);caps.extend(bg)
    graph=coo_matrix((np.maximum(1,np.rint(caps)).astype('int32'),(rows,cols)),shape=(end+1,end+1)).tocsr()
    residual=graph-maximum_flow(graph,start,end).flow
    from scipy.sparse.csgraph import breadth_first_order
    residual.data=(residual.data>0).astype('int32');residual.eliminate_zeros()
    reachable=breadth_first_order(residual,start,return_predecessors=False)
    cut=np.zeros(end+1,bool);cut[reachable]=True;inside[band]=cut[:start]
    alpha=np.array(im.getchannel('A'))
    inside|=(distance_transform_edt(alpha>10)<10)&(distance_transform_edt(~inside)<10)
    im.putalpha(Image.fromarray(np.where(inside,alpha,0).astype('uint8')))
    save(name,im,(x0,y0),side=side,order=order)


originals=lab/'authoring/gesture-g2d'
idle_parts=json.loads((originals/'parts.json').read_text())
for name,old,side,order in [('Hand01','IdleHandFront','right',884),('Hand02','IdleHandBack','left',878),
                            ('IdleSleeveR','IdleSleeveRight','right',881),('IdleSleeveL','IdleSleeveLeft','left',877)]:
    rect=idle_parts[old];meta=parts.get(name,{})
    image_dir=lab/'authoring/standard-hands/clasp-materials' if name.startswith('Hand') else originals
    save(name,Image.open(image_dir/(old+'.png')).convert('RGBA'),(rect['left']+600,rect['top']),
         side=side,order=order,**{k:meta[k] for k in ('wrist','elbow') if k in meta})

sleeve('EarSleeve','collecting_1',[(832,744),(875,738),(954,729),(956,795),(916,865),(869,900),
 (859,955),(854,1000),(855,1060),(838,1101),(805,1140),(772,1172),(725,1192),(686,1172),
 (660,1126),(640,1092),(645,1040),(662,998),(718,902),(759,829),(784,779),(817,754),
 (787,812),(768,851),(785,865),(824,886),(864,899),(877,900),(861,872),(875,829),(894,775)],
 'right',881)
sleeve('LongSleeve','collecting_1',[(1280,727),(1370,730),(1470,747),(1538,1000),(1560,1600),
 (1496,1589),(1441,1594),(1374,1584),(1367,1520),(1358,1450),(1351,1380),(1343,1320),
 (1342,1250),(1335,1180),(1331,1130),(1326,1100),(1323,988),(1313,929),(1290,883)],
 'left',880)
# Trace the visible cuff's outer ink. A colour cut alone favours the
# similarly coloured skin beneath the opening and clips the four-pixel rim.
info=parts['LongSleeve']
im=Image.open(out/'LongSleeve.png').convert('RGBA')
x0,y0=info['x'],info['y']
original=Image.open(source.with_name('collecting_1.png')).convert('RGBA')
raw=np.array(original.crop((x0,y0,x0+im.width,y0+im.height)))
yy,xx=np.indices((im.height,im.width));xx+=x0;yy+=y0
left=np.interp(yy,[1380,1420,1460,1500,1520,1535,1555,1575,1584,1595],
               [1348,1353,1358,1363,1366,1367,1370,1372,1373,1376])
bottom=np.interp(xx,[1368,1373,1378,1388,1403,1413,1433,1448,1463,1478,1493,1508,1513,1516],
                 [1576,1585,1589,1591,1595,1595,1595,1594,1592,1589,1585,1579,1576,1573])
cover=np.clip(xx-left+1,0,1)*np.clip(bottom-yy+.5,0,1)
raw[:,:,3]=np.rint(raw[:,:,3]*cover).astype('uint8')
values=np.array(im);values[yy>=1380]=raw[yy>=1380]
Image.fromarray(values).save(out/'LongSleeve.png')
sleeve('RaisedR','hot_listen_1',[(941,728),(963,722),(953,784),(933,827),(902,927),
 (893,1028),(936,995),(950,984),(952,1004),(971,1028),(1006,1050),(1026,1058),
 (1036,1044),(1047,1067),(1027,1117),(1007,1171),(981,1238),(958,1275),
 (926,1311),(897,1336),(855,1341),(815,1315),(785,1267),(761,1193),(754,1020),(759,873),(777,792),(797,758)],
 'right',881)
sleeve('TallR','speaking_1',[(810,1047),(827,1036),(827,1052),(847,1069),
 (876,1077),(901,1073),(918,1064),(919,1040),(938,1053),(939,1148),
 (950,1214),(948,1259),(924,1305),(891,1340),(856,1346),(819,1320),
 (790,1275),(783,1230),(787,1195),(798,1141),(803,1094)],'right',886)

def trim(name,allowed):
    info=parts[name];im=Image.open(out/(name+'.png')).convert('RGBA')
    y,x=np.ogrid[info['y']:info['y']+im.height,info['x']:info['x']+im.width]
    im.putalpha(Image.fromarray(np.where(allowed(x,y),np.array(im.getchannel('A')),0).astype('uint8')))
    save(name,im,(info['x'],info['y']),side=info['side'],order=info['order'])

trim('EarSleeve',lambda x,y:(y>=838)&((x<883)|(y>914)))
# The upper edge belongs to the moving skin; the long sliver on the
# torso side belongs to the jacket behind the arm.
info=parts['EarSleeve']
im=Image.open(out/'EarSleeve.png').convert('RGBA')
yy,xx=np.indices((im.height,im.width))
rim=np.interp(xx,[0,118,125,137,156,175,197,218,235],[0,0,2,14,29,40,50,58,63])
right=np.interp(yy,[0,62,122,169,218,250,278,305,329,351,360],
                [235,235,221,214,205,192,174,149,119,85,70])
keep=np.minimum(np.clip(yy-rim+2,0,1),np.clip(right-xx+2,0,1))
im.putalpha(Image.fromarray(np.rint(np.asarray(im.getchannel('A'))*keep).astype('uint8')))
im.save(out/'EarSleeve.png')
trim('RaisedR',lambda x,y:y<=1333)
info=parts['RaisedR'];im=Image.open(out/'RaisedR.png').convert('RGBA');arr=np.array(im)
back=Image.new('L',im.size)
polygon=[(849,845),(902,821),(952,806),(967,823),(948,898),(916,965),(889,1046),(870,1030)]
ImageDraw.Draw(back).polygon([(x-info['x'],y-info['y']) for x,y in polygon],fill=255)
extended=Image.new('L',im.size)
ImageDraw.Draw(extended).polygon([(x-info['x'],y-info['y']) for x,y in
    [(849,845),(902,821),(952,806),(967,823),(962,1005),(940,1080),(900,1115),(855,1100)]],fill=255)
yy,xx=np.indices((im.height,im.width));p=(xx+info['x'])+1j*(yy+info['y'])
safe=np.ones(p.shape,dtype=bool)
rest_cuff,rest_elbow=complex(990,1027),complex(857,1285)
for f,cuff,elbow in [('hot_listen_1',rest_cuff,rest_elbow),
        ('sending_1',complex(954,1011),complex(841,1279)),
        ('speaking_3',complex(937,1090),complex(811,1308))]:
    t=np.clip((p.imag-818)/157,0,1);t=t*t*(3-2*t)
    posed=p+(elbow+(p-rest_elbow)*(cuff-elbow)/(rest_cuff-rest_elbow)-p)*t
    pixels=np.array(Image.open(source.with_name(f+'.png')).convert('RGBA'))
    def is_cloth(z):
        sample=pixels[np.rint(z.imag).astype(int),np.rint(z.real).astype(int)].astype(int)
        return (sample[:,:,3]>150)&(sample[:,:,2]>sample[:,:,0]+8)
    safe &= is_cloth(posed)
    if f=='hot_listen_1':
        safe &= is_cloth(2224-posed.real+1j*posed.imag)
back=Image.fromarray(np.maximum(np.asarray(back),np.asarray(extended)*safe))
under=np.empty_like(arr)
# Extend interior blue tones behind the forearm. Averaging several nearby
# rows prevents a single crease from being copied across the exposed wedge.
rgb=arr[:,:,:3].astype(float)
blue=(arr[:,:,3]>230)&(rgb[:,:,0]>120)&(rgb[:,:,0]<222)&(rgb[:,:,2]>rgb[:,:,0]+12)
weights=gaussian_filter(blue.astype(float),18)
_,nearest=distance_transform_edt(weights<.08,return_indices=True)
for channel in range(3):
    smoothed=gaussian_filter(rgb[:,:,channel]*blue,18)/np.maximum(weights,1e-8)
    under[:,:,channel]=np.rint(smoothed[tuple(nearest)]).clip(0,255).astype('uint8')
under[:,:,3]=np.asarray(back)
Image.alpha_composite(Image.fromarray(under),im).save(out/'RaisedR.png')
for name in ('UpperR',):
    info=parts[name];im=Image.open(out/(name+'.png')).convert('RGBA')
    a=np.array(im);y=np.arange(im.height)[:,None]+info['y']
    # The bent front sleeve owns the outline below the overlap.
    a[:,:,3]=np.rint(a[:,:,3]*np.clip((1225-y)/64,0,1)).astype('uint8')
    save(name,Image.fromarray(a),(info['x'],info['y']),side=info['side'],order=info['order'])
for name in ('EarSleeve','RaisedR'):
    parts[name]['order']=886
info=parts['RaisedR'];im=Image.open(out/'RaisedR.png').convert('RGBA')
save('RaisedL',im.transpose(Image.Transpose.FLIP_LEFT_RIGHT),(2224-info['x']-im.width,info['y']),
     side='left',order=880)
(out/'parts.json').write_text(json.dumps(parts,indent=2)+'\n')
envelopes=lab/'.cache/seven-topology'
envelopes.mkdir(exist_ok=True)
for name,info in parts.items():
    # The mesh extends behind transparent ink. An opaque authoring envelope
    # gives the mesher a clean outer rectangle, including feathered sleeve tips.
    Image.new('RGBA',(info['w'],info['h']),'white').save(envelopes/(name+'.png'))
