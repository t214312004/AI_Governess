"""Restore the approved v11 face objects in a PSD2Live v3.6.7 gesture checkpoint."""
import hashlib
import json
import struct
import zipfile


def project_rig(project):
    index, = [name for name in project.namelist() if name.startswith('rig/revisions/')]
    rig = json.loads(project.read(index))
    header = rig['header']
    if (header['format'], header['version'], header['build']) != ('psd2live-authored-rig', 1, '3.6.7'):
        raise ValueError('The authored rig format does not match PSD2Live v3.6.7')
    return index, rig


def object_path(digest):
    return f'rig/objects/{digest}.bin'


def object_ids(project, kind, digests):
    result = {}
    for digest in digests:
        data = project.read(object_path(digest))
        if data[:8] != b'PRIO\0\0\0\6' or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f'Invalid authored rig object {digest}')
        offset = 12 if kind == 'meshes' else 16
        size, = struct.unpack_from('>I', data, offset)
        identifier = data[offset + 4:offset + 4 + size].decode('utf-8')
        if identifier in result:
            raise ValueError(f'Duplicate rig ID: {identifier}')
        result[identifier] = digest
    return result


def registered_uvs(data, native, tile):
    """Translate packed-atlas UVs in a v3.6.7 mesh, preserving all keyforms."""
    old_page,new_page,dx,dy=tile
    pos = 12
    for _ in range(2):  # identifier and name
        pos += 4 + struct.unpack_from('>I', data, pos)[0]
    if data[pos]:  # optional parent identifier
        pos += 4 + struct.unpack_from('>I', data, pos+1)[0]
    pos += 15
    count, = struct.unpack_from('>I', data, pos)
    pos += 4 + 4 * count
    if count % 2 or count == 0 or struct.unpack_from('>I', data, pos)[0] != count:
        raise ValueError('Unexpected vertex/UV layout')
    pos += 4
    # The object stores the four big-endian byte lanes of a float array separately.
    result = bytearray(data)
    for i in range(count):
        indices = [pos+i+lane*count for lane in range(4)]
        val, = struct.unpack('>f',bytes(data[j] for j in indices))
        for j,b in zip(indices,struct.pack('>f',val+(dy if i%2 else dx))):
            result[j] = b
    if old_page != new_page:
        # The PRIO mesh also carries the Cubism texture index. Validate the
        # native re-export before taking that field into the preserved geometry.
        end=pos+4*count
        if len(native)!=len(data) or native[:pos]!=data[:pos]:
            raise ValueError('Repacked mesh changed its topology')
        changed=[j for j in range(end,len(data)) if native[j]!=data[j]]
        if len(changed)!=1:
            raise ValueError('Ambiguous texture-page field in native mesh')
        j=changed[0]
        if (int.from_bytes(data[j-3:j+1]),int.from_bytes(native[j-3:j+1]))!=(old_page,new_page):
            raise ValueError('Unexpected native texture index')
        result[j]=native[j]
    return bytes(result)


def preserve_face(baseline, draft, output, edited_meshes=(), atlas=None):
    with zipfile.ZipFile(baseline) as original, zipfile.ZipFile(draft) as working:
        _, face = project_rig(original)
        checkpoint, gesture = project_rig(working)
        updates = {}
        tiles = {}
        if atlas:
            before, after = (atlas[k] for k in ('before','after'))
            if before['budget'] != after['budget']:
                raise ValueError('Texture budget changed')
            page_size=after['budget']['page_size']
            lookup={t['layer_id']:t for t in after['tiles']}
            for old in before['tiles']:
                new_tile=lookup[old['layer_id']]
                if any(old[k]!=new_tile[k] for k in ('width','height','scale_x','scale_y','rotation')):
                    raise ValueError('Only atlas translations are supported')
                tiles[old['layer_id']]=(old['page'],new_tile['page'],
                     (new_tile['x']-old['x'])/page_size,(new_tile['y']-old['y'])/page_size)
        for kind in ('meshes', 'deformers'):
            approved = object_ids(original, kind, face[kind])
            new = object_ids(working, kind, gesture[kind])
            if approved.keys() - new.keys():
                raise ValueError(f'Gesture draft is missing original {kind}')
            if kind == 'meshes':
                for identifier in edited_meshes:
                    del approved[identifier]
                for identifier,digest in list(approved.items()):
                    tile=tiles.get(face['header']['layers'][identifier])
                    if tile and (any(tile[2:]) or tile[0]!=tile[1]):
                        data=registered_uvs(original.read(object_path(digest)),
                                            working.read(object_path(new[identifier])),tile)
                        registered=hashlib.sha256(data).hexdigest()
                        approved[identifier]=registered
                        updates[object_path(registered)]=data
            new.update(approved)
            gesture[kind] = list(new.values())
            for digest in approved.values():
                path = object_path(digest)
                if path not in working.namelist() and path not in updates:
                    updates[path] = original.read(path)
        for key in ('pages', 'layers'):
            for identifier, value in face['header'][key].items():
                if gesture['header'][key][identifier] != value:
                    if key=='pages' and atlas:
                        tile=tiles[face['header']['layers'][identifier]]
                        if (value,gesture['header'][key][identifier]) == tile[:2]:
                            continue
                    raise ValueError(f'Gesture draft changed the face atlas binding for {identifier}')
        gesture['header']['bounds'].update(face['header']['bounds'])
        updates[checkpoint] = json.dumps(gesture, separators=(',', ':')).encode()

        manifest = json.loads(working.read('manifest.json'))
        manifest['files'].update({path: hashlib.sha256(data).hexdigest() for path, data in updates.items()})
        with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED, compresslevel=2) as merged:
            for name in working.namelist():
                if name != 'manifest.json' and name not in updates:
                    merged.writestr(name, working.read(name))
            for name, data in updates.items():
                merged.writestr(name, data)
            merged.writestr('manifest.json', json.dumps(manifest, separators=(',', ':')))
