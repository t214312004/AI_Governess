"""Fit the two registered hand sprites into the existing continuous wrist materials."""
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt, map_coordinates

lab = Path(__file__).resolve().parents[1]
library = lab / 'authoring/standard-hands'
clasp = lab / 'authoring/gesture-g2e'
idle = lab / 'authoring/gesture-g2d'
output = library / 'clasp-materials'
output.mkdir(exist_ok=True)
poses = json.loads((library / 'source-poses.json').read_text(encoding='utf8'))
rects = json.loads((clasp / 'parts.json').read_text())
rects.update(json.loads((idle / 'parts.json').read_text()))
rects.update(json.loads((clasp / 'inbetween-parts.json').read_text()))


def read(path):
    rgba = np.asarray(Image.open(path).convert('RGBA'), dtype=float) / 255
    rgba[:, :, :3] *= rgba[:, :, 3:]
    return rgba


def sample(rgba, x, y):
    return np.stack([map_coordinates(plane, [y,x], order=1) for plane in rgba.transpose(2,0,1)], axis=-1)


def smooth(start,end,x):
    f = np.clip((x-start)/(end-start),0,1)
    return f*f*(3-2*f)


def coordinates(name):
    r = rects[name]
    y,x = np.mgrid[:r['height'], :r['width']]
    return x+r['left']+600, y+r['top']


def from_canvas(rgba, name, x, y):
    r = rects[name]
    return sample(rgba, x-r['left']-600, y-r['top'])


def save(name,rgba):
    alpha = rgba[:,:,3:]
    result = np.dstack((rgba[:,:,:3]/np.maximum(alpha,1e-8),alpha))
    Image.fromarray(np.rint(255*np.clip(result,0,1)).astype('uint8')).save(output/(name+'.png'))


for row,name,rest in [(poses[0],'ClaspLiftSkin','IdleHandFront'),
                      (poses[1],'ClaspSupportRelease','IdleHandBack')]:
    base = read(clasp/(name+'.png'))
    sprite = read(library/'sprites'/(row['id']+'-'+row['side']+'.png'))
    wx,wy = row['wrist']
    axis = np.array(row['palmAxis'])/np.linalg.norm(row['palmAxis'])
    x,y = coordinates(name)
    u = (x-wx)*axis[0]+(y-wy)*axis[1]
    v = -(x-wx)*axis[1]+(y-wy)*axis[0]
    # Put both skin edges on one stroke before blending the wrist colours.
    # The correction decays before the knuckles; fingers use the sprite at 1:1.
    columns,rows = np.meshgrid(np.arange(121),np.arange(-160,161))
    dx,dy = columns*axis[0]-rows*axis[1],columns*axis[1]+rows*axis[0]
    def edges(image):
        inside = image[:,:,3]>.5
        if not inside.any(axis=0).all():
            raise ValueError('Incomplete wrist section in '+name)
        return [np.interp(u,columns[0],edge) for edge in
                (-160+inside.argmax(axis=0),160-inside[::-1].argmax(axis=0))]
    lo,hi = edges(from_canvas(base,name,wx+dx,wy+dy))
    new_lo,new_hi = edges(sample(sprite,384+dx,384+dy))
    correction = 1-smooth(50,115,u)
    shift = new_lo+(v-lo)*(new_hi-new_lo)/(hi-lo)-v
    mapped_v = v+correction*shift
    new = sample(sprite,384+u*axis[0]-mapped_v*axis[1],384+u*axis[1]+mapped_v*axis[0])
    # Keep the original wrist contour in the overlap. Retain its narrow ink
    # boundary on the upper fingers, where the model geometry hugs the line.
    dist = distance_transform_edt(base[:,:,3]>.5)
    keep_edge = smooth(2,9,dist)
    if name == 'ClaspSupportRelease':
        # Farther down the released hand the old perimeter includes a sliver
        # of the other sleeve. The standalone lower hand supplies this outline.
        keep_edge += (1-keep_edge)*smooth(70,115,u)
    gain = smooth(0,45,u)*keep_edge
    merged = base*(1-gain[:,:,None])+new*gain[:,:,None]
    save(name,merged)
    rx,ry = coordinates(rest)
    save(rest,from_canvas(merged,name,rx,ry))
    if name == 'ClaspSupportRelease':
        # The intermediate pose follows the same fixed-radius finger curl
        # as the original cup-half art. Invert that rotation to sample it.
        hx,hy = coordinates('ClaspCupHalf')
        ru = (hx-wx)*axis[0]+(hy-wy)*axis[1]-153
        rv = -(hx-wx)*axis[1]+(hy-wy)*axis[0]-14
        radius = np.hypot(ru,rv)
        dst_angle = np.arctan2(rv,ru)
        angle = dst_angle
        for _ in range(16):
            angle = dst_angle-.36*smooth(-10,31,radius*np.cos(angle))
        pu,pv = 153+radius*np.cos(angle),14+radius*np.sin(angle)
        half = from_canvas(merged,name,wx+pu*axis[0]-pv*axis[1],wy+pu*axis[1]+pv*axis[0])
        save('ClaspCupHalf',half)
