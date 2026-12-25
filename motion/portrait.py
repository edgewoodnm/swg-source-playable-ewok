"""Create a local 64px DXT5 species button from the installed game."""
import io, struct
import numpy as np
from PIL import Image
from .retarget import nodes
from .archive import refs
N = 64
S = 6
RES = N * S


def portrait(game):
    """Rasterize the local LOD0 model with 6x supersampling and a transparent backdrop."""
    read = game.read
    model = 'appearance/mesh/ewok_m_l0.mgn'
    file = read(model)
    fields = dict(nodes(file, 24))
    points = np.frombuffer(fields[b'POSN'], '<f4').reshape(-1, 3).astype(float)
    normals = np.frombuffer(fields[b'NORM'], '<f4').reshape(-1, 3).astype(float)
    assert len(points) == 2012 and len(normals) == 2282
    yaw, pitch = np.radians([22.0, -3.0])
    c, s = (np.cos(yaw), np.sin(yaw))
    cc, ss = (np.cos(pitch), np.sin(pitch))
    rotation = np.array([[c, 0, s], [s * ss, cc, -c * ss], [-s * cc, ss, c * cc]])
    P = (points - [0.0, 1.1, 0.0]) @ rotation.T
    P[:, :2] = P[:, :2] * np.array([-RES / 0.607, -RES / 0.607]) + [RES * 0.528, RES * 0.509]
    V = normals @ rotation.T
    depth = np.full((RES, RES), -np.inf)
    frame = np.zeros((RES, RES, 4), float)
    for t, body in nodes(file, 24):
        if t != b'PSDT':
            continue
        fields = dict(nodes(body))
        hair = b'hair' in fields[b'NAME']
        texname = 'texture/ewok_hair.dds' if hair else 'texture/ewok_m_s01.dds'
        assert texname in refs(read(fields[b'NAME'][:-1].decode()))
        tex = np.asarray(Image.open(io.BytesIO(read(texname))), float) / 255.0
        indices = np.frombuffer(fields[b'PIDX'], '<i4')[1:]
        verts = P[indices]
        nrms = V[np.frombuffer(fields[b'NIDX'], '<i4')]
        tc = np.frombuffer(dict(nodes(fields[b'TCSF']))[b'TCSD'], '<f4').reshape(-1, 2)
        assert len(verts) == len(nrms) == len(tc)
        tris = dict(nodes(fields[b'PRIM']))[b'OITL']
        for _, a, b, c in struct.iter_unpack('<h3i', tris[4:]):
            A, B, C = verts[[a, b, c]]
            x0, y0 = np.maximum(np.floor(np.minimum(np.minimum(A, B), C)[:2]).astype(int), 0)
            x1, y1 = np.minimum(np.ceil(np.maximum(np.maximum(A, B), C)[:2]).astype(int), RES - 1)
            if x0 > x1 or y0 > y1:
                continue
            mat = np.array([B[:2] - A[:2], C[:2] - A[:2]])
            if abs(np.linalg.det(mat)) < 1e-07:
                continue
            y, x = np.mgrid[y0:y1 + 1, x0:x1 + 1]
            uv = (np.stack([x, y], axis=2) + 0.5 - A[:2]) @ np.linalg.inv(mat)
            inside = (uv.min(axis=2) >= 0) & (uv.sum(axis=2) <= 1)
            u = uv[inside]
            if not len(u):
                continue
            x, y = (x[inside], y[inside])
            weights = np.concatenate((1 - u.sum(axis=1, keepdims=True), u), axis=1)
            z = weights @ np.array([A[2], B[2], C[2]])
            use = z > depth[y, x]
            if not use.any():
                continue
            x, y, z, weights = (x[use], y[use], z[use], weights[use])
            uv = weights @ tc[[a, b, c]]
            U, W = np.floor(uv % 1 * [tex.shape[1], tex.shape[0]]).astype(int).T
            samples = tex[W, U]
            if hair:
                show = samples[:, 3] > 0.32
                x, y, z, weights, samples = (x[show], y[show], z[show], weights[show], samples[show])
            normal = weights @ nrms[[a, b, c]]
            normal /= np.maximum(0.001, np.linalg.norm(normal, axis=1, keepdims=True))
            key = np.maximum(0, normal @ [-0.53, 0.56, 0.64])[:, None]
            edge = np.maximum(0, normal @ [0.73, 0.55, -0.4])[:, None]
            fill = np.maximum(0, normal @ [0.61, 0.24, 0.76])[:, None]
            half = np.maximum(0, normal @ [-0.308, 0.332, 0.89])[:, None] ** 35
            strength = samples[:, 3:4] if not hair else np.ones((len(samples), 1))
            diffuse = samples[:, :3] * (strength * [0.89, 0.58, 0.37] + (1.0 - strength) * [1.04, 0.83, 0.595])
            rgb = (diffuse * (0.45 + key * [0.94, 0.89, 0.78] + fill * [0.15, 0.21, 0.28])
                   + edge * [0.47, 0.55, 0.69] + half * 0.16)
            frame[y, x, :3] = rgb.clip(0, 1)
            frame[y, x, 3] = 1.0
            depth[y, x] = z
    icon = frame.reshape(N, S, N, S, 4).mean(axis=(1, 3))
    icon[:, :, :3] /= np.maximum(icon[:, :, 3:], 1e-06)
    rgba = np.rint(icon * 255.0).clip(0, 255).astype('uint8')
    assert 0.24 < (rgba[:, :, 3] > 0).mean() < 0.93
    out = io.BytesIO()
    Image.fromarray(rgba).save(out, format='DDS', pixel_format='DXT5')
    asset = out.getvalue()
    assert len(asset) == 4224 and asset[84:88] == b'DXT5'
    return asset
