"""包装/纸箱工艺引擎：设计 → 单件（展开尺寸、压痕线、刀缝长度、印刷面积）。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import CATEGORIES, Crease, DesignError, Item, Material, load_materials

GLUED_CATEGORIES = {"carton", "color_box", "bag", "envelope", "card_box"}


def blank_of(
    category: str,
    width: float,
    depth: float,
    height: float,
    *,
    glue_tab: float,
    flap: float,
) -> tuple[float, float, tuple[Crease, ...]]:
    """按品类推导展开尺寸与压痕线。尺寸单位 mm。"""
    mode = CATEGORIES[category]["blank"]
    if mode == "rsc":
        blank_width = 2 * (width + depth) + glue_tab
        blank_height = height + 2 * flap
        vertical = [width, width + depth, 2 * width + depth, 2 * width + 2 * depth]
        creases = tuple([Crease("v", x, blank_height) for x in vertical] + [Crease("h", flap, blank_width), Crease("h", flap + height, blank_width)])
    elif mode == "tray":
        blank_width = width + 2 * depth
        blank_height = height + 2 * depth
        creases = (
            Crease("v", depth, blank_height),
            Crease("v", depth + width, blank_height),
            Crease("h", depth, blank_width),
            Crease("h", depth + height, blank_width),
        )
    elif mode == "flat":
        blank_width, blank_height, creases = width, height, ()
    elif mode == "stand":
        blank_width = width
        blank_height = height + flap
        creases = (Crease("h", flap, blank_width),)
    elif mode == "envelope":
        blank_width = width + 2 * flap
        blank_height = height + flap
        creases = (
            Crease("v", flap, blank_height),
            Crease("v", flap + width, blank_height),
            Crease("h", flap, blank_width),
        )
    else:  # pragma: no cover - CATEGORIES 已穷举
        raise DesignError(f"未知品类展开方式：{mode}")
    return blank_width, blank_height, creases


class PackagingProcessEngine:
    def process(self, design: Mapping[str, Any], params: Mapping[str, Any] | None = None) -> list[Item]:
        materials = load_materials(design)
        items: list[Item] = []
        seen: set[str] = set()
        for raw in design["items"]:
            item = self._item(raw, materials)
            if item.id in seen:
                raise DesignError(f"单件编号重复：{item.id}")
            seen.add(item.id)
            items.append(item)
        if not items:
            raise DesignError("设计中没有单件")
        return items

    def _item(self, raw: Mapping[str, Any], materials: Mapping[str, Material]) -> Item:
        item_id = str(raw["id"])
        category = str(raw["category"])
        if category not in CATEGORIES:
            raise DesignError(f"单件 {item_id} 的品类未知：{category}")
        material_id = str(raw["material"])
        if material_id not in materials:
            raise DesignError(f"单件 {item_id} 引用了不存在的材料 {material_id}")
        material = materials[material_id]
        width = float(raw["width_mm"])
        depth = float(raw["depth_mm"])
        height = float(raw["height_mm"])
        quantity = int(raw["quantity"])
        flat = CATEGORIES[category]["blank"] == "flat"
        box = CATEGORIES[category]["blank"] in ("rsc", "tray")
        if width <= 0 or height <= 0:
            raise DesignError(f"单件 {item_id} 的宽高必须为正")
        if flat and depth != 0:
            raise DesignError(f"单件 {item_id} 是平面件，深度必须为 0")
        if box and (depth <= 0 or height <= 0):
            raise DesignError(f"单件 {item_id} 的箱体宽深高必须为正")
        if quantity < 1:
            raise DesignError(f"单件 {item_id} 的数量必须为正整数")

        glue_tab = float(raw.get("glue_tab_mm", 0.0))
        flap = float(raw.get("flap_mm", 0.0))
        bleed = float(raw.get("bleed_mm", 0.0))
        crease_width = float(raw.get("crease_width_mm", 0.0))
        print_colors = int(raw.get("print_colors", 0))
        print_area = float(raw.get("print_area_m2", 0.0))
        load = float(raw.get("load_kg", 0.0))
        if min(glue_tab, flap, bleed, crease_width, print_area, load) < 0:
            raise DesignError(f"单件 {item_id} 的工艺参数不能为负")
        if print_colors < 0:
            raise DesignError(f"单件 {item_id} 的印刷色数不能为负")
        if not CATEGORIES[category]["glued"] and glue_tab > 0:
            raise DesignError(f"单件 {item_id} 的品类不需要粘口")

        blank_width, blank_height, creases = blank_of(category, width, depth, height, glue_tab=glue_tab, flap=flap)
        if blank_width <= 0 or blank_height <= 0:
            raise DesignError(f"单件 {item_id} 的展开尺寸不为正")

        return Item(
            id=item_id,
            name=str(raw["name"]),
            category=category,
            material=material,
            quantity=quantity,
            width=width,
            depth=depth,
            height=height,
            blank_width=blank_width,
            blank_height=blank_height,
            creases=creases,
            glue_tab=glue_tab,
            flap=flap,
            bleed=bleed,
            crease_width=crease_width,
            print_colors=print_colors,
            print_area_m2=print_area,
            load_kg=load,
        )


def crease_offsets(item: Item, orientation: str) -> Sequence[float]:
    return sorted(crease.offset for crease in item.creases if crease.orientation == orientation)
