# Автопроверка сцены 3ds Max. Ничего не меняет. Запуск из run_python (where='max'):
#   exec(open(r'C:\path\to\max-render-prep\scripts\check.py',encoding='utf-8').read()); check('PRJ_')
# prefix - начало имён проверяемых объектов и камер; skip_layers - слои, где ошибки не ищем (старая отделка);
# ref - JSON выгрузки из SketchUp [{n,m,v,t}] для сверки габаритов; ok - части имён, замечания по которым уже приняты.
import os, json, time, itertools, collections
import numpy as np
from pymxs import runtime as rt

def _mesh(o):
    s = rt.snapshotAsMesh(o)
    nv, nf = rt.getNumVerts(s), rt.getNumFaces(s)
    V = np.empty((nv, 3)); F = np.empty((nf, 3), int)
    for i in range(nv):
        p = rt.getVert(s, i + 1); V[i] = p.x, p.y, p.z
    for i in range(nf):
        p = rt.getFace(s, i + 1); F[i] = p.x - 1, p.y - 1, p.z - 1
    rt.delete(s)
    return V, F

def _elements(V, F):
    # отдельные детали внутри объекта: связность по совпадающим вершинам
    _, inv = np.unique(np.round(V, 1), axis=0, return_inverse=True); inv = inv.ravel()
    G = inv[F]; lab = np.arange(inv.max() + 1)
    while True:
        m = lab[G].min(1); new = lab.copy()
        for k in range(3): np.minimum.at(new, G[:, k], m)
        new = new[new]
        if (new == lab).all(): break
        lab = new
    L = lab[G[:, 0]]; order = np.argsort(L, kind='stable'); cut = np.flatnonzero(np.diff(L[order])) + 1
    return np.split(order, cut)

def _inside(P, T):
    # два разных луча должны согласиться: один может пройти точно по ребру и ошибиться
    return _ray(P, T, np.array([0.5312, 0.3171, 0.7857])) & _ray(P, T, np.array([-0.2713, 0.6219, -0.7346]))

def _ray(P, T, d):
    # точка внутри замкнутого тела: чётность пересечений луча
    e1, e2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    h = np.cross(d, e2); a = (e1 * h).sum(1); ok = np.abs(a) > 1e-9; T, e1, e2, h, a = T[ok], e1[ok], e2[ok], h[ok], a[ok]
    s = P[:, None] - T[None, :, 0]; u = (s * h).sum(2) / a; q = np.cross(s, e1[None]); v = (q * d).sum(2) / a; t = (q * e2).sum(2) / a
    return ((u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6)).sum(1) % 2 == 1

def _dist(P, T):
    return float(_pdist(P, T).min())

def _pdist(P, T):
    # расстояние от каждой точки до ближайшего треугольника
    a, b, c = T[None, :, 0], T[None, :, 1], T[None, :, 2]; p = P[:, None]
    n = np.cross(b - a, c - a); l = np.linalg.norm(n, axis=2, keepdims=True); flat = l[..., 0] < 1e-6; n = n / np.where(l < 1e-6, 1, l)  # flat - вырожденные треугольники
    h = ((p - a) * n).sum(2); q = p - h[..., None] * n
    ins = np.broadcast_to(~flat, h.shape).copy(); best = np.full(h.shape, np.inf)
    for x, y in ((a, b), (b, c), (c, a)):
        ins &= (np.cross(y - x, q - x) * n).sum(2) >= -1e-9
        e = y - x; k = np.clip(((p - x) * e).sum(2) / np.maximum((e * e).sum(2), 1e-12), 0, 1)
        best = np.minimum(best, np.linalg.norm(p - x - k[..., None] * e, axis=2))
    return np.where(ins, np.abs(h), best).min(1)

def _samples(T):
    # вершины и точки вдоль рёбер через ~60 мм: чтобы поймать касание посередине длинных деталей
    out = [T.reshape(-1, 3)]
    for i, j in ((0, 1), (1, 2), (2, 0)):
        e = T[:, j] - T[:, i]; k = int(min(40, np.linalg.norm(e, axis=1).max() // 60))
        if k: out.append((T[:, i, None] + e[:, None] * np.linspace(0, 1, k + 2)[None, 1:-1, None]).reshape(-1, 3))
    P = np.unique(np.round(np.vstack(out), 2), axis=0)
    return P if len(P) <= 400 else P[np.linspace(0, len(P) - 1, 400).astype(int)]

def check(prefix='', skip_layers=(), ref=None, ok=(), touch=3.0, overlap=3.0, max_faces=15000, limit=12, map_xy=(0, 0)):
    t0 = time.time(); bad = 0
    def head(t, L):
        nonlocal bad
        print(('ОШИБКА ' if L else 'ок     ') + t + (f': {len(L)}' if L else ''))
        for x in L[:limit]: print('    ', x)
        if len(L) > limit: print('     ... ещё', len(L) - limit)
        bad += len(L)
    vis = [o for o in rt.objects if rt.superClassOf(o) == rt.GeometryClass and str(rt.classOf(o)) not in ('Targetobject', 'CoronaCam') and not o.isHidden and o.layer.on]
    mine = [o for o in vis if o.name.startswith(prefix)]
    print(f'Проверка: {rt.maxFileName}, видимых объектов {len(vis)}, проверяемых {len(mine)}')
    head('материал не назначен', [o.name for o in mine if o.material is None])
    miss = set()
    for cls in (rt.Bitmaptexture, getattr(rt, 'CoronaBitmap', None)):
        for t in (rt.getClassInstances(cls) if cls else ()):
            if t.filename and not os.path.exists(str(t.filename)) and not os.path.exists(str(rt.mapPaths.getFullFilePath(t.filename))): miss.add(str(t.filename))
    head('нет файла текстуры', sorted(miss))
    out = [str(rt.rendOutputFilename)] if rt.rendSaveFile and rt.rendOutputFilename else []
    re = rt.maxOps.GetCurRenderElementMgr()
    if re.GetElementsActive(): out += [str(re.GetRenderElementFilename(i)) for i in range(re.NumRenderElements())]
    head('папки для записи рендера не существует', [f for f in out if f and not os.path.isdir(os.path.dirname(f))])

    # геометрия: все видимые, кроме очень тяжёлых (растения)
    tris, el, inv = [], [], []; heavy, hb = [], []
    for o in vis:
        if rt.getPolygonCount(o)[0] > max_faces: heavy.append(o.name); hb.append(([o.min.x, o.min.y, o.min.z], [o.max.x, o.max.y, o.max.z])); continue
        V, F = _mesh(o)
        if not len(F): continue
        T = V[F]
        for idx in _elements(V, F):
            t = T[idx]; q = t.reshape(-1, 3); lo, up = q.min(0), q.max(0)
            c = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]); u = t - (lo + up) / 2
            closed = np.abs(c.sum(0)).max() < 1e-3 * np.abs(c).sum() + 1e-6
            if closed and (np.cross(u[:, 1], u[:, 2]) * u[:, 0]).sum() < -1:
                t = t[:, ::-1]; inv.append(o.name) if o.name.startswith(prefix) and o.layer.name not in skip_layers else None
            tris.append(t if closed else np.concatenate([t, t[:, ::-1]])); el.append((o, t, lo, up, len(idx)))
    if heavy: print(f'       пропущены тяжёлые ({len(heavy)}):', ', '.join(heavy[:4]), '...' if len(heavy) > 4 else '')
    head('грани вывернуты наизнанку', sorted(set(inv)))
    A = np.array([e[2] for e in el]); B = np.array([e[3] for e in el]); n = len(el)
    skip = np.array([e[0].layer.name in skip_layers for e in el]); my = np.array([e[0].name.startswith(prefix) for e in el])

    # касания и пересечения
    par = list(range(n))
    def f(i):
        while par[i] != i: par[i] = par[par[i]]; i = par[i]
        return i
    hits, dup, S, cache = [], [], np.argsort(A[:, 0]), {}
    def smp(i):
        if i not in cache: cache[i] = _samples(el[i][1])
        return cache[i]
    Ax = A[S, 0]
    for a_, i in enumerate(S):
        hi = np.searchsorted(Ax, B[i, 0] + touch, 'right'); J = S[a_ + 1:hi]
        if not len(J): continue
        J = J[(A[J] <= B[i] + touch).all(1) & (B[J] >= A[i] - touch).all(1)]
        for j in J:
            if skip[i] and skip[j]: par[f(i)] = f(j); continue
            lo, up = np.maximum(A[i], A[j]), np.minimum(B[i], B[j]); d = up - lo
            same = el[i][0].parent is not None and el[i][0].parent == el[j][0].parent
            small = el[i][4] <= 1500 and el[j][4] <= 1500
            if (np.abs(A[i] - A[j]) < .05).all() and (np.abs(B[i] - B[j]) < .05).all() and el[i][4] == el[j][4]:
                dup.append(f'{el[i][0].name}  =  {el[j][0].name}  в точке {np.round((A[i] + B[i]) / 2).astype(int).tolist()}'); par[f(i)] = f(j); continue
            if small and not same and (d > overlap).all() and (my[i] or my[j]) and not (skip[i] or skip[j]) and el[i][4] >= 4 and el[j][4] >= 4:
                names = el[i][0].name + '|' + el[j][0].name
                if not any(k in names for k in ok):
                    g = [np.linspace(lo[k] + min(.4, d[k] * .2), up[k] - min(.4, d[k] * .2), 5) for k in range(3)]
                    P = np.array(np.meshgrid(*g)).reshape(3, -1).T + np.array([.013, .017, .011])
                    w = _inside(P, el[i][1]) & _inside(P, el[j][1])
                    if w.any():
                        par[f(i)] = f(j); Q = P[w]; z = np.minimum(_pdist(Q, el[i][1]), _pdist(Q, el[j][1])); m = int(z.argmax())
                        if 2 * z[m] >= overlap: hits.append((el[i][0].name, el[j][0].name, round(2 * float(z[m]), 1), np.round(Q[m]).astype(int).tolist()))
                        continue
            if f(i) == f(j): continue
            if not small: par[f(i)] = f(j); continue          # сложные тела: достаточно габарита
            pi, pj = smp(i), smp(j)
            pi = pi[(pi >= A[j] - touch).all(1) & (pi <= B[j] + touch).all(1)]; pj = pj[(pj >= A[i] - touch).all(1) & (pj <= B[i] + touch).all(1)]
            if (len(pi) and _dist(pi, el[j][1]) <= touch) or (len(pj) and _dist(pj, el[i][1]) <= touch): par[f(i)] = f(j)
    c = collections.OrderedDict()
    for a, b, d, p in hits: c.setdefault(tuple(sorted((a, b))), []).append((d, p))
    head('детали врезаются друг в друга', [f'{a}  и  {b}: мест {len(v)}, глубина от {max(v)[0]} мм, точка {max(v)[1]}' for (a, b), v in c.items()])
    head('одинаковые детали в одном месте', dup)
    comp = collections.defaultdict(list)
    for i in range(n): comp[f(i)].append(i)
    main = max(comp.values(), key=len) if comp else []
    fl = [v for v in comp.values() if v is not main and any(my[i] and not skip[i] for i in v)]
    near = [v for v in fl if any((A[v].min(0) <= np.array(q) + touch).all() and (B[v].max(0) >= np.array(p) - touch).all() for p, q in hb)]
    fl = [v for v in fl if v not in near and not all(any(k in el[i][0].name for k in ok) for i in v)]
    if near: print('       опору не проверить, рядом тяжёлая модель:', ', '.join(sorted({el[i][0].name for v in near for i in v})[:6]))
    head('висит в воздухе, ни с чем не соприкасается', [f'{", ".join(sorted({el[i][0].name for i in v})[:3])}: деталей {len(v)}, место {np.round(A[v].min(0)).astype(int).tolist()}..{np.round(B[v].max(0)).astype(int).tolist()}' for v in fl])

    # камеры: что видно сразу за ближней плоскостью
    T = np.concatenate(tris); e1, e2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]; N = np.cross(e1, e2); res = []
    cams = [k for k in rt.cameras if str(rt.classOf(k)) not in ('Targetobject',) and k.name.startswith(prefix) and not k.isHidden and k.layer.on]
    asp = rt.renderHeight / rt.renderWidth
    for k in cams:
        m = k.transform; X, Y, D = (np.array([v.x, v.y, v.z]) for v in (m.row1, m.row2, -m.row3)); O = np.array([k.pos.x, k.pos.y, k.pos.z])
        w = np.tan(np.radians(k.fov / 2)); near = float(k.clippingNear) if getattr(k, 'enableClipping', False) else 0.0; back = close = 0; R = 0
        for u, v in itertools.product(np.linspace(-.94, .94, 7), np.linspace(-.94, .94, 9)):
            r = D + X * u * w + Y * v * w * asp; o = O + r * near; R += 1
            h = np.cross(r, e2); a = (e1 * h).sum(1); g = np.abs(a) > 1e-6; ia = np.where(g, a, 1); s = o - T[:, 0]
            uu = (s * h).sum(1) / ia; q = np.cross(s, e1); vv = (q * r).sum(1) / ia; t = (q * e2).sum(1) / ia
            z = np.where(g & (uu >= 0) & (vv >= 0) & (uu + vv <= 1) & (t > 1e-4), t, np.inf); b = int(z.argmin())
            if np.isfinite(z[b]):
                if (N[b] * r).sum() > 0: back += 1
                elif z[b] < 120: close += 1
        tilt = np.degrees(np.arcsin(np.clip(D[2], -1, 1)))
        if back > R * .04: res.append(f'{k.name}: {round(100 * back / R)}% кадра упирается в стену изнутри, подвиньте камеру или ближнюю границу')
        elif close > R * .15: res.append(f'{k.name}: {round(100 * close / R)}% кадра закрыто предметом вплотную')
        if abs(tilt) > .1 and not getattr(k, 'autoVerticalTilt', False): res.append(f'{k.name}: наклон {tilt:.1f} град, вертикали завалятся')
    head(f'камеры ({len(cams)})', res)

    if ref:
        G = collections.defaultdict(list)
        for o in json.load(open(ref, encoding='utf-8')): G[o['n'].split('/')[0]].append(np.array(o['v']))
        diff = []
        H = collections.defaultdict(list)
        for o in mine:
            k = max((k for k in G if o.name.startswith(prefix + k + '_')), key=len, default=None)
            if k: H[k].append(o)
        for nm, v in G.items():
            L = H.get(nm)
            if not L or any(k in nm for k in ok): continue
            v = np.vstack(v) + np.array([*map_xy, 0]); q = np.r_[v.min(0), v.max(0)]
            r = np.array([min(getattr(o.min, a) for o in L) for a in 'xyz'] + [max(getattr(o.max, a) for o in L) for a in 'xyz'])
            if np.abs(q - r).max() > .5: diff.append(f'{nm}: отличие до {np.abs(q - r).max():.1f} мм {np.round(r - q, 1).tolist()}')
        head('габариты отличаются от SketchUp', diff)
    r = rt.renderers.current
    print(f'Рендер: {rt.classOf(r)}, {rt.renderWidth}x{rt.renderHeight}, шум {getattr(r, "adaptivity_targetError", "?")}, проходов {getattr(r, "progressive_passLimit", "?")}, запись {bool(rt.rendSaveFile)}')
    print(f'ИТОГ: замечаний {bad}, деталей {n}, {time.time() - t0:.0f} с')
    return bad
