# planki_1c_minimal_project

Минимальный Python-проект для вызова из 1С через командную строку.

## Назначение

Проект отделён от FastAPI и предназначен для схемы:

```text
1С -> request.json -> python generate_drawing.py -> result.json -> DXF
```

## Минимальные Python-модули

1. `drawing_engine.py` — отвечает за чертёжные примитивы и построение DXF.
2. `generate_drawing.py` — отвечает за формирование конкретного чертежа по JSON-запросу и за командную строку.

## Установка

```bat
pip install -r requirements.txt
```

## Тестовый запуск

```bat
python generate_drawing.py --input sample_request.json --output result.json
```

После запуска должен появиться файл:

```text
output/test_pl_1.dxf
```

## Формат request.json

```json
{
  "template_code": "pl_1",
  "parameters": {
    "A": 100,
    "B": 200
  },
  "templates_dir": "templates",
  "output_dir": "output",
  "output_basename": "test_pl_1",
  "make_dwg": false
}
```

## Формат result.json

```json
{
  "success": true,
  "template_code": "pl_1",
  "dxf_path": "output/test_pl_1.dxf",
  "dwg_path": "",
  "message": "DXF created."
}
```

## Обновление из GitHub

Текущий проект — не копия всего GitHub-репозитория, а минимальная сборка.
При изменении исходного проекта нужно сравнивать только файлы, перечисленные в `SOURCE_MAP.md`.

