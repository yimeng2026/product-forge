"""石材/玻璃工艺引擎：设计 → 单件（面积、边缘米数、开孔、切割长度、重量）。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import (
    EDGES,
    KINDS,
    OPENING_KINDS,
    PROFILES,
    Chamfer,
    Cutout,
    DesignError,
    Hole,
    Material,
    Piece,
    load_materials,
    rect_gap,
)


class StoneProcessEngine:
    def process(self, design: Mapping[str, Any], params: Mapping[str, Any] | None = None) -> list[Piece]:
        materials = load_materials(design)
        pieces: list[Piece] = []
        seen: set[str] = set()
        for raw in design["pieces"]:
            piece = self._piece(raw, materials)
            if piece.id in seen:
                raise DesignError(f"单件编号重复：{piece.id}")
            seen.add(piece.id)
            pieces.append(piece)
        if not pieces:
            raise DesignError("设计中没有单件")
        return pieces

    def _piece(self, raw: Mapping[str, Any], materials: Mapping[str, Material]) -> Piece:
        piece_id = str(raw["id"])
        material_id = str(raw["material"])
        if material_id not in materials:
            raise DesignError(f"单件 {piece_id} 引用了不存在的材料 {material_id}")
        material = materials[material_id]
        width = float(raw["width_mm"])
        height = float(raw["height_mm"])
        quantity = int(raw["quantity"])
        if width <= 0 or height <= 0:
            raise DesignError(f"单件 {piece_id} 的尺寸必须为正")
        if quantity < 1:
            raise DesignError(f"单件 {piece_id} 的数量必须为正整数")

        profile = str(raw.get("edge_profile", "flat"))
        if profile not in PROFILES:
            raise DesignError(f"单件 {piece_id} 的边缘造型非法：{profile}")
        profiled_edges = tuple(str(edge) for edge in raw.get("profiled_edges", []))
        for edge in profiled_edges:
            if edge not in EDGES:
                raise DesignError(f"单件 {piece_id} 的边缘编号非法：{edge}")
        if len(set(profiled_edges)) != len(profiled_edges):
            raise DesignError(f"单件 {piece_id} 的磨边边缘重复")

        edge_lengths = {"L1": width, "L2": width, "W1": height, "W2": height}
        chamfers: list[Chamfer] = []
        seen_edges: set[str] = set()
        for raw_chamfer in raw.get("chamfers", []):
            edge = str(raw_chamfer["edge"])
            if edge not in EDGES:
                raise DesignError(f"单件 {piece_id} 的倒角边非法：{edge}")
            if edge in seen_edges:
                raise DesignError(f"单件 {piece_id} 的 {edge} 边有多个倒角")
            seen_edges.add(edge)
            size = float(raw_chamfer["size_mm"])
            if size <= 0:
                raise DesignError(f"单件 {piece_id} 的倒角尺寸必须为正")
            chamfers.append(Chamfer(str(raw_chamfer["id"]), edge, size, edge_lengths[edge]))

        cutouts: list[Cutout] = []
        for raw_cutout in raw.get("cutouts", []):
            kind = str(raw_cutout.get("kind", "socket"))
            if kind not in OPENING_KINDS:
                raise DesignError(f"单件 {piece_id} 的开孔类型非法：{kind}")
            cutout = Cutout(
                id=str(raw_cutout["id"]),
                x=float(raw_cutout["x_mm"]),
                y=float(raw_cutout["y_mm"]),
                width=float(raw_cutout["width_mm"]),
                height=float(raw_cutout["height_mm"]),
                kind=kind,
            )
            if cutout.width <= 0 or cutout.height <= 0:
                raise DesignError(f"单件 {piece_id} 的开孔 {cutout.id} 尺寸必须为正")
            if cutout.x < 0 or cutout.y < 0 or cutout.x + cutout.width > width or cutout.y + cutout.height > height:
                raise DesignError(f"单件 {piece_id} 的开孔 {cutout.id} 超出单件范围")
            cutouts.append(cutout)

        holes: list[Hole] = []
        for raw_hole in raw.get("holes", []):
            hole = Hole(str(raw_hole["id"]), float(raw_hole["x_mm"]), float(raw_hole["y_mm"]), float(raw_hole["diameter_mm"]))
            if hole.diameter <= 0:
                raise DesignError(f"单件 {piece_id} 的圆孔 {hole.id} 直径必须为正")
            x0, y0, x1, y1 = hole.bounds
            if x0 < 0 or y0 < 0 or x1 > width or y1 > height:
                raise DesignError(f"单件 {piece_id} 的圆孔 {hole.id} 超出单件范围")
            holes.append(hole)

        openings = [("cutout", cutout.bounds, cutout.id) for cutout in cutouts] + [
            ("hole", hole.bounds, hole.id) for hole in holes
        ]
        for i in range(len(openings)):
            for j in range(i + 1, len(openings)):
                if rect_gap(openings[i][1], openings[j][1]) <= 0:
                    raise DesignError(f"单件 {piece_id} 的开孔 {openings[i][2]} 与 {openings[j][2]} 重叠")

        if material.kind not in KINDS:
            raise DesignError(f"材料 {material.id} 的类型未知：{material.kind}")

        return Piece(
            id=piece_id,
            name=str(raw["name"]),
            category=str(raw.get("category", "")),
            material=material,
            quantity=quantity,
            width=width,
            height=height,
            edge_profile=profile,
            profiled_edges=profiled_edges,
            chamfers=tuple(chamfers),
            cutouts=tuple(cutouts),
            holes=tuple(holes),
        )

    def edge_lengths(self, piece: Piece) -> dict[str, float]:
        return piece.edge_lengths

    def opening_rects(self, piece: Piece) -> Sequence[tuple[str, tuple[float, float, float, float]]]:
        return piece.opening_rects
