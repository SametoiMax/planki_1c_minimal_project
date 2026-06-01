"""
Command-line entry point for 1C.

Input JSON example:
{
  "template_code": "pl_1",
  "parameters": {"A": 100, "B": 200},
  "templates_dir": "templates",
  "output_dir": "output",
  "make_dwg": false,
  "oda_converter_exe": "C:\\Program Files\\ODA\\ODAFileConverter 27.1.0\\ODAFileConverter.exe"
}

Command:
python generate_drawing.py --input request.json --output result.json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

from drawing_engine import generate_dxf_from_template


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_TEMPLATES_DIR = BASE_DIR / "templates"
DEFAULT_OUTPUT_DIR = BASE_DIR / "output"


def load_json(path: Path) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def load_template(request: dict[str, Any]) -> dict[str, Any]:
    template_path = request.get("template_path")
    if template_path:
        return load_json(Path(template_path))

    template_code = request["template_code"]
    templates_dir = Path(request.get("templates_dir") or DEFAULT_TEMPLATES_DIR)
    path = templates_dir / f"{template_code}.json"

    if not path.exists():
        raise FileNotFoundError(f"Template not found: {path}")

    return load_json(path)


def build_output_paths(request: dict[str, Any]) -> tuple[Path, Path]:
    template_code = request["template_code"]
    output_dir = Path(request.get("output_dir") or DEFAULT_OUTPUT_DIR)
    output_dir.mkdir(parents=True, exist_ok=True)

    output_basename = request.get("output_basename")
    if not output_basename:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_basename = f"{template_code}_{timestamp}"

    dxf_path = output_dir / f"{output_basename}.dxf"
    dwg_path = output_dir / f"{output_basename}.dwg"

    return dxf_path, dwg_path


def convert_dxf_to_dwg(dxf_path: Path, dwg_path: Path, oda_converter_exe: str | None) -> bool:
    if not oda_converter_exe:
        return False

    converter_path = Path(oda_converter_exe)
    if not converter_path.exists():
        return False

    cmd = [
        str(converter_path),
        str(dxf_path.parent),
        str(dwg_path.parent),
        "ACAD2018",
        "DWG",
        "0",
        "1",
        dxf_path.name,
    ]

    subprocess.run(cmd, check=True)
    return dwg_path.exists()


def normalize_parameters(parameters: dict[str, Any]) -> dict[str, float]:
    result: dict[str, float] = {}

    for key, value in parameters.items():
        if value is None or value == "":
            continue
        result[str(key)] = float(value)

    return result


def generate(request: dict[str, Any]) -> dict[str, Any]:
    template_code = request["template_code"]
    parameters = normalize_parameters(request.get("parameters", {}))

    template = load_template(request)
    dxf_path, dwg_path = build_output_paths(request)

    generate_dxf_from_template(
        template=template,
        output_path=dxf_path,
        parameters=parameters,
    )

    make_dwg = bool(request.get("make_dwg", False))
    dwg_created = False
    if make_dwg:
        dwg_created = convert_dxf_to_dwg(
            dxf_path=dxf_path,
            dwg_path=dwg_path,
            oda_converter_exe=request.get("oda_converter_exe"),
        )

    return {
        "success": True,
        "template_code": template_code,
        "dxf_path": str(dxf_path),
        "dwg_path": str(dwg_path) if dwg_created else "",
        "message": "DXF created. DWG created." if dwg_created else "DXF created.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate DXF drawing for 1C")
    parser.add_argument("--input", required=True, help="Path to request JSON")
    parser.add_argument("--output", required=True, help="Path to result JSON")
    args = parser.parse_args()

    output_path = Path(args.output)

    try:
        request = load_json(Path(args.input))
        result = generate(request)
        write_json(output_path, result)
        return 0

    except Exception as error:
        result = {
            "success": False,
            "dxf_path": "",
            "dwg_path": "",
            "message": "Generation failed",
            "error": str(error),
            "traceback": traceback.format_exc(),
        }
        write_json(output_path, result)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
