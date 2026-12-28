# Пробный рендер Corona: черновые настройки, выбранные камеры, одна общая картинка, возврат ваших настроек.
#   exec(open(r'C:\path\to\max-render-prep\scripts\probe.py',encoding='utf-8').read())
#   probe(r'...\рендеры\пробные', cams=['коридор_1'], prefix='PRJ_камера_')
# cams - части имён камер, None - все с этим префиксом. budget - секунд на один вызов: что не успело, вернётся списком,
# следующий вызов probe(..., cams=<этот список>, sheet_cams=<все>) доснимет остальное.
import os, time
from pymxs import runtime as rt

def sheet(folder, names, out='все.png', cols=4, w=410):
    from PySide6 import QtGui, QtCore
    im = [(n, QtGui.QImage(os.path.join(folder, n + '.jpg'))) for n in names]; im = [(n, i) for n, i in im if not i.isNull()]
    if not im: return None
    h = int(w * im[0][1].height() / im[0][1].width()); cols = min(cols, len(im)); rows = -(-len(im) // cols)
    c = QtGui.QImage(cols * w, rows * (h + 26), QtGui.QImage.Format_RGB32); c.fill(QtGui.QColor('white'))
    p = QtGui.QPainter(c); p.setFont(QtGui.QFont('Arial', 11)); p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
    for k, (n, i) in enumerate(im):
        x, y = k % cols * w, k // cols * (h + 26); p.drawText(x + 5, y + 18, n.replace('_', ' '))
        p.drawImage(QtCore.QRect(x, y + 25, w - 4, h - 2), i)
    p.end(); f = os.path.join(folder, out); c.save(f); return f

def probe(folder, cams=None, prefix='', size=(490, 700), noise=8.0, passes=16, budget=240, sheet_cams=None, out='все.png', cols=4):
    L = [c for c in rt.cameras if str(rt.classOf(c)) != 'Targetobject' and c.name.startswith(prefix)]
    if cams is not None:
        miss = [k for k in cams if not any(k in c.name for c in L)]
        if miss: raise ValueError(f'нет камер {miss}; есть {[c.name[len(prefix):] for c in L]}')
        L = [c for c in L if any(k in c.name for k in cams)]
    if not L: raise ValueError('камер с таким именем нет')
    os.makedirs(folder, exist_ok=True); r = rt.renderers.current; el = rt.maxOps.GetCurRenderElementMgr()
    if 'corona' not in str(rt.classOf(r)).lower(): raise ValueError('текущий рендер не Corona')
    old = (r.adaptivity_targetError, r.progressive_passLimit, rt.rendSaveFile, el.GetElementsActive(), rt.renderWidth, rt.renderHeight)
    done, rest, t0, one = [], [], time.time(), 0
    try:
        r.adaptivity_targetError = noise; r.progressive_passLimit = passes; rt.rendSaveFile = False; el.SetElementsActive(False)
        for c in L:
            n = c.name[len(prefix):]
            if done and time.time() - t0 + one > budget: rest.append(n); continue
            t = time.time(); b = rt.render(camera=c, outputwidth=size[0], outputheight=size[1], vfb=True, quiet=True)
            b.filename = os.path.join(folder, n + '.jpg'); rt.save(b); rt.close(b); one = max(one, time.time() - t); done.append(n); print(f'{n}: {time.time() - t:.0f} с')
    finally:
        r.adaptivity_targetError, r.progressive_passLimit, rt.rendSaveFile = old[:3]; el.SetElementsActive(old[3]); rt.renderWidth, rt.renderHeight = old[4:]
    print('настройки возвращены:', (r.adaptivity_targetError, r.progressive_passLimit, rt.rendSaveFile, el.GetElementsActive(), rt.renderWidth, rt.renderHeight) == old)
    print('картинка:', sheet(folder, sheet_cams or done, out, cols))
    if rest: print('не успел, доснять:', rest)
    return rest
