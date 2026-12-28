# 3ds Max: подготовка сцены к рендеру

Навык для ИИ-агента и три скрипта для 3ds Max с Corona. Работают через коннектор
[cl0nazepamm/3dsmax-mcp](https://github.com/cl0nazepamm/3dsmax-mcp) (MIT), его нужно поставить отдельно.

*English: an agent skill and three scripts for 3ds Max + Corona (scene check, quick test renders, packing a scene with textures). They run through 3dsmax-mcp, which is a separate project.*

| Скрипт | Что делает |
|---|---|
| `check.py` | ищет ошибки: нет материала или текстуры, вывернутые, врезанные, висящие и двойные детали, камеры в стене. Сцену не меняет |
| `probe.py` | быстрые пробные кадры выбранных камер, одна общая картинка, возврат ваших настроек |
| `pack.py` | копия сцены со всеми текстурами для другого компьютера, в том числе для более старой версии Max |

## Установка

1. Поставьте [3dsmax-mcp](https://github.com/cl0nazepamm/3dsmax-mcp) по его инструкции и подключите к агенту.
2. **Поставьте numpy в Python самого 3ds Max.** Он нужен `check.py`, и на нём агент быстро считает сложную геометрию.
   Закройте Max и выполните команду, подставив свою версию:

   ```powershell
   & "C:/Program Files/Autodesk/3ds Max 2027/Python/python.exe" -m pip install --user numpy
   ```

   Проверка:

   ```powershell
   & "C:/Program Files/Autodesk/3ds Max 2027/Python/python.exe" -c "import numpy; print(numpy.__version__)"
   ```

   Обычный системный Python не подходит, если его версия отличается от версии Python внутри Max.
3. Скопируйте `skills/max-render-prep` в `~/.claude/skills` (Claude) или `~/.agents/skills` (Codex).
   В `SKILL.md` замените `C:\path\to\max-render-prep` на свой путь.

## Как пользоваться

Откройте и сохраните сцену, затем попросите агента: «проверь сцену», «сделай пробный рендер камеры 1» или «упакуй сцену для другого компьютера».

Агенту полезно знать: коды для Max лучше выполнять одним `run_python` с `where="max"` — построить, измерить и проверить сразу.

Проверялось на 3ds Max 2027 с Corona, Windows. Работайте на копии сцены.

## Безопасность

3dsmax-mcp позволяет агенту выполнять любой код в 3ds Max. Подключайте только агентов, которым доверяете.

Лицензия MIT.
