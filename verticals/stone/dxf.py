"""石材/玻璃单件 DXF：图层 CUT / EDGE / HOLE / LABEL。"""

from __future__ import annotations

from core.fab.dxf import DxfDocument, circle, line, polyline, text

from .model import Piece

MEDIA_TYPE = "image/vnd.dxf"

LAYER_CUT = "CUT"
LAYER_EDGE = "EDGE"
LAYER_HOLE = "HOLE"
LAYER_LABEL = "LABEL"


def _edge_points(piece: Piece, edge: str) -> tuple[tuple[float, float], tuple[float, float]]:
    if edge == "L1":
        return (0.0, 0.0), (piece.width, 0.0)
    if edge == "L2":
        return (0.0, piece.height), (piece.width, piece.height)
    if edge == "W1":
        return (0.0, 0.0), (0.0, piece.height)
    return (piece.width, 0.0), (piece.width, piece.height)


def render_piece_dxf(piece: Piece) -> str:
    document = DxfDocument(
        comment=(
            f"product-forge stone | {piece.id} {piece.name} | {piece.material.kind} "
            f"t={piece.material.thickness:g} | {piece.width:.1f}x{piece.height:.1f} mm | units: mm"
        ),
        extent=(piece.width, piece.height),
    )
    document.add_layer(LAYER_CUT, 7)
    document.add_layer(LAYER_EDGE, 5)
    document.add_layer(LAYER_HOLE, 3)
    document.add_layer(LAYER_LABEL, 2)

    document.add(polyline(LAYER_CUT, [(0, 0), (piece.width, 0), (piece.width, piece.height), (0, piece.height)]), LAYER_CUT)

    for edge in piece.profiled_edges:
        start, end = _edge_points(piece, edge)
        document.add(line(LAYER_EDGE, start, end), LAYER_EDGE)

    for cutout in piece.cutouts:
        x0, y0, x1, y1 = cutout.bounds
        document.add(polyline(LAYER_HOLE, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]), LAYER_HOLE)
    for hole in piece.holes:
        document.add(circle(LAYER_HOLE, (hole.x, hole.y), hole.diameter / 2), LAYER_HOLE)

    label_y = piece.height - 14
    document.add(text(LAYER_LABEL, (8, label_y), f"{piece.id} {piece.name}", 10), LAYER_LABEL)
    document.add(
        text(
            LAYER_LABEL,
            (8, label_y - 18),
            f"{piece.material.kind} t{piece.material.thickness:g} | edge {piece.edge_profile} | {piece.width:.1f}x{piece.height:.1f}",
            7,
        ),
        LAYER_LABEL,
    )
    document.add(text(LAYER_LABEL, (8, 8), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
