# SOURCE_MAP

Этот файл нужен, чтобы потом переносить изменения из GitHub-проекта в минимальный проект для 1С.

Исходный репозиторий:

```text
AveBatko-dev/PlankiGenerator
```

## Правило сопровождения

Минимальный проект не должен разрастаться.
Если в GitHub появляются изменения, переносим их только в один из двух рабочих модулей:

```text
drawing_engine.py
generate_drawing.py
```

## Соответствие модулей

| GitHub-файл | Минимальный проект | Назначение |
|---|---|---|
| `app/generator/main.py` | `drawing_engine.py` | общий порядок генерации DXF |
| `app/generator/drawing.py` | `drawing_engine.py` | DXF-примитивы, слои, текст, линии |
| `app/generator/geometry.py` | `drawing_engine.py` | геометрия, векторы, нормали, дуги |
| `app/generator/formulas.py` | `drawing_engine.py` | вычисление параметров и формул |
| `app/generator/profile.py` | `drawing_engine.py` | построение основного профиля |
| `app/generator/hooks.py` | `drawing_engine.py` | крючки/загибы |
| `app/generator/labels.py` | `drawing_engine.py` | авторазмещение надписей |
| `app/generator/dimensions.py` | `drawing_engine.py` | размерные линии |
| `app/generator/markers.py` | `drawing_engine.py` | маркеры толщины |
| `app/generator/angles.py` | `drawing_engine.py` | угловые размеры |
| `app/generator/obstacles.py` | `drawing_engine.py` | препятствия для авторазмещения текста |
| `app/generator/settings.py` | `drawing_engine.py` | настройки слоёв и толщин |
| `config.py` | `drawing_engine.py` / `generate_drawing.py` | константы и пути |
| `data/templates/*.json` | `templates/*.json` | шаблоны планок |
| `app/api.py` | не переносим | FastAPI не используется |
| `main.py` | не переносим | запуск FastAPI не используется |
| `app/models.py` | не переносим | Pydantic-модели FastAPI не используются |

## Типовой процесс обновления

1. Получить изменения из GitHub.
2. Проверить, какие файлы изменились.
3. Если изменились файлы генератора — перенести изменения в `drawing_engine.py`.
4. Если изменился формат входа/выхода — перенести изменения в `generate_drawing.py`.
5. Если изменились шаблоны — обновить JSON-файлы в `templates`.
6. Запустить тест:

```bat
python generate_drawing.py --input sample_request.json --output result.json
```

