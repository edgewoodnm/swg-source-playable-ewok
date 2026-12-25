"""Validate every transformed channel, references, model bindings and four sampled poses."""
import struct
from pathlib import Path
import numpy as np
from .retarget import Rig, channels, inv, mul, nodes, parse
from .archive import crc, refs as refs_for
from .generate import actions, LAT, MASK, PATH, RIG


def verify(game, d):
    """Read only generated appearance resources, excluding the separate portrait."""
    read = game.read
    models = [f'appearance/of_ewok_player_{s}.sat' for s in 'mf']
    assert len(d) == 836
    assert not d.keys() & game.keys()
    rig = Rig(read(RIG))
    old = actions(read('appearance/lat/ewok.lat'))
    human = actions(read('appearance/lat/all_m.lat'), True)
    current = actions(d[LAT])
    assert all((current[k] == row for k, row in old.items()))
    unmapped = sorted(set(human) - set(current))
    assert len(unmapped) == 7 and all((k.startswith('emt_undead_') for k in unmapped))
    assert not refs_for(d[LAT]) - game.keys() - d.keys()
    assert set(d) == refs_for(d[LAT]) - game.keys() | {LAT, *models}
    assert len(set(human) & set(current)) == 904 and len(current) == 912
    for m in models:
        refs = refs_for(d[m])
        assert RIG in refs and LAT in refs and (len(refs) == 3)
        assert f'appearance/mesh/ewok_{m[-5]}.lmg' in refs
        mesh, = refs - {LAT, RIG}
        assert len(refs_for(read(mesh))) == 4
        for lod in refs_for(read(mesh)):
            fields = dict(nodes(read(lod), 24))
            bones = fields[b'XFNM'].lower().rstrip(b'\x00').decode().split('\x00')
            assert set(bones) <= rig.ix.keys(), (lod, set(bones) - rig.ix.keys())
    masks = 0
    for k in d:
        if k.startswith(MASK):
            (tag, a), = parse(d[k], b'XFMS', b'0000')
            names = a[2:-1].decode().split('\x00')
            assert tag == b'INGR' and len(names) == int.from_bytes(a[:2], 'little')
            assert set(names) <= rig.ix.keys()
            masks += 1
    assert masks == 4
    fcount = 0
    count = 0
    heights = {}
    for k, v in d.items():
        if not k.endswith('.ans'):
            continue
        data = dict(parse(v, b'KFAT', b'0003'))
        fps, end, n, q, s, t, c = struct.unpack('<f6i', data[b'INFO'])
        assert n == q == rig.n and (s, t, c) == (0, 3, 1) and np.isfinite(fps) and (fps > 0)
        assert data[b'STRN'] == bytes(4)
        names = []
        indexes = set()
        for tag, x in nodes(data[b'XFRM']):
            key, p = x.split(b'\x00', 1)
            name = key.decode()
            flag, index, mask, *indices = struct.unpack('<biIiii', p)
            assert tag == b'XFIN' and flag == 1 and (name == rig.names[index])
            assert [mask, *indices] == ([56, 0, 1, 2] if name == 'root' else [0, 0, 0, 0])
            names.append(name)
            indexes.add(index)
        assert names == sorted(rig.names, key=crc) and len(indexes) == n
        Q = channels(data[b'AROT'], b'QCHN', 4, rig.n, end + 1)
        T = channels(data[b'ATRN'], b'CHNL', 1, 3, end + 1)[:, :, 0].T
        assert np.max(np.abs(np.linalg.norm(Q, axis=2) - 1)) < 1e-05
        count += 1
        fcount += end + 1
        if k not in {PATH + 'ofew_all_b_' + s + '.ans' for s in (
            'loc_standing_jump_up', 'idl_sitting_chair_idle', 'mnt_ride_speeder_bike', 'emt_salute2')}:
            continue
        world = rig.world(mul(mul(rig.post[:, None, :], Q), rig.pre[:, None, :]))
        pos = np.empty((n, end + 1, 3))
        pos[0] = T + rig.t[0]
        for i, p in enumerate(rig.parents):
            if i:
                rel = mul(mul(world[p], np.r_[0.0, rig.t[i]]), inv(world[p]))[:, 1:]
                assert np.max(np.abs(np.linalg.norm(rel, axis=1) - np.linalg.norm(rig.t[i]))) < 1e-05
                pos[i] = pos[p] + rel
        assert np.isfinite(pos).all()
        heights[Path(k).stem[11:]] = {
            j: [round(float(fn(pos[rig.ix[j], :, 1])), 3) for fn in [np.min, np.max]]
            for j in ('root', 'head', 'r_ankle', 'r_wrist', 'hold_r')
        }
    assert len(heights) == 4 and fcount == 118120 and (count == 829)
    assert heights['loc_standing_jump_up']['r_ankle'][1] - heights['loc_standing_jump_up']['r_ankle'][0] > 0.15
    assert heights['emt_salute2']['r_wrist'][1] > heights['emt_salute2']['head'][0]
    assert heights['idl_sitting_chair_idle']['head'][1] < heights['emt_salute2']['head'][0]
    for key in refs_for(d[LAT]) - d.keys():
        if not read(key):
            raise ValueError(f'Missing stock action dependency: {key}')
    return dict(clips=count, frames=fcount, actions=len(current),
        referenceMatches=len(set(current) & set(human)), unmapped=unmapped,
        masks=masks, models=2, levelsPerModel=4, heights=heights)
