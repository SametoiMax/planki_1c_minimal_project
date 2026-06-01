"""
Minimal DXF drawing engine for 1C integration.

This file is intentionally self-contained. It was consolidated from the GitHub
project generator modules so that the 1C-side project has a minimal number of
Python modules.

Original source map:
- app/generator/main.py
- app/generator/drawing.py
- app/generator/geometry.py
- app/generator/formulas.py
- app/generator/profile.py
- app/generator/hooks.py
- app/generator/labels.py
- app/generator/dimensions.py
- app/generator/markers.py
- app/generator/angles.py
- app/generator/obstacles.py
- app/generator/settings.py
"""

from __future__ import annotations

import math
from typing import Any

import ezdxf
from ezdxf.enums import TextEntityAlignment


Point = tuple[float, float]
Segment = tuple[Point, Point]
Box = tuple[float, float, float, float]


CAD_STYLES: dict[str, dict[str, Any]] = {
    "profile": {
        "layer": "PROFILE",
        "color": 7,
        "lineweight": 100,
        "width": 3,
    },
    "dimensions": {
        "layer": "DIMENSIONS",
        "color": 8,
        "lineweight": 25,
    },
    "text": {
        "layer": "TEXT",
        "color": 7,
        "lineweight": 25,
        "height": 8,
    },
}

PROFILE_LAYER = CAD_STYLES["profile"]["layer"]
DIM_LAYER = CAD_STYLES["dimensions"]["layer"]
TEXT_LAYER = CAD_STYLES["text"]["layer"]

PROFILE_WIDTH_SCALE = 2 / 3
MAIN_PROFILE_WIDTH_FACTOR = 0.5
HOOK_SPAN_FACTOR = 0.5
DIMENSION_HOOK_CLEARANCE_FACTOR = 4 / 3
DIMENSION_LINEWEIGHT = 60
ROUND_DISC_SEGMENTS = 32
DIMENSION_TEXT_GAP = 5
DIMENSION_EXTENSION_BACKSTEP = 6


# -----------------------------
# Formula helpers
# -----------------------------

def fmt(value: float) -> str:
    if value == int(value):
        return str(int(value))
    return str(round(value, 2))


def resolve_value(value: Any, parameters: dict[str, float]) -> float:
    """Resolve a numeric value or a safe expression using parameters."""
    if isinstance(value, str):
        safe_locals = {key: float(val) for key, val in parameters.items()}
        safe_locals.update(
            {
                "sin": math.sin,
                "cos": math.cos,
                "tan": math.tan,
                "radians": math.radians,
                "degrees": math.degrees,
                "pi": math.pi,
            }
        )

        try:
            return float(eval(value, {"__builtins__": {}}, safe_locals))
        except NameError:
            raise ValueError(f"Missing parameter in expression: {value}") from None
        except Exception as error:
            raise ValueError(f"Invalid expression: {value}. {error}") from error

    return float(value)


def resolve_point(point: list[Any], parameters: dict[str, float]) -> Point:
    return resolve_value(point[0], parameters), resolve_value(point[1], parameters)


# -----------------------------
# Geometry helpers
# -----------------------------

def get_vector(start: Point, end: Point) -> Point:
    return end[0] - start[0], end[1] - start[1]


def get_distance(start: Point, end: Point) -> float:
    dx, dy = get_vector(start, end)
    return math.sqrt(dx * dx + dy * dy)


def normalize(vector: Point) -> Point:
    x, y = vector
    length = math.sqrt(x * x + y * y)
    if length == 0:
        raise ValueError("Zero length vector")
    return x / length, y / length


def rotate_clockwise(vector: Point) -> Point:
    x, y = vector
    return y, -x


def rotate_counterclockwise(vector: Point) -> Point:
    x, y = vector
    return -y, x


def rotate_vector(vector: Point, angle_radians: float) -> Point:
    cos_a = math.cos(angle_radians)
    sin_a = math.sin(angle_radians)
    return vector[0] * cos_a - vector[1] * sin_a, vector[0] * sin_a + vector[1] * cos_a


def get_left_normal(start: Point, end: Point) -> Point:
    return rotate_counterclockwise(normalize(get_vector(start, end)))


def get_right_normal(start: Point, end: Point) -> Point:
    return rotate_clockwise(normalize(get_vector(start, end)))


def offset_point(point: Point, normal: Point, distance: float) -> Point:
    return point[0] + normal[0] * distance, point[1] + normal[1] * distance


def add_vectors(*vectors: Point) -> Point:
    return sum(vector[0] for vector in vectors), sum(vector[1] for vector in vectors)


def scale_vector(vector: Point, factor: float) -> Point:
    return vector[0] * factor, vector[1] * factor


def get_angle_degrees(start: Point, end: Point) -> float:
    dx, dy = get_vector(start, end)
    return math.degrees(math.atan2(dy, dx))


def get_arc_segments(center: Point, radius: float, start_angle: float, end_angle: float, steps: int = 16) -> list[Segment]:
    if steps < 1:
        steps = 1

    points: list[Point] = []
    for step in range(steps + 1):
        angle = math.radians(start_angle + (end_angle - start_angle) * step / steps)
        points.append((center[0] + math.cos(angle) * radius, center[1] + math.sin(angle) * radius))

    return list(zip(points[:-1], points[1:]))


def get_semicircle_segments(start: Point, end: Point, arc_side_direction: Point, steps: int = 16) -> list[Segment]:
    chord_length = get_distance(start, end)
    if chord_length == 0:
        return []

    center = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
    radius = chord_length / 2
    start_vector = normalize((start[0] - center[0], start[1] - center[1]))
    side_direction = normalize(arc_side_direction)

    positive_mid = rotate_vector(start_vector, math.pi / 2)
    negative_mid = rotate_vector(start_vector, -math.pi / 2)
    positive_score = positive_mid[0] * side_direction[0] + positive_mid[1] * side_direction[1]
    negative_score = negative_mid[0] * side_direction[0] + negative_mid[1] * side_direction[1]
    sign = 1 if positive_score >= negative_score else -1

    points: list[Point] = []
    for step in range(max(1, steps) + 1):
        angle = sign * math.pi * step / max(1, steps)
        direction = rotate_vector(start_vector, angle)
        points.append((center[0] + direction[0] * radius, center[1] + direction[1] * radius))

    return list(zip(points[:-1], points[1:]))


# -----------------------------
# Settings
# -----------------------------

def get_template_default(template: dict, name: str, fallback: float) -> float:
    return float(template.get("defaults", {}).get(name, fallback))


def get_base_profile_width(template: dict) -> float:
    return get_template_default(
        template=template,
        name="profile_width",
        fallback=CAD_STYLES["profile"]["width"],
    ) * PROFILE_WIDTH_SCALE


def get_main_profile_width(template: dict) -> float:
    return get_base_profile_width(template=template) * MAIN_PROFILE_WIDTH_FACTOR


def get_hook_width(template: dict) -> float:
    return get_main_profile_width(template=template)


def get_dimension_attribs() -> dict[str, Any]:
    return {
        "layer": DIM_LAYER,
        "color": CAD_STYLES["dimensions"]["color"],
        "lineweight": DIMENSION_LINEWEIGHT,
    }


# -----------------------------
# DXF primitives
# -----------------------------

def setup_document():
    doc = ezdxf.new("R2010")

    for style in CAD_STYLES.values():
        layer_name = style["layer"]

        if layer_name not in doc.layers:
            doc.layers.new(layer_name)

        layer = doc.layers.get(layer_name)
        layer.dxf.color = style["color"]
        layer.dxf.lineweight = style["lineweight"]

    return doc


def add_text(msp, text: str, position: Point, height: float | None = None, rotation: float = 0):
    if height is None:
        height = CAD_STYLES["text"]["height"]

    msp.add_text(
        text,
        dxfattribs={
            "height": height,
            "rotation": rotation,
            "layer": TEXT_LAYER,
            "color": CAD_STYLES["text"]["color"],
            "lineweight": CAD_STYLES["text"]["lineweight"],
        },
    ).set_placement(position)


def add_centered_text(msp, text: str, position: Point, height: float | None = None, rotation: float = 0):
    if height is None:
        height = CAD_STYLES["text"]["height"]

    msp.add_text(
        text,
        dxfattribs={
            "height": height,
            "rotation": rotation,
            "layer": TEXT_LAYER,
            "color": CAD_STYLES["text"]["color"],
            "lineweight": CAD_STYLES["text"]["lineweight"],
        },
    ).set_placement(position, align=TextEntityAlignment.MIDDLE_CENTER)


def estimate_text_size(text: str, height: float) -> tuple[float, float]:
    return max(height * 0.65 * len(text), height * 0.65), height


def add_profile_path(msp, points: list[tuple[float, float, float]], width: float):
    if len(points) < 2:
        return

    msp.add_lwpolyline(
        points,
        format="xyb",
        dxfattribs={
            "layer": PROFILE_LAYER,
            "color": CAD_STYLES["profile"]["color"],
            "lineweight": CAD_STYLES["profile"]["lineweight"],
            "const_width": width,
        },
    )


def add_filled_disc(msp, center: Point, radius: float, segments: int = ROUND_DISC_SEGMENTS):
    if radius <= 0:
        return

    points = []
    for index in range(max(8, segments)):
        angle = 2 * math.pi * index / max(8, segments)
        points.append((center[0] + math.cos(angle) * radius, center[1] + math.sin(angle) * radius))

    hatch = msp.add_hatch(
        color=CAD_STYLES["profile"]["color"],
        dxfattribs={"layer": CAD_STYLES["profile"]["layer"]},
    )
    hatch.paths.add_polyline_path(points, is_closed=True)


def add_rounded_profile_path(msp, points: list[tuple[float, float, float]], width: float):
    add_profile_path(msp=msp, points=points, width=width)

    radius = width / 2
    seen: set[tuple[int, int]] = set()
    for point in points:
        center = (point[0], point[1])
        key = (round(center[0] * 1000), round(center[1] * 1000))
        if key in seen:
            continue
        seen.add(key)
        add_filled_disc(msp=msp, center=center, radius=radius)


def get_tick_segment(position: Point, direction: Point, size: float = 6) -> Segment:
    x, y = position
    dx, dy = normalize(direction)
    angle = math.radians(45)
    tick_dx = dx * math.cos(angle) - dy * math.sin(angle)
    tick_dy = dx * math.sin(angle) + dy * math.cos(angle)
    half = size / 2
    return (x - tick_dx * half, y - tick_dy * half), (x + tick_dx * half, y + tick_dy * half)


def add_tick(msp, position: Point, direction: Point, size: float = 15):
    start, end = get_tick_segment(position=position, direction=direction, size=size)
    msp.add_line(start, end, dxfattribs=get_dimension_attribs())


def get_angle_tick_segment(center: Point, radius: float, angle_degrees: float, size: float = 15) -> Segment:
    angle = math.radians(angle_degrees)
    point = (center[0] + math.cos(angle) * radius, center[1] + math.sin(angle) * radius)
    tangent = (-math.sin(angle), math.cos(angle))
    tx, ty = normalize(tangent)
    tick_angle = math.radians(45)
    tick_dx = tx * math.cos(tick_angle) - ty * math.sin(tick_angle)
    tick_dy = tx * math.sin(tick_angle) + ty * math.cos(tick_angle)
    half = size / 2
    return (point[0] - tick_dx * half, point[1] - tick_dy * half), (point[0] + tick_dx * half, point[1] + tick_dy * half)


def add_angle_tick(msp, center: Point, radius: float, angle_degrees: float, size: float = 15):
    start, end = get_angle_tick_segment(center=center, radius=radius, angle_degrees=angle_degrees, size=size)
    msp.add_line(start, end, dxfattribs=get_dimension_attribs())


# -----------------------------
# Labels
# -----------------------------

def get_label_text_position(anchor: Point, direction: Point, text_width: float, text_height: float) -> Point:
    direction = normalize(direction)
    x, y = anchor

    if direction[0] < -0.15:
        x -= text_width
    elif abs(direction[0]) <= 0.15:
        x -= text_width / 2

    if direction[1] < -0.15:
        y -= text_height
    elif abs(direction[1]) <= 0.15:
        y -= text_height / 2

    return x, y


def get_label_box(position: Point, text_width: float, text_height: float) -> Box:
    x, y = position
    return x, y, x + text_width, y + text_height


def get_box_segments(box: Box) -> list[Segment]:
    min_x, min_y, max_x, max_y = box
    return [
        ((min_x, min_y), (max_x, min_y)),
        ((max_x, min_y), (max_x, max_y)),
        ((max_x, max_y), (min_x, max_y)),
        ((min_x, max_y), (min_x, min_y)),
    ]


def point_in_box(point: Point, box: Box) -> bool:
    min_x, min_y, max_x, max_y = box
    return min_x <= point[0] <= max_x and min_y <= point[1] <= max_y


def orientation(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def segments_intersect(first: Segment, second: Segment) -> bool:
    a, b = first
    c, d = second
    return orientation(a, b, c) * orientation(a, b, d) < 0 and orientation(c, d, a) * orientation(c, d, b) < 0


def segment_intersects_box(segment: Segment, box: Box) -> bool:
    start, end = segment
    if point_in_box(start, box) or point_in_box(end, box):
        return True
    return any(segments_intersect(segment, edge) for edge in get_box_segments(box))


def point_to_segment_distance(point: Point, segment: Segment) -> float:
    start, end = segment
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    length_squared = dx * dx + dy * dy

    if length_squared == 0:
        return get_distance(point, start)

    t = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length_squared
    t = max(0.0, min(1.0, t))
    projection = (start[0] + dx * t, start[1] + dy * t)
    return get_distance(point, projection)


def box_center(box: Box) -> Point:
    min_x, min_y, max_x, max_y = box
    return (min_x + max_x) / 2, (min_y + max_y) / 2


def box_to_segment_distance(box: Box, segment: Segment) -> float:
    center = box_center(box)
    points = [center, (box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3])]
    return min(point_to_segment_distance(point, segment) for point in points)


def score_label_box(box: Box, anchor: Point, obstacles: list[Segment], candidate_index: int) -> float:
    score = get_distance(anchor, box_center(box)) * 2 + candidate_index * 20

    for obstacle in obstacles:
        if segment_intersects_box(obstacle, box):
            score += 10000
            continue

        distance = box_to_segment_distance(box, obstacle)
        if distance < 2:
            score += (2 - distance) * 600
        elif distance < 6:
            score += (6 - distance) * 60

    return score


def unique_directions(directions: list[Point]) -> list[Point]:
    result: list[Point] = []
    seen: set[tuple[int, int]] = set()

    for direction in directions:
        try:
            normalized = normalize(direction)
        except ValueError:
            continue

        key = (round(normalized[0] * 1000), round(normalized[1] * 1000))
        if key in seen:
            continue
        seen.add(key)
        result.append(normalized)

    return result


def choose_label_position(
    anchor: Point,
    preferred_directions: list[Point],
    gap: float,
    text_width: float,
    text_height: float,
    obstacles: list[Segment] | None = None,
) -> Point:
    directions = unique_directions(preferred_directions)
    obstacle_segments = obstacles or []
    best_position: Point | None = None
    best_score: float | None = None
    candidate_index = 0

    for distance_multiplier in (1.0, 1.35, 1.75):
        distance = gap * distance_multiplier
        for direction in directions:
            candidate_anchor = (anchor[0] + direction[0] * distance, anchor[1] + direction[1] * distance)
            position = get_label_text_position(candidate_anchor, direction, text_width, text_height)
            box = get_label_box(position, text_width, text_height)
            score = score_label_box(box, anchor, obstacle_segments, candidate_index)
            candidate_index += 1

            if best_score is None or score < best_score:
                best_score = score
                best_position = position

    return best_position if best_position is not None else anchor


def draw_auto_label(
    msp,
    text: str,
    anchor: Point,
    preferred_directions: list[Point],
    gap: float,
    obstacles: list[Segment] | None = None,
    height: float = 2.5,
    rotation: float = 0,
):
    text_width, text_height = estimate_text_size(text=text, height=height)
    position = choose_label_position(
        anchor=anchor,
        preferred_directions=preferred_directions,
        gap=gap,
        text_width=text_width,
        text_height=text_height,
        obstacles=obstacles,
    )
    add_text(msp=msp, text=text, position=position, height=height, rotation=rotation)


# -----------------------------
# Profile
# -----------------------------

def add_point_unique(points: list[tuple[float, float, float]], point: tuple[float, float, float]):
    if not points:
        points.append(point)
        return

    last_x, last_y, _ = points[-1]
    x, y, _ = point

    if abs(last_x - x) < 0.0001 and abs(last_y - y) < 0.0001:
        return

    points.append(point)


def add_profile_line_label(msp, element: dict, start: Point, end: Point, parameters: dict[str, float]):
    label = element.get("label")
    if not label:
        return

    line_vector = get_vector(start, end)
    line_direction = normalize(line_vector)

    position = element.get("label_position", "middle")
    if position == "start":
        position_value = 0
    elif position == "end":
        position_value = 1
    elif position == "middle":
        position_value = 0.5
    else:
        position_value = resolve_value(position, parameters)

    base = (start[0] + line_vector[0] * position_value, start[1] + line_vector[1] * position_value)

    side = element.get("label_side", "left")
    if side == "left":
        side_direction = get_left_normal(start, end)
    elif side == "right":
        side_direction = get_right_normal(start, end)
    else:
        raise ValueError(f"Unknown profile line label side: {side}")

    along_offset = resolve_value(element.get("label_along_offset", 0), parameters)
    side_offset = resolve_value(element.get("label_side_offset", 12), parameters)

    label_position = (
        base[0] + line_direction[0] * along_offset + side_direction[0] * side_offset,
        base[1] + line_direction[1] * along_offset + side_direction[1] * side_offset,
    )

    add_text(
        msp=msp,
        text=label,
        position=label_position,
        height=element.get("label_height", CAD_STYLES["text"]["height"]),
        rotation=element.get("label_rotation", 0),
    )


def build_named_lines(template: dict, parameters: dict[str, float]) -> dict[str, dict[str, Point]]:
    profile = template["profile"]
    if profile.get("type") != "connected_path":
        raise ValueError("Only profile.type='connected_path' is supported")

    lines = {}
    for element in profile["elements"]:
        if element["type"] != "line":
            raise ValueError(f"Unsupported profile element type: {element['type']}")

        name = element["name"]
        lines[name] = {"start": resolve_point(element["start"], parameters), "end": resolve_point(element["end"], parameters)}

    return lines


def build_profile_path(lines: dict[str, dict[str, Point]], template: dict) -> list[tuple[float, float, float]]:
    points: list[tuple[float, float, float]] = []

    for element in template["profile"]["elements"]:
        line = lines[element["name"]]
        start = line["start"]
        end = line["end"]
        add_point_unique(points, (start[0], start[1], 0))
        add_point_unique(points, (end[0], end[1], 0))

    return points


def draw_profile(msp, template: dict, lines: dict[str, dict[str, Point]], parameters: dict[str, float]):
    profile_width = get_main_profile_width(template=template)
    points = build_profile_path(lines, template)
    add_rounded_profile_path(msp=msp, points=points, width=profile_width)

    for element in template["profile"]["elements"]:
        line = lines[element["name"]]
        add_profile_line_label(msp=msp, element=element, start=line["start"], end=line["end"], parameters=parameters)


# -----------------------------
# Hooks
# -----------------------------

def get_actual_hook_arc_points(geometry: dict[str, Any], steps: int = 24) -> list[Point]:
    start = geometry["p1"]
    end = geometry["p2"]
    bulge = float(geometry["bulge"])

    if bulge == 0:
        return [start, end]

    chord_length = get_distance(start, end)
    if chord_length == 0:
        return [start]

    center = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
    radius = chord_length / 2
    start_vector = normalize((start[0] - center[0], start[1] - center[1]))
    sign = 1 if bulge > 0 else -1

    points: list[Point] = []
    for step in range(max(1, steps) + 1):
        angle = sign * math.pi * step / max(1, steps)
        direction = rotate_vector(start_vector, angle)
        points.append((center[0] + direction[0] * radius, center[1] + direction[1] * radius))

    return points


def get_single_hook_geometry(hook: dict, lines: dict[str, dict[str, Point]], template: dict) -> dict[str, Any]:
    attach_to = hook["attach_to"]
    position = hook["position"]

    if attach_to not in lines:
        raise ValueError(f"Hook target line not found: {attach_to}")

    line = lines[attach_to]
    line_start = line["start"]
    line_end = line["end"]
    width = get_hook_width(template=template)
    length = float(hook["length"])
    angle = float(hook.get("angle", 90))

    if angle != 90:
        raise ValueError("Only 90 degree hooks are supported for now")

    line_direction = normalize(get_vector(line_start, line_end))
    hook_gap = float(hook.get("gap", length)) * HOOK_SPAN_FACTOR
    tail_length = float(hook.get("tail_length", length))
    join_overlap = width * 1.6
    inner_join_overlap = width * 0.28
    arc_steps = int(hook.get("arc_obstacle_steps", 16))

    if position == "start":
        base_point = line_start
        side = hook.get("side", "right")

        if side == "right":
            side_direction = rotate_clockwise(line_direction)
            bulge = 1
        elif side == "left":
            side_direction = rotate_counterclockwise(line_direction)
            bulge = -1
        else:
            raise ValueError(f"Unknown hook side: {side}")

        p0 = (base_point[0] + line_direction[0] * join_overlap, base_point[1] + line_direction[1] * join_overlap)
        p1 = base_point
        p2 = (base_point[0] + side_direction[0] * hook_gap, base_point[1] + side_direction[1] * hook_gap)
        p3 = (p2[0] + line_direction[0] * tail_length, p2[1] + line_direction[1] * tail_length)
        inner_patch_start = (p2[0] - line_direction[0] * inner_join_overlap, p2[1] - line_direction[1] * inner_join_overlap)
        arc_side_direction = line_direction

    elif position == "end":
        base_point = line_end
        side = hook.get("side", "right")

        if side == "right":
            side_direction = rotate_clockwise(line_direction)
            bulge = -1
        elif side == "left":
            side_direction = rotate_counterclockwise(line_direction)
            bulge = 1
        else:
            raise ValueError(f"Unknown hook side: {side}")

        back_direction = (-line_direction[0], -line_direction[1])
        p0 = (base_point[0] + back_direction[0] * join_overlap, base_point[1] + back_direction[1] * join_overlap)
        p1 = base_point
        p2 = (base_point[0] + side_direction[0] * hook_gap, base_point[1] + side_direction[1] * hook_gap)
        p3 = (p2[0] + back_direction[0] * tail_length, p2[1] + back_direction[1] * tail_length)
        inner_patch_start = (p2[0] - back_direction[0] * inner_join_overlap, p2[1] - back_direction[1] * inner_join_overlap)
        arc_side_direction = back_direction

    else:
        raise ValueError(f"Unknown hook position: {position}")

    return {
        "width": width,
        "base": base_point,
        "p0": p0,
        "p1": p1,
        "p2": p2,
        "p3": p3,
        "inner_patch_start": inner_patch_start,
        "inner_patch_end": p3,
        "line_direction": line_direction,
        "side_direction": side_direction,
        "arc_side_direction": arc_side_direction,
        "arc_steps": arc_steps,
        "bulge": bulge,
        "position": position,
    }


def get_single_hook_segments(geometry: dict[str, Any]) -> list[Segment]:
    arc_segments = get_semicircle_segments(
        start=geometry["p1"],
        end=geometry["p2"],
        arc_side_direction=geometry["arc_side_direction"],
        steps=geometry["arc_steps"],
    )

    return [
        (geometry["p0"], geometry["p1"]),
        *arc_segments,
        (geometry["p2"], geometry["p3"]),
        (geometry["inner_patch_start"], geometry["inner_patch_end"]),
    ]


def get_actual_hook_points(geometry: dict[str, Any]) -> list[Point]:
    return [
        geometry["p0"],
        geometry["p1"],
        *get_actual_hook_arc_points(geometry=geometry, steps=int(geometry.get("arc_steps", 24))),
        geometry["p2"],
        geometry["p3"],
        geometry["inner_patch_start"],
        geometry["inner_patch_end"],
    ]


def get_dimension_normal_for_hook(hook: dict, template: dict, lines: dict[str, dict[str, Point]]) -> Point | None:
    attach_to = hook.get("attach_to")
    if not attach_to or attach_to not in lines:
        return None

    for dim in template.get("dimensions", []):
        if dim.get("type") != "parallel_to_line" or dim.get("target") != attach_to:
            continue

        line = lines[attach_to]
        line_direction = normalize(get_vector(line["start"], line["end"]))
        side = dim.get("side", "left")

        if side == "left":
            return rotate_counterclockwise(line_direction)
        if side == "right":
            return rotate_clockwise(line_direction)

        raise ValueError(f"Unknown dimension side: {side}")

    return None


def negate_vector(vector: Point) -> Point:
    return -vector[0], -vector[1]


def get_hook_label_preferred_directions(label: str, geometry: dict[str, Any], hook: dict, template: dict, lines: dict[str, dict[str, Point]]) -> list[Point]:
    fixed_direction = hook.get("label_fixed_direction")
    line_direction = geometry["line_direction"]
    side_direction = geometry["side_direction"]
    opposite_line_direction = negate_vector(line_direction)
    opposite_side_direction = negate_vector(side_direction)
    dimension_normal = get_dimension_normal_for_hook(hook=hook, template=template, lines=lines)
    opposite_dimension = negate_vector(dimension_normal) if dimension_normal is not None else side_direction

    manual_directions = {
        "line_forward": line_direction,
        "line_back": opposite_line_direction,
        "hook_side": side_direction,
        "opposite_hook_side": opposite_side_direction,
        "line_left": rotate_counterclockwise(line_direction),
        "line_right": rotate_clockwise(line_direction),
        "opposite_dimension": opposite_dimension,
    }
    if fixed_direction in manual_directions:
        first = manual_directions[fixed_direction]
        return [first, side_direction, opposite_dimension, add_vectors(first, side_direction)]

    fixed_side = hook.get("label_fixed_side")
    if fixed_side == "left":
        return [(-1, 0), side_direction, opposite_dimension]
    if fixed_side == "right":
        return [(1, 0), side_direction, opposite_dimension]

    normalized_label = label.strip().upper()
    if normalized_label == "Z1":
        primary = add_vectors(side_direction, opposite_line_direction)
        secondary = side_direction
        tertiary = add_vectors(opposite_dimension, opposite_line_direction)
    elif normalized_label == "Z2":
        primary = add_vectors(side_direction, opposite_line_direction)
        secondary = opposite_dimension
        tertiary = side_direction
    else:
        primary = side_direction
        secondary = opposite_dimension
        tertiary = add_vectors(side_direction, line_direction)

    return [
        primary,
        secondary,
        tertiary,
        add_vectors(side_direction, line_direction),
        add_vectors(side_direction, opposite_line_direction),
        line_direction,
        opposite_line_direction,
        opposite_side_direction,
    ]


def add_fixed_hook_label(
    msp,
    label: str,
    geometry: dict[str, Any],
    hook: dict,
    template: dict,
    lines: dict[str, dict[str, Point]],
    avoidance_lines: list[Segment] | None = None,
):
    height = float(hook.get("label_height", CAD_STYLES["text"]["height"]))
    rotation = float(hook.get("label_rotation", 0))
    gap = float(hook.get("label_fixed_gap", max(10, geometry["width"] * 4)))
    preferred_directions = get_hook_label_preferred_directions(label=label, geometry=geometry, hook=hook, template=template, lines=lines)
    label_obstacles = (avoidance_lines or []) + get_single_hook_segments(geometry=geometry)

    draw_auto_label(
        msp=msp,
        text=label,
        anchor=geometry["base"],
        preferred_directions=preferred_directions,
        gap=gap,
        obstacles=label_obstacles,
        height=height,
        rotation=rotation,
    )


def draw_single_hook(msp, hook: dict, lines: dict[str, dict[str, Point]], template: dict, avoidance_lines: list[Segment] | None = None):
    geometry = get_single_hook_geometry(hook=hook, lines=lines, template=template)
    width = geometry["width"]
    points = [
        (geometry["p0"][0], geometry["p0"][1], 0),
        (geometry["p1"][0], geometry["p1"][1], geometry["bulge"]),
        (geometry["p2"][0], geometry["p2"][1], 0),
        (geometry["p3"][0], geometry["p3"][1], 0),
    ]

    add_rounded_profile_path(msp=msp, points=points, width=width)
    add_rounded_profile_path(
        msp=msp,
        points=[
            (geometry["inner_patch_start"][0], geometry["inner_patch_start"][1], 0),
            (geometry["inner_patch_end"][0], geometry["inner_patch_end"][1], 0),
        ],
        width=width,
    )

    label = hook.get("label")
    if label:
        add_fixed_hook_label(
            msp=msp,
            label=str(label),
            geometry=geometry,
            hook=hook,
            template=template,
            lines=lines,
            avoidance_lines=avoidance_lines,
        )


def draw_hooks(msp, template: dict, lines: dict[str, dict[str, Point]], parameters: dict[str, float], avoidance_lines: list[Segment] | None = None):
    width = get_hook_width(template=template)

    for hook in template.get("hooks", []):
        hook_type = hook.get("type")

        if hook_type == "hook":
            draw_single_hook(msp=msp, hook=hook, lines=lines, template=template, avoidance_lines=avoidance_lines)
        elif hook_type == "line":
            start = resolve_point(hook["start"], parameters)
            end = resolve_point(hook["end"], parameters)
            add_rounded_profile_path(msp=msp, points=[(start[0], start[1], 0), (end[0], end[1], 0)], width=width)
        else:
            raise ValueError(f"Unknown hook type: {hook_type}")


# -----------------------------
# Dimensions
# -----------------------------

def get_dimension_normal(start: Point, end: Point, side: str) -> Point:
    line_direction = normalize(get_vector(start, end))

    if side == "left":
        return rotate_counterclockwise(line_direction)
    if side == "right":
        return rotate_clockwise(line_direction)

    raise ValueError(f"Unknown dimension side: {side}")


def get_hook_projection_extent(geometry: dict[str, Any], normal: Point) -> float:
    base_point = geometry["base"]
    max_projection = 0.0

    for point in get_actual_hook_points(geometry=geometry):
        projection = (point[0] - base_point[0]) * normal[0] + (point[1] - base_point[1]) * normal[1]
        max_projection = max(max_projection, projection)

    return max_projection + float(geometry["width"]) / 2


def get_hook_line_extension(geometry: dict[str, Any], line_direction: Point) -> float:
    base_point = geometry["base"]

    if geometry["position"] == "start":
        extend_direction = (-line_direction[0], -line_direction[1])
    elif geometry["position"] == "end":
        extend_direction = line_direction
    else:
        return 0.0

    max_projection = 0.0
    for point in get_actual_hook_points(geometry=geometry):
        projection = (point[0] - base_point[0]) * extend_direction[0] + (point[1] - base_point[1]) * extend_direction[1]
        max_projection = max(max_projection, projection)

    return max_projection + float(geometry["width"]) / 2


def get_dimension_hook_data(
    dim: dict,
    parameters: dict[str, float],
    normal: Point,
    line_direction: Point,
    template: dict,
    lines: dict[str, dict[str, Point]],
) -> tuple[float, float, float, float, float]:
    target_name = dim["target"]
    profile_width = get_main_profile_width(template=template)
    profile_gap = profile_width * 2
    hook_clearance = resolve_value(dim.get("hook_clearance", max(8, profile_width * 4)), parameters) * DIMENSION_HOOK_CLEARANCE_FACTOR
    hook_line_clearance = resolve_value(dim.get("hook_line_clearance", max(1, get_hook_width(template=template) * 0.5)), parameters)
    start_gap = profile_gap
    end_gap = profile_gap
    required_offset = 0.0
    start_line_extend = 0.0
    end_line_extend = 0.0

    for hook in template.get("hooks", []):
        if hook.get("type") != "hook" or hook.get("attach_to") != target_name:
            continue

        geometry = get_single_hook_geometry(hook=hook, lines=lines, template=template)
        line_extend = get_hook_line_extension(geometry=geometry, line_direction=line_direction) + hook_line_clearance

        if geometry["position"] == "start":
            start_line_extend = max(start_line_extend, line_extend)
        elif geometry["position"] == "end":
            end_line_extend = max(end_line_extend, line_extend)

        side_direction = geometry["side_direction"]
        if side_direction[0] * normal[0] + side_direction[1] * normal[1] < 0.5:
            continue

        hook_extent = get_hook_projection_extent(geometry=geometry, normal=normal)
        required_offset = max(required_offset, hook_extent + hook_clearance)

        if geometry["position"] == "start":
            start_gap = max(start_gap, hook_extent)
        elif geometry["position"] == "end":
            end_gap = max(end_gap, hook_extent)

    return start_gap, end_gap, required_offset, start_line_extend, end_line_extend


def get_extension_front_start(point: Point, normal: Point, gap: float, offset: float) -> Point:
    return offset_point(point, normal, min(gap, offset))


def get_extension_back_start(point: Point, normal: Point, gap: float, offset: float, backstep: float) -> Point:
    front_distance = min(gap, offset)
    return offset_point(point, normal, front_distance - backstep)


def get_parallel_dimension_geometry(
    dim: dict,
    parameters: dict[str, float],
    lines: dict[str, dict[str, Point]],
    template: dict | None = None,
) -> dict[str, Any]:
    target_name = dim["target"]
    line = lines[target_name]
    p1 = line["start"]
    p2 = line["end"]
    offset = resolve_value(dim.get("offset", 22), parameters)
    side = dim.get("side", "left")
    normal = get_dimension_normal(start=p1, end=p2, side=side)
    line_direction = normalize(get_vector(p1, p2))
    extension_backstep = resolve_value(dim.get("extension_backstep", DIMENSION_EXTENSION_BACKSTEP), parameters)

    profile_gap = get_main_profile_width(template=template) * 2 if template is not None else CAD_STYLES["profile"]["width"] * 2
    start_gap = profile_gap
    end_gap = profile_gap
    start_line_extend = 0.0
    end_line_extend = 0.0

    if template is not None:
        start_gap, end_gap, required_offset, start_line_extend, end_line_extend = get_dimension_hook_data(
            dim=dim,
            parameters=parameters,
            normal=normal,
            line_direction=line_direction,
            template=template,
            lines=lines,
        )
        offset = max(offset, required_offset)

    p1_dimension = (
        p1[0] - line_direction[0] * start_line_extend,
        p1[1] - line_direction[1] * start_line_extend,
    )
    p2_dimension = (
        p2[0] + line_direction[0] * end_line_extend,
        p2[1] + line_direction[1] * end_line_extend,
    )

    d1 = offset_point(p1_dimension, normal, offset)
    d2 = offset_point(p2_dimension, normal, offset)
    e1_front_start = get_extension_front_start(p1_dimension, normal, start_gap, offset)
    e2_front_start = get_extension_front_start(p2_dimension, normal, end_gap, offset)

    return {
        "p1": p1_dimension,
        "p2": p2_dimension,
        "normal": normal,
        "d1": d1,
        "d2": d2,
        "e1_back_start": get_extension_back_start(p1_dimension, normal, start_gap, offset, extension_backstep),
        "e1_start": e1_front_start,
        "e1_end": d1,
        "e2_back_start": get_extension_back_start(p2_dimension, normal, end_gap, offset, extension_backstep),
        "e2_start": e2_front_start,
        "e2_end": d2,
    }


def get_parallel_dimension_segments(
    dim: dict,
    parameters: dict[str, float],
    lines: dict[str, dict[str, Point]],
    template: dict | None = None,
) -> list[Segment]:
    geometry = get_parallel_dimension_geometry(dim=dim, parameters=parameters, lines=lines, template=template)
    d1 = geometry["d1"]
    d2 = geometry["d2"]
    dimension_direction = get_vector(d1, d2)

    return [
        (d1, d2),
        (geometry["e1_back_start"], geometry["e1_start"]),
        (geometry["e1_start"], geometry["e1_end"]),
        (geometry["e2_back_start"], geometry["e2_start"]),
        (geometry["e2_start"], geometry["e2_end"]),
        get_tick_segment(d1, direction=dimension_direction, size=15),
        get_tick_segment(d2, direction=dimension_direction, size=15),
    ]


def get_dimension_text_position(dim: dict, d1: Point, d2: Point, normal: Point, parameters: dict[str, float]) -> Point:
    gap = resolve_value(dim.get("text_gap", DIMENSION_TEXT_GAP), parameters)
    mid = ((d1[0] + d2[0]) / 2, (d1[1] + d2[1]) / 2)
    return offset_point(mid, normal, gap)


def draw_parallel_dimension(msp, dim: dict, parameters: dict[str, float], lines: dict[str, dict[str, Point]], template: dict | None = None):
    param_name = dim["param"]
    if param_name not in parameters:
        raise ValueError(f"Missing dimension parameter: {param_name}")

    target_name = dim["target"]
    if target_name not in lines:
        raise ValueError(f"Dimension target line not found: {target_name}")

    geometry = get_parallel_dimension_geometry(dim=dim, parameters=parameters, lines=lines, template=template)
    normal = geometry["normal"]
    d1 = geometry["d1"]
    d2 = geometry["d2"]

    attribs = get_dimension_attribs()
    msp.add_line(d1, d2, dxfattribs=attribs)
    msp.add_line(geometry["e1_back_start"], geometry["e1_start"], dxfattribs=attribs)
    msp.add_line(geometry["e1_start"], geometry["e1_end"], dxfattribs=attribs)
    msp.add_line(geometry["e2_back_start"], geometry["e2_start"], dxfattribs=attribs)
    msp.add_line(geometry["e2_start"], geometry["e2_end"], dxfattribs=attribs)

    dimension_direction = get_vector(d1, d2)
    add_tick(msp, d1, direction=dimension_direction, size=15)
    add_tick(msp, d2, direction=dimension_direction, size=15)

    text_position = get_dimension_text_position(dim=dim, d1=d1, d2=d2, normal=normal, parameters=parameters)

    if dim.get("text_rotation") == "auto":
        text_rotation = get_angle_degrees(d1, d2)
    else:
        text_rotation = dim.get("text_rotation", 0)

    add_centered_text(
        msp=msp,
        text=fmt(parameters[param_name]),
        position=text_position,
        height=dim.get("text_height", CAD_STYLES["text"]["height"]),
        rotation=text_rotation,
    )


def draw_dimensions(msp, template: dict, parameters: dict[str, float], lines: dict[str, dict[str, Point]]):
    for dim in template.get("dimensions", []):
        dim_type = dim.get("type")

        if dim_type == "parallel_to_line":
            draw_parallel_dimension(msp=msp, dim=dim, parameters=parameters, lines=lines, template=template)
        else:
            raise ValueError(f"Unknown dimension type: {dim_type}")


# -----------------------------
# Markers
# -----------------------------

def get_triangle_marker_points(tip: Point, line_direction: Point, side_direction: Point, height: float = 12, depth: float = 10) -> list[Point]:
    dx, dy = normalize(line_direction)
    sx, sy = normalize(side_direction)
    base_center = (tip[0] + sx * depth, tip[1] + sy * depth)
    half_height = height / 2
    p1 = (base_center[0] - dx * half_height, base_center[1] - dy * half_height)
    p2 = tip
    p3 = (base_center[0] + dx * half_height, base_center[1] + dy * half_height)
    return [p1, p2, p3]


def get_triangle_marker_segments(tip: Point, line_direction: Point, side_direction: Point, height: float = 12, depth: float = 10) -> list[Segment]:
    p1, p2, p3 = get_triangle_marker_points(tip=tip, line_direction=line_direction, side_direction=side_direction, height=height, depth=depth)
    return [(p1, p2), (p2, p3), (p3, p1)]


def add_triangle_marker(msp, tip: Point, line_direction: Point, side_direction: Point, height: float = 12, depth: float = 10):
    p1, p2, p3 = get_triangle_marker_points(tip=tip, line_direction=line_direction, side_direction=side_direction, height=height, depth=depth)
    msp.add_lwpolyline(
        [p1, p2, p3, p1],
        dxfattribs=get_dimension_attribs(),
    )


def get_marker_segments(marker: dict, parameters: dict[str, float], lines: dict[str, dict[str, Point]]) -> list[Segment]:
    target_name = marker["target"]
    line = lines[target_name]
    start = line["start"]
    end = line["end"]
    line_vector = get_vector(start, end)
    line_direction = normalize(line_vector)

    position = marker.get("position", 0.5)
    if position == "middle":
        position_value = 0.5
    elif position == "start":
        position_value = 0
    elif position == "end":
        position_value = 1
    else:
        position_value = resolve_value(position, parameters)

    point = (start[0] + line_vector[0] * position_value, start[1] + line_vector[1] * position_value)
    side = marker.get("side", "left")
    if side == "left":
        side_direction = get_left_normal(start, end)
    elif side == "right":
        side_direction = get_right_normal(start, end)
    else:
        raise ValueError(f"Unknown marker side: {side}")

    offset = resolve_value(marker.get("offset", 2), parameters)
    tip = offset_point(point=point, normal=side_direction, distance=offset)
    height = resolve_value(marker.get("height", 12), parameters)
    depth = resolve_value(marker.get("depth", 10), parameters)
    return get_triangle_marker_segments(tip=tip, line_direction=line_direction, side_direction=side_direction, height=height, depth=depth)


def draw_markers(msp, template: dict, parameters: dict[str, float], lines: dict[str, dict[str, Point]]):
    for marker in template.get("markers", []):
        marker_type = marker.get("type")
        if marker_type not in ("triangle", "thickness_triangle"):
            raise ValueError(f"Unknown marker type: {marker_type}")

        target_name = marker["target"]
        if target_name not in lines:
            raise ValueError(f"Marker target line not found: {target_name}")

        line = lines[target_name]
        start = line["start"]
        end = line["end"]
        line_vector = get_vector(start, end)
        line_direction = normalize(line_vector)

        position = marker.get("position", 0.5)
        if position == "middle":
            position_value = 0.5
        elif position == "start":
            position_value = 0
        elif position == "end":
            position_value = 1
        else:
            position_value = resolve_value(position, parameters)

        point = (start[0] + line_vector[0] * position_value, start[1] + line_vector[1] * position_value)
        side = marker.get("side", "left")
        if side == "left":
            side_direction = get_left_normal(start, end)
        elif side == "right":
            side_direction = get_right_normal(start, end)
        else:
            raise ValueError(f"Unknown marker side: {side}")

        offset = resolve_value(marker.get("offset", 2), parameters)
        tip = offset_point(point=point, normal=side_direction, distance=offset)
        height = resolve_value(marker.get("height", 12), parameters)
        depth = resolve_value(marker.get("depth", 10), parameters)

        add_triangle_marker(msp=msp, tip=tip, line_direction=line_direction, side_direction=side_direction, height=height, depth=depth)


# -----------------------------
# Angle marks
# -----------------------------

def get_angle_mark_geometry(mark: dict, parameters: dict[str, float], lines: dict[str, dict[str, Point]]):
    param_name = mark["param"]
    if param_name not in parameters:
        raise ValueError(f"Missing angle parameter: {param_name}")

    line_1_name = mark["line_1"]
    line_2_name = mark["line_2"]
    if line_1_name not in lines:
        raise ValueError(f"Angle line not found: {line_1_name}")
    if line_2_name not in lines:
        raise ValueError(f"Angle line not found: {line_2_name}")

    line_1 = lines[line_1_name]
    line_2 = lines[line_2_name]
    center = line_1["end"]
    radius = resolve_value(mark.get("radius", 28), parameters)
    angle_1 = get_angle_degrees(center, line_1["start"])
    angle_2 = get_angle_degrees(center, line_2["end"])
    draw_angle_1 = angle_1
    draw_angle_2 = angle_2

    while draw_angle_2 < draw_angle_1:
        draw_angle_2 += 360

    if mark.get("arc_side") == "other":
        draw_angle_1, draw_angle_2 = draw_angle_2, draw_angle_1 + 360

    return center, radius, draw_angle_1, draw_angle_2


def get_angle_mark_segments(mark: dict, parameters: dict[str, float], lines: dict[str, dict[str, Point]]) -> list[Segment]:
    center, radius, draw_angle_1, draw_angle_2 = get_angle_mark_geometry(mark=mark, parameters=parameters, lines=lines)
    angle_tick_size = resolve_value(mark.get("tick_size", 15), parameters)
    return (
        get_arc_segments(center=center, radius=radius, start_angle=draw_angle_1, end_angle=draw_angle_2)
        + [get_angle_tick_segment(center=center, radius=radius, angle_degrees=draw_angle_1, size=angle_tick_size)]
        + [get_angle_tick_segment(center=center, radius=radius, angle_degrees=draw_angle_2, size=angle_tick_size)]
    )


def draw_angle_marks(msp, template: dict, parameters: dict[str, float], lines: dict[str, dict[str, Point]]):
    for mark in template.get("angle_marks", []):
        if not mark.get("enabled", False):
            continue

        center, radius, draw_angle_1, draw_angle_2 = get_angle_mark_geometry(mark=mark, parameters=parameters, lines=lines)
        attribs = get_dimension_attribs()
        msp.add_arc(center=center, radius=radius, start_angle=draw_angle_1, end_angle=draw_angle_2, dxfattribs=attribs)

        angle_tick_size = resolve_value(mark.get("tick_size", 15), parameters)
        add_angle_tick(msp=msp, center=center, radius=radius, angle_degrees=draw_angle_1, size=angle_tick_size)
        add_angle_tick(msp=msp, center=center, radius=radius, angle_degrees=draw_angle_2, size=angle_tick_size)

        mid_angle_degrees = (draw_angle_1 + draw_angle_2) / 2
        mid_angle = math.radians(mid_angle_degrees)
        text_radius = radius + resolve_value(mark.get("text_offset", 8), parameters)
        text_position = (center[0] + math.cos(mid_angle) * text_radius, center[1] + math.sin(mid_angle) * text_radius)

        add_text(
            msp=msp,
            text=f"{fmt(parameters[mark['param']])}°",
            position=text_position,
            height=mark.get("text_height", CAD_STYLES["text"]["height"]),
            rotation=mark.get("text_rotation", 0),
        )


# -----------------------------
# Obstacles for automatic label placement
# -----------------------------

def build_obstacle_lines(template: dict, parameters: dict[str, float], lines: dict[str, dict[str, Point]]) -> list[Segment]:
    obstacles: list[Segment] = []

    for line in lines.values():
        obstacles.append((line["start"], line["end"]))

    for hook in template.get("hooks", []):
        hook_type = hook.get("type")

        if hook_type == "hook":
            geometry = get_single_hook_geometry(hook=hook, lines=lines, template=template)
            obstacles.extend(get_single_hook_segments(geometry=geometry))
        elif hook_type == "line":
            obstacles.append((resolve_point(hook["start"], parameters), resolve_point(hook["end"], parameters)))

    for dim in template.get("dimensions", []):
        if dim.get("type") == "parallel_to_line":
            obstacles.extend(get_parallel_dimension_segments(dim=dim, parameters=parameters, lines=lines, template=template))

    for marker in template.get("markers", []):
        marker_type = marker.get("type")
        if marker_type in ("triangle", "thickness_triangle"):
            obstacles.extend(get_marker_segments(marker=marker, parameters=parameters, lines=lines))

    for mark in template.get("angle_marks", []):
        if mark.get("enabled", False):
            obstacles.extend(get_angle_mark_segments(mark=mark, parameters=parameters, lines=lines))

    return obstacles


# -----------------------------
# Public generator entry point
# -----------------------------

def generate_dxf_from_template(template: dict, output_path: str | Any, parameters: dict[str, float]) -> None:
    """Generate a DXF drawing from a template dictionary and numeric parameters."""
    doc = setup_document()
    msp = doc.modelspace()

    lines = build_named_lines(template=template, parameters=parameters)
    obstacle_lines = build_obstacle_lines(template=template, parameters=parameters, lines=lines)

    draw_profile(msp=msp, template=template, lines=lines, parameters=parameters)
    draw_hooks(msp=msp, template=template, lines=lines, parameters=parameters, avoidance_lines=obstacle_lines)
    draw_dimensions(msp=msp, template=template, parameters=parameters, lines=lines)
    draw_markers(msp=msp, template=template, parameters=parameters, lines=lines)
    draw_angle_marks(msp=msp, template=template, parameters=parameters, lines=lines)

    from pathlib import Path
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(path)
