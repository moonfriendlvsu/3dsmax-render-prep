# Упаковка сцены 3ds Max для рендера на другом компьютере. Запуск из run_python (where='max'):
#   exec(open(r'C:\path\to\max-render-prep\scripts\pack.py',encoding='utf-8').read()); pack(r'...\перенос\Проект')
# В папке окажутся: копия сцены, все текстуры, LUT и IES рядом с ней, fix_paths.ms и список файлов.
# Открытая сцена не меняется: пути переключаются только на время сохранения копии.
# version - для какого 3ds Max сохранить копию (2026, если на другом компьютере 2026): новый формат старый Max не откроет.
# drop_layers - слои, которые в копию не попадут (старые модели). Тогда скрипт в конце нарочно завершается ошибкой
# PackDone: run_python откатывает удаление, и открытая сцена остаётся целой. Это успех, а не сбой.
import os, shutil, hashlib, time
from pymxs import runtime as rt

class PackDone(Exception): pass

FIX = r'''-- Запустите в 3ds Max: Scripting > Run Script, если какие-то текстуры не нашлись.
(
	local d = maxFilePath
	if d == "" then messageBox "Сначала откройте сцену из этой папки." else (
		local n = 0, miss = #()
		fn besideScene f d = (local g = d + filenameFromPath f; if f != undefined and f != "" and not (doesFileExist f) and (doesFileExist g) then g else f)
		for c in #(Bitmaptexture, CoronaBitmap) do for t in getClassInstances c do (
			local f = t.filename
			if f != undefined and f != "" do (
				local g = besideScene f d
				if g != f do (t.filename = g; n += 1)
				if not (doesFileExist g) do appendIfUnique miss (filenameFromPath g)))
		for l in lights where isProperty l #iesFile do (
			local f = l.iesFile
			if f != undefined and f != "" do (local g = besideScene f d; if g != f do (l.iesFile = g; n += 1); if not (doesFileExist g) do appendIfUnique miss (filenameFromPath g)))
		if isProperty renderers.current #colorMap_pipeline do (
			local o = renderers.current.colorMap_pipeline
			while o != undefined do (
				if isProperty o #colorMappingOperator_path do (
					local f = o.colorMappingOperator_path
					if f != undefined and f != "" do (local g = besideScene f d; if g != f do (o.colorMappingOperator_path = g; n += 1); if not (doesFileExist g) do appendIfUnique miss (filenameFromPath g)))
				o = if isProperty o #colorMappingOperator_nextOperator then o.colorMappingOperator_nextOperator else undefined))
		local s = "Исправлено путей: " + n as string + "\nНе найдено файлов: " + miss.count as string
		for f in miss do s += "\n  " + f
		if not rendSaveFile do s += "\n\nФайл для сохранения рендера не задан: укажите его в Render Setup."
		messageBox s title:"Пути сцены")
)
'''

def _refs():
    # всё, что ссылается на внешние файлы: (объект, свойство, путь, вид)
    R = []
    for c in ('Bitmaptexture', 'CoronaBitmap', 'CoronaProxy'):
        k = getattr(rt, c, None)
        if k is None: continue
        for t in rt.getClassInstances(k):
            f = getattr(t, 'filename', None)
            if f: R.append((t, 'filename', str(f), 'карта'))
    for l in rt.lights:
        f = getattr(l, 'iesFile', None)
        if f: R.append((l, 'iesFile', str(f), 'IES'))
    o = getattr(rt.renderers.current, 'colorMap_pipeline', None)
    while o:
        f = getattr(o, 'colorMappingOperator_path', None)
        if f: R.append((o, 'colorMappingOperator_path', str(f).replace('\\\\', '\\'), 'LUT'))
        o = getattr(o, 'colorMappingOperator_nextOperator', None)
    return R

def _hash(p):
    h = hashlib.md5()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return h.digest()

def pack(folder, name=None, drop_layers=(), version=None):
    t0 = time.time(); here = int(rt.maxVersion()[7])
    if version and not here - 3 <= version <= here: raise ValueError(f'из Max {here} можно сохранить только для {here - 3}-{here}')
    if not rt.maxFileName: raise ValueError('сначала сохраните сцену')
    folder = os.path.abspath(folder); name = name or rt.maxFileName
    if os.path.exists(folder) and os.listdir(folder): raise ValueError(f'папка не пустая, выберите новую: {folder}')
    if os.path.normcase(folder) == os.path.normcase(os.path.abspath(rt.maxFilePath)): raise ValueError('нельзя упаковывать в папку самой сцены')
    os.makedirs(folder, exist_ok=True); was = bool(rt.getSaveRequired())
    if drop_layers:
        bad = [n for n in drop_layers if rt.LayerManager.getLayerFromName(n) is None]
        if bad: raise ValueError(f'нет слоёв {bad}')
        D = [o for o in rt.objects if o.layer.name in drop_layers]
        keep = [c for o in D for c in list(o.children) if c.layer.name not in drop_layers]      # нужные детали внутри старых групп
        ids = [o for o in rt.objects if o.layer.name not in drop_layers]; box = lambda o: [round(v, 2) for v in (*o.min, *o.max)]
        before = {o.inode.handle: box(o) for o in ids}
        for c in keep: rt.setGroupMember(c, False); c.parent = None                                # отвязать, место сохраняется
        def moved(t):       # допуск 0.1 мм: при отвязке координаты округляются
            now = {o.inode.handle: (o.name, box(o)) for o in rt.objects}
            L = [(now.get(k, ('удалён',))[0], v, now.get(k, ('', None))[1]) for k, v in before.items() if k not in now or max(abs(a - b) for a, b in zip(now[k][1], v)) > .1]
            if L: raise RuntimeError(f'{t}: изменились нужные объекты, {len(L)} шт., копия не сделана: {L[:3]}')
            return len(now)
        moved('после отвязки')
        rt.delete(rt.Array(*D)); left = moved('после удаления')
        if left != len(before): raise RuntimeError(f'лишние объекты после удаления: {left} вместо {len(before)}')
        print(f'в копию не вошло объектов: {len(D)}, отвязано от старых групп: {len(keep)}, осталось {left}, все на своих местах')

    R = _refs(); to, used, miss, size = {}, {}, [], 0
    for _, _, f, kind in R:
        k = os.path.normcase(f)
        if k in to: continue
        if not os.path.isfile(f):
            miss.append(f); to[k] = None; continue
        b, e = os.path.splitext(os.path.basename(f)); n, i = b + e, 1
        while n.lower() in used and _hash(used[n.lower()]) != _hash(f): i += 1; n = f'{b}_{i}{e}'      # одинаковые имена, разное содержимое
        if n.lower() not in used:
            shutil.copy2(f, os.path.join(folder, n)); used[n.lower()] = f; size += os.path.getsize(f)
        to[k] = os.path.join(folder, n)

    re = rt.maxOps.GetCurRenderElementMgr(); nr = re.NumRenderElements()
    out = (rt.rendOutputFilename, rt.rendSaveFile, [re.GetRenderElementFilename(i) for i in range(nr)]); ch = []
    dst = os.path.join(folder, name)
    try:
        for o, p, f, kind in R:
            g = to[os.path.normcase(f)]
            if g and kind != 'LUT' or (g and 'chaos' not in f.lower()):        # LUT из папки Corona есть на любом компьютере с Corona
                ch.append((o, p, getattr(o, p))); setattr(o, p, g)
        rt.rendSaveFile = False; rt.rendOutputFilename = ''
        for i in range(nr): re.SetRenderElementFilename(i, '')
        ok = rt.saveMaxFile(dst, useNewFile=False, quiet=True, **({'saveAsVersion': version} if version and version != here else {}))
    finally:
        for o, p, v in ch: setattr(o, p, v)
        rt.rendOutputFilename, rt.rendSaveFile = out[0], out[1]
        for i in range(nr): re.SetRenderElementFilename(i, out[2][i])
    if not ok or not os.path.isfile(dst): raise RuntimeError('копия сцены не сохранилась')
    got = int(rt.getMaxFileVersionData(dst)[0]) // 1000 + 1998                                      # [формат файла, чем сохранён]; 28000 -> 2026
    if got > (version or here): raise RuntimeError(f'файл записан в формате {got}, а нужен {version}')
    corona = getattr(rt.CoronaRenderer.CoronaFp, 'getVersionString', lambda: '?')() if hasattr(rt, 'CoronaRenderer') else '?'
    with open(os.path.join(folder, 'fix_paths.ms'), 'w', encoding='utf-8-sig') as f: f.write(FIX)
    r = rt.renderers.current
    with open(os.path.join(folder, 'список.txt'), 'w', encoding='utf-8-sig') as f:
        f.write(f'Сцена: {name}\nФормат файла: 3ds Max {got}, старее не откроет\nCorona при упаковке: {corona}. На другом компьютере нужна такая же или новее\nРендер: {rt.classOf(r)}, {rt.renderWidth}x{rt.renderHeight}, шум {getattr(r, "adaptivity_targetError", "?")}\n'
                f'Файл для сохранения рендера в копии очищен, задайте его на месте.\n\nФайлы ({len(used)}):\n' + '\n'.join(sorted(used)) + '\n\nНе найдены при упаковке:\n' + ('\n'.join(miss) or 'нет') + '\n')
    if not was and not drop_layers: rt.setSaveRequired(False)
    print(f'ссылок {len(R)}, файлов скопировано {len(used)} ({size / 1e6:.0f} МБ), не найдено {len(miss)}', miss[:5])
    print(f'формат 3ds Max {got}, Corona {corona}')
    print(f'сцена {os.path.getsize(dst) / 1e6:.0f} МБ, папка {folder}, {time.time() - t0:.0f} с')
    if drop_layers: raise PackDone('УПАКОВАНО. Это не сбой: открытая сцена возвращена в исходное состояние.')
    return dst
