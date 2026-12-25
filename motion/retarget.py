"""Ewok motion math and little-endian SWG channels inside big-endian IFF chunks."""
import struct
import numpy as np
from .archive import crc


def nodes(d, p=0):
    while p < len(d):
        t, n = struct.unpack_from('>4sI', d, p)
        q = d[p + 8:p + 8 + n]
        assert len(q) == n and (t != b'FORM' or n >= 4)
        yield ((q[:4], q[4:]) if t == b'FORM' else (t, q))
        p += 8 + n


def chunk(t, d):
    return t + struct.pack('>I', len(d)) + d


def form(t, d):
    return chunk(b'FORM', t + d)


def parse(data, tag, version):
    (head, part), = nodes(data)
    (v, body), = nodes(part)
    assert head == tag and v == version
    return list(nodes(body))


def block(tag, body, v=b'0000'):
    return form(tag, form(v, body))


def unit(a):
    length = np.linalg.norm(a, axis=-1, keepdims=True)
    assert (length > 1e-08).all()
    return a / length


def mul(x, y):
    a, b, c, d = np.moveaxis(x, -1, 0)
    e, f, g, h = np.moveaxis(y, -1, 0)
    return np.stack([
        a * e - b * f - c * g - d * h,
        a * f + b * e + c * h - d * g,
        a * g + c * e + d * f - b * h,
        a * h + d * e + b * g - c * f,
    ], axis=-1)


def inv(x):
    return x * np.array([1.0, -1.0, -1.0, -1.0])


def turn(x, y):
    x, y = (unit(x), unit(y))
    return unit(np.r_[1.0 + x @ y, np.cross(x, y)])


def rotate(q, x):
    return mul(mul(q, np.r_[0.0, x]), inv(q))[1:]


class Rig:
    """Read the LOD0 bind pose in parent order, with scalar-first quaternions."""

    def __init__(self, data):
        info, (tag, body), *rest = parse(data, b'SLOD', b'0000')
        assert tag == b'SKTM'
        self.parts = dict(nodes(body[12:]))
        self.names = self.parts[b'NAME'].lower()[:-1].decode().split('\x00')
        self.n = len(self.names)
        self.ix = {k: i for i, k in enumerate(self.names)}
        self.parents = np.frombuffer(self.parts[b'PRNT'], '<i4')
        assert len(self.parents) == self.n and self.parents[0] == -1 and all(
            (0 <= p < i for i, p in enumerate(self.parents) if i))

        def values(tag):
            return np.frombuffer(self.parts[tag], '<f4').astype(float).reshape(self.n, -1)
        self.post = unit(values(b'RPST'))
        self.pre = unit(mul(values(b'BPRO'), values(b'RPRE')))
        self.local = mul(self.post, self.pre)
        self.t = values(b'BPTR')
        self.rest = self.world(self.local[:, None, :])[:, 0]
        self.xyz = self.t.copy()
        for i, p in enumerate(self.parents):
            if i:
                self.xyz[i] = self.xyz[p] + rotate(self.rest[p], self.t[i])

    def world(self, loc):
        result = loc.copy()
        for i, p in enumerate(self.parents):
            if i:
                result[i] = mul(result[p], loc[i])
        return result


def body_map():
    m = {'root': 'root', 'spine1_joint': 'spine', 'neck': 'neck', 'head': 'head', 'hold_r': 'hold_r'}
    for s in ('l', 'r'):
        for dst, src in [
            ('thigh', 'thigh'), ('knee', 'knee'), ('ankle', 'ankle'),
            ('toes', 'toe'), ('shoulder', 'arm'), ('elbow', 'forearm'),
            ('wrist', 'wrist'), ('index1', 'knuckle'), ('index2', 'index'),
            ('pinky1', 'knuckle'), ('pinky2', 'ring'), ('thumb1', 'thumb1'),
            ('thumb2', 'thumb2'),
        ]:
            m[s + '_' + dst] = s + src
    return m


class Transfer:
    """Retarget world-space deltas to Ewok proportions while keeping helper joints local."""

    def __init__(self, src, dst):
        self.src, self.dst = (src, dst)
        self.ratio = dst.t[0, 1] / src.t[0, 1]
        assert 0.35 < self.ratio < 0.5
        self.pairs = {dst.ix[k]: src.ix[v] for k, v in body_map().items()}
        # Align limb segments in bind space before applying world-space deltas.
        self.align = np.tile([1.0, 0, 0, 0], (dst.n, 1))
        child = {'spine1_joint': 'neck', 'neck': 'head'}
        for s in ['l_', 'r_']:
            for a, b in [
                ('thigh', 'knee'), ('knee', 'ankle'), ('ankle', 'toes'),
                ('shoulder', 'elbow'), ('elbow', 'wrist'), ('wrist', 'index1'),
            ]:
                child[s + a] = s + b
        for k, v in child.items():
            a, b = (dst.ix[k], dst.ix[v])
            self.align[a] = turn(dst.xyz[b] - dst.xyz[a], src.xyz[self.pairs[b]] - src.xyz[self.pairs[a]])
        self.align[dst.ix['hold_r']] = self.align[dst.ix['r_wrist']]

    def convert(self, q, additive):
        a, b = (self.src, self.dst)
        w = a.world(mul(mul(a.post[:, None, :], q), a.pre[:, None, :]))
        delta = mul(w, inv(a.rest[:, None, :]))
        world = np.empty((b.n, q.shape[1], 4))
        for i, p in enumerate(b.parents):
            if i in self.pairs:
                r = self.align[i]
                motion = delta[self.pairs[i]]
                # Apply additive clips in the aligned basis so identity stays identity.
                if additive:
                    motion = mul(inv(r), motion)
                world[i] = mul(motion, mul(r, b.rest[i]))
            else:
                world[i] = mul(world[p], b.local[i])
        local = world.copy()
        local[1:] = mul(inv(world[b.parents[1:]]), world[1:])
        out = unit(mul(mul(inv(b.post[:, None, :]), local), inv(b.pre[:, None, :])))
        assert np.isfinite(out).all()
        out[:, 0] *= np.where(out[:, 0, 0:1] < 0, -1.0, 1.0)
        # Keep successive quaternion keys in the same hemisphere.
        signs = np.where((out[:, 1:] * out[:, :-1]).sum(axis=2) < 0, -1.0, 1.0)
        out[:, 1:] *= np.cumprod(signs, axis=1)[:, :, None]
        return out


def xf(names):

    def entry(i, k):
        flags = (56, 0, 1, 2) if k == 'root' else (0, 0, 0, 0)
        return chunk(b'XFIN', k.encode() + b'\x00' + struct.pack('<biIiii', 1, i, *flags))
    return form(b'XFRM', b''.join((entry(i, k) for i, k in sorted(enumerate(names), key=lambda z: crc(z[1])))))


def channels(data, tag, width, count, n):
    assert len(data) >= count * n * (width + 1) * 4
    result = np.empty((count, n, width), dtype=float)
    chunks = list(nodes(data))
    assert len(chunks) == count
    for i, (t, d) in enumerate(chunks):
        assert t == tag and struct.unpack_from('<i', d)[0] == n
        a = np.frombuffer(d, '<f4', offset=4).reshape(n, width + 1)
        assert np.array_equal(a[:, 0].view('<i4'), np.arange(n))
        result[i] = a[:, 1:]
    assert np.isfinite(result).all()
    return result


def encode(arr, tag):
    k, n, w = arr.shape
    a = np.empty((k, n, w + 1), dtype='<f4')
    a[:, :, 0].view('<i4')[:] = np.arange(n)
    a[:, :, 1:] = arr
    header = struct.pack('<i', n)
    return b''.join((chunk(tag, header + v.tobytes()) for v in a))


def clip(b, tr, add):
    """Resample a dense KFAT 0003 clip, scaling locomotion and preserving events."""
    d = dict(parse(b, b'KFAT', b'0003'))
    fps, end, n, r, s, t, f = struct.unpack('<f6i', d[b'INFO'])
    assert np.isfinite(fps) and fps > 0 and (0 < end + 1 <= 10000)
    assert n == r == tr.src.n and (s, t, f) == (0, 3, 1) and (d[b'STRN'] == bytes(4))
    assert d[b'XFRM'] == xf(tr.src.names)[12:]
    assert d.keys() <= {b'INFO', b'XFRM', b'AROT', b'ATRN', b'STRN', b'MSGS', b'LOCT'}
    rots = channels(d[b'AROT'], b'QCHN', 4, n, end + 1)
    q = tr.convert(unit(rots), add)
    trans = channels(d[b'ATRN'], b'CHNL', 1, 3, end + 1) * tr.ratio
    dst = tr.dst
    body = chunk(b'INFO', struct.pack('<f6i', fps, end, dst.n, dst.n, 0, 3, 1)) + xf(dst.names)
    body += form(b'AROT', encode(q, b'QCHN')) + form(b'ATRN', encode(trans, b'CHNL')) + chunk(b'STRN', bytes(4))
    if b'MSGS' in d:
        body += form(b'MSGS', d[b'MSGS'])
    if b'LOCT' in d:
        vel, num = struct.unpack_from('<fh', d[b'LOCT'])
        path = np.frombuffer(d[b'LOCT'], dtype=[('frame', '<i2'), ('pos', '<f4', 3)], offset=6).copy()
        assert len(path) == num
        path['pos'] *= tr.ratio
        body += chunk(b'LOCT', struct.pack('<fh', vel * tr.ratio, num) + path.tobytes())
    out = block(b'KFAT', body, b'0003')
    result = dict(parse(out, b'KFAT', b'0003'))
    check = channels(result[b'AROT'], b'QCHN', 4, dst.n, end + 1)
    assert np.abs(np.linalg.norm(check, axis=2) - 1).max() < 1e-05
    assert ((check[:, 1:] * check[:, :-1]).sum(axis=2) >= -1e-06).all()
    assert result.get(b'MSGS') == d.get(b'MSGS') and result[b'STRN'] == bytes(4)
    return (out, end + 1)
