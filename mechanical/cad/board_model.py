"""Released boards with their real parts and colours, as render items for the enclosure pictures."""

from __future__ import annotations

from pathlib import Path

import cadquery as cq
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDF import TDF_LabelSequence
from OCP.TDocStd import TDocStd_Document
from OCP.TopLoc import TopLoc_Location
from OCP.TopTools import TopTools_IndexedMapOfShape
from OCP.XCAFApp import XCAFApp_Application
from OCP.XCAFDoc import XCAFDoc_DocumentTool
from OCP.XCAFPrs import XCAFPrs, XCAFPrs_IndexedDataMapOfShapeStyle
from render_3d import RenderItem

RELEASES = Path(__file__).resolve().parents[2] / "hardware/releases/evt-reva"
Rgb = tuple[int, int, int]


def _document(path: Path) -> TDocStd_Document:
    document = TDocStd_Document(TCollection_ExtendedString("board"))
    XCAFApp_Application.GetApplication_s().InitDocument(document)
    reader = STEPCAFControl_Reader()
    reader.SetColorMode(True)
    if reader.ReadFile(str(path)) != IFSelect_RetDone or not reader.Transfer(document):
        raise ValueError(f"Cannot read {path}")
    return document


def _faces_by_colour(path: Path) -> dict[Rgb, list[cq.Face]]:
    """Every face under its own colour, else that of the body it belongs to."""
    document, roots, styled = _document(path), TDF_LabelSequence(), []
    XCAFDoc_DocumentTool.ShapeTool_s(document.Main()).GetFreeShapes(roots)
    for k in range(1, roots.Length() + 1):
        styles = XCAFPrs_IndexedDataMapOfShapeStyle()
        XCAFPrs.CollectStyleSettings_s(roots.Value(k), TopLoc_Location(), styles)
        styled += [(styles.FindKey(n), styles.FindFromIndex(n)) for n in range(1, styles.Extent() + 1)]
    seen, colours = TopTools_IndexedMapOfShape(), {}
    # A face's own style comes before that of its solid or compound
    for shape, style in sorted(styled, key=lambda item: -int(item[0].ShapeType())):
        if not style.IsSetColorSurf():
            continue
        colour = style.GetColorSurf()
        # OpenCASCADE keeps colours linear, the renderer shades in sRGB
        rgb = tuple(round(255 * v ** (1 / 2.2)) for v in (colour.Red(), colour.Green(), colour.Blue()))
        for face in cq.Shape.cast(shape).Faces():
            known = seen.Extent()
            if seen.Add(face.wrapped) > known:
                colours.setdefault(rgb, []).append(face)
    return colours


def board_items(board: str, back_z: float) -> list[RenderItem]:
    """The board centred on the z axis with its front up and its back at `back_z`."""
    return [
        RenderItem(cq.Workplane("XY").newObject([cq.Compound.makeCompound(faces).translate(cq.Vector(0, 0, back_z))]), rgb)
        for rgb, faces in _faces_by_colour(RELEASES / board / f"{board}.step").items()
    ]
