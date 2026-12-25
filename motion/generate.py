"""Merge actions and construct a pair of player-only SATs from installed game data."""
from pathlib import Path
import hashlib, struct
import numpy as np
from .archive import REF, crc, refs
from .retarget import Rig, Transfer, block, chunk, clip, form, nodes, parse


def verify_donor(get, clips):
    """Identify the supported donor by the 831 resources read, independent of packaging."""
    keys = clips | {'appearance/lat/hk77_player.lat', 'appearance/skeleton/hk77_player.skt'}
    digest = hashlib.sha256()
    for key in sorted(keys):
        digest.update(key.encode('ascii') + bytes(1) + hashlib.sha256(get(key)).digest())
    if len(keys) != 831 or digest.hexdigest() != '25d16c3441951889f7b795562cfae98439148decffd3e518b2b66b11c6a1b0a5':
        raise ValueError("Unexpected donor motion data. Use Tamamo-no-Bae's 2026-12-21 native client pack.")
LAT = 'appearance/lat/of_ewok_player.lat'
RIG = 'appearance/skeleton/ewok.skt'
ASH = 'appearance/ash/all_b.ash'
PATH = 'appearance/animation/'
MASK = 'appearance/mask/'


def actions(data, duplicates=False):
    """Preserve complete animation trees, including selection rules and transitions."""
    (kind, info), *rows = parse(data, b'LATT', b'0000')
    assert kind == b'INFO' and info[:-2] == ASH.encode() + b'\x00' and (len(rows) == int.from_bytes(info[-2:], 'little'))
    result = {}
    for t, row in rows:
        kind, v = next(nodes(row))
        label = v[:-1].decode().lower()
        assert t == b'ANIM' and kind == b'INFO' and (v[-1] == 0)
        assert duplicates or label not in result
        result[label] = row
    return result


def rewrite(b, rename):
    out = []
    for tag, value in nodes_raw(b):
        if tag == b'FORM':
            out.append(form(value[:4], rewrite(value[4:], rename)))
        else:
            if b'appearance/' in value:
                value = REF.sub(lambda m: rename(m[0].decode()).encode(), value)
            out.append(chunk(tag, value))
    return b''.join(out)


def nodes_raw(b):
    p = 0
    while p < len(b):
        tag, n = struct.unpack_from('>4sI', b, p)
        value = b[p + 8:p + 8 + n]
        assert len(value) == n
        yield (tag, value)
        p += 8 + n


def mask_data(k, dst, read):
    """Translate four stock humanoid rider and upper-body masks to Ewok joint names."""
    (kind, info), = parse(read(k), b'XFMS', b'0000')
    assert kind == b'INGR'
    aliases = {
        'root': 'root',
        'neck': 'neck',
        'head': 'head',
        'spine1': 'spine1_joint',
        'spine2': 'spine2_joint',
        'spine3': 'spine2_joint',
        'hold_r': 'hold_r',
        'hold_l': 'l_wrist',
    }
    for s in ['l', 'r']:
        for a, b in [
            ('thigh', 'thigh'), ('shin', 'knee'), ('ankle', 'ankle'),
            ('toe', 'toes'), ('clav', 'clav'), ('arm', 'shoulder'),
            ('forearm', 'elbow'), ('ulna', 'elbow'), ('wrist', 'wrist'),
            ('index01', 'index1'), ('index02', 'index2'), ('ring01', 'pinky1'),
            ('ring02', 'pinky2'), ('thumb01', 'thumb1'), ('thumb02', 'thumb2'),
        ]:
            aliases[s + a] = s + '_' + b
    names = {aliases[s] for s in info[2:-1].decode().split('\x00')}
    assert names <= set(dst.names)
    return block(b'XFMS', chunk(b'INGR',
        struct.pack('<H', len(names)) + b''.join((n.encode() + b'\x00' for n in sorted(names, key=crc)))))


def generate(game, donor):
    """Keep every original Ewok action, adding only missing player movements."""
    base = game.keys()
    read = game.read
    get = donor.read
    hkRig = Rig(get('appearance/skeleton/hk77_player.skt'))
    ewRig = Rig(read(RIG))
    transfer = Transfer(hkRig, ewRig)
    neutral = np.tile([1.0, 0.0, 0.0, 0.0], (hkRig.n, 2, 1))
    assert np.max(np.abs(transfer.convert(neutral, True)[:, :, 1:])) < 1e-06
    assert {'head', 'hold_r', 'root'} <= set(ewRig.names)
    original = actions(read('appearance/lat/ewok.lat'))
    comparison = actions(read('appearance/lat/all_m.lat'), True)
    provider = actions(get('appearance/lat/hk77_player.lat'))
    missing = set(comparison) - set(original)
    assert (len(comparison), len(original), len(missing)) == (911, 355, 564), 'Unexpected stock LAT action counts'
    merged = dict(original)
    assets = {}
    totalFrames = 0
    clips = {}
    layers = {}
    special = {
        'battle_droid_idl_stand_look_left': 'ewok_std_look_left',
        'battle_droid_idl_stand_look_right': 'ewok_std_look_right',
        'battle_droid_emt_greet': 'hkp_all_b_emt_salute2',
        'battle_droid_loc_run': 'ewok_loc_run',
        'battle_droid_std_kneel_to_stand': 'ewok_cbt_pistol_kneeling_ready_to_pistol_standing_ready',
        'battle_droid_std_stand_to_kneel': 'ewok_cbt_pistol_standing_ready_to_pistol_kneeling_ready',
    }
    exceptions = {}
    skipped = []
    for label in sorted(missing):
        if label.startswith('emt_undead_'):
            skipped.append(label)
            continue
        if label == 'trn_rea_get_hit_heavy_forward':
            template = provider['trn_rea_get_hit_heavy_backward']
            first, *rest = nodes_raw(template)
            assert len(rest) == 1 and rest[0][0] == b'FORM'
            template = chunk(b'INFO', label.encode() + b'\x00') + chunk(*rest[0])
        else:
            template = provider[label]

        def rename(k):
            if k.startswith(MASK):
                dest = MASK + 'of_ewok_' + Path(k).name
                if dest not in assets:
                    assets[dest] = mask_data(k, ewRig, read)
                return dest
            assert k.startswith(PATH) and k.endswith('.ans'), k
            name = Path(k).stem
            if label == 'trn_rea_get_hit_heavy_forward':
                name = 'hkp_all_b_rea_get_hit_heavy_front_high'
            elif name == 'battle_droid_cbt_attack_melee_light':
                name = 'hkp_all_b_cbt_sword_1h_prone_block_middle' if label == 'unarmed_prone_block' else 'ewok_cbt_attack_melee'
            else:
                name = special.get(name, name)
            if name != Path(k).stem:
                exceptions[label] = name
            source = PATH + name + '.ans'
            if name.startswith('ewok_'):
                assert source in base
                return source
            assert name.startswith('hkp_'), name
            dest = PATH + 'ofew_' + name[4:] + '.ans'
            additive = 'add' in label.split('_')
            assert layers.setdefault(dest, additive) == additive
            clips[dest] = source
            return dest
        merged[label] = rewrite(template, rename)
    assert len(skipped) == 7 and len(merged) == 912
    assert len(clips) == 829 and sum(layers.values()) == 5, 'Unexpected HK-77 clip set'
    verify_donor(get, set(clips.values()))
    for index, (dest, source) in enumerate(sorted(clips.items()), 1):
        result, frames = clip(get(source), transfer, layers[dest])
        totalFrames += frames
        assets[dest] = result
        if index % 100 == 0:
            print(f'Retargeted {index}/{len(clips)} clips', flush=True)
    assert totalFrames == 118120
    info = chunk(b'INFO', ASH.encode() + b'\x00' + struct.pack('<H', len(merged)))
    assets[LAT] = block(b'LATT', info + b''.join((form(b'ANIM', merged[label]) for label in sorted(merged, key=crc))))
    assert actions(assets[LAT]) == merged
    for k, v in original.items():
        assert merged[k] == v
    allrefs = refs(assets[LAT])
    assert set(clips) <= allrefs and (not allrefs - assets.keys() - base)
    assert all((k.startswith((PATH + 'ofew_', PATH + 'ewok_', MASK + 'of_ewok_', ASH)) for k in allrefs))
    for kind in 'mf':
        sat = f'appearance/of_ewok_player_{kind}.sat'
        mesh = f'appearance/mesh/ewok_{kind}.lmg'
        assets[sat] = block(b'SMAT',
            chunk(b'INFO', struct.pack('<iiB', 1, 1, 1))
            + chunk(b'MSGN', mesh.encode() + b'\x00')
            + chunk(b'SKTI', RIG.encode() + b'\x00\x00')
            + chunk(b'LATX', b'\x01\x00' + RIG.encode() + b'\x00' + LAT.encode() + b'\x00'),
            b'0003',
        )
        assert refs(assets[sat]) == {mesh, RIG, LAT}
        assert len(refs(read(mesh))) == 4 and refs(read(mesh)) <= base
    assert not assets.keys() & base, 'Existing player resources collide with generated files'
    return assets
