"""Every example survives an export and an import, or the summary says what it lost.

Each project in ``examples/`` is written to a SAP2000 text file and to IFC,
read back, and compared with the original object by object: joints
(coordinates, restraints, masses, springs), members (type, section and material
properties, releases, orientation, mass, transformation), the loads of each
pattern (their resultant force and moment, ``_equilibrium.pattern_resultant``),
patterns, analysis cases, combinations, diaphragms and units.

A format may not carry everything (``FORMAT_LIMITS`` lists what each cannot, and
why), but nothing may be lost silently: every difference must be named in the
export summary shown to the user or in the import summary. A Tcl file is not
written by the application (File -> Export has no Tcl), so it has no round trip.

Joints at the same point (a zero-length element's two ends) cannot be told apart
by position and are compared only where one joint stands at a point. A member
turned by a quarter turn with its section's inertias swapped is the same member.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("ifcopenshell")

from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.services import load_project
from opensees_studio.services.ifc_export import export_ifc
from opensees_studio.services.ifc_import import IfcImportOptions, import_ifc
from opensees_studio.services.sap2000_text import export_s2k, import_s2k
from tests.integration._equilibrium import active_components, pattern_resultant

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

#: What each format has no place for, and why: the summary must name each one.
FORMAT_LIMITS = {
    "s2k": {
        "element": "only elastic frames and elastic shells are written (SAP2000 frame and area "
        "objects); bars, links, bearings, zero-length and inelastic members have no "
        "counterpart in this export",
        "transformation": "SAP2000 has no P-Delta or corotational member transformation",
        "consistent mass": "SAP2000 has no consistent mass flag for a frame",
        "pattern": "ground motions and imposed support motions are not load patterns in S2K",
        "case": "only linear static, modal and response spectrum cases are written",
        "floor load": "a floor panel's load to its frames is not written",
        "mass source": "the mass source is not written",
        "constraint": "equalDOF constraints are not written",
    },
    "ifc": {
        "mass": "IFC's analysis model has no nodal or member mass",
        "case": "IFC carries static load cases only",
        "pattern": "IFC has no ground motion",
        "member": "IFC members are elastic; corotational bars are plain bars",
        "constraint": "IFC has no rigid diaphragm, joint constraint or rigid link",
        "orphan": "a joint on no member is not in IFC's analysis model, nor its loads",
    },
}


def _key(coords: Any) -> tuple[float, ...]:
    return tuple(round(float(x), 6) for x in coords)


def _oriented_inertia(project: Any, element: Any, section: Any) -> np.ndarray | None:
    coords = {n.id: n.coords for n in project.nodes}
    axes = frame_local_axes(
        project.ndm,
        coords[element.nodes[0]],
        coords[element.nodes[-1]],
        float(getattr(element, "local_axis_angle", 0.0) or 0.0),
    )
    iz, iy = getattr(section, "Iz", None), getattr(section, "Iy", None)
    if axes is None or iz is None:
        return None
    _x, y, z = axes
    if project.ndm == 2:
        return iz * np.outer(z, z)  # a 2D member bends in its plane only
    return iz * np.outer(z, z) + (iy or 0.0) * np.outer(y, y)


def differences(a: Any, b: Any) -> Counter[str]:
    """What ``b`` (imported) lost or changed of ``a`` (the original), by kind."""
    out: Counter[str] = Counter()
    keys = Counter(_key(n.coords) for n in a.nodes)
    at = {_key(n.coords): n for n in b.nodes}
    act = active_components(a)
    for n in a.nodes:
        if keys[_key(n.coords)] > 1:
            continue  # joints at one point: told apart by their elements only
        m = at.get(_key(n.coords))
        if m is None:
            out["joint"] += 1
            continue
        if [n.restraint[i] for i in act] != [m.restraint[i] for i in act]:
            out["restraint"] += 1
        if not np.allclose([n.mass[i] for i in act], [m.mass[i] for i in act], rtol=1e-9):
            out["joint mass"] += 1
        if not np.allclose(n.spring, m.spring, rtol=1e-9):
            out["spring"] += 1
    ends_a = {n.id: _key(n.coords) for n in a.nodes}
    ends_b = {n.id: _key(n.coords) for n in b.nodes}
    by_ends = {tuple(sorted(ends_b[i] for i in e.nodes)): e for e in b.elements}
    sections_a = {s.id: s for s in a.sections}
    sections_b = {s.id: s for s in b.sections}
    for e in a.elements:
        m = by_ends.get(tuple(sorted(ends_a[i] for i in e.nodes)))
        if m is None:
            out[f"element {e.type}"] += 1
            continue
        if m.type != e.type:
            out[f"element {e.type} as {m.type}"] += 1
            continue
        sa = sections_a.get(getattr(e, "section_id", None))
        sb = sections_b.get(getattr(m, "section_id", None))
        if sa is not None and sb is not None:
            for name in ("A", "E", "G", "J", "h", "nu"):
                va, vb = getattr(sa, name, None), getattr(sb, name, None)
                if va is not None and vb is not None and not np.isclose(va, vb, rtol=1e-9):
                    out[f"section {name}"] += 1
            ta, tb = _oriented_inertia(a, e, sa), _oriented_inertia(b, m, sb)
            if (
                ta is not None
                and tb is not None
                and not np.allclose(ta, tb, rtol=0, atol=1e-9 * float(np.abs(ta).max()))
            ):
                out["orientation or inertia"] += 1
        for name in ("rho", "unit_weight", "area"):
            va, vb = getattr(e, name, None), getattr(m, name, None)
            if va is not None and vb is not None and not np.isclose(va, vb, rtol=1e-9):
                out[f"member {name}"] += 1
        for name in ("consistent_mass", "geom_transf"):
            if getattr(e, name, None) != getattr(m, name, None):
                out[f"member {name}"] += 1
    by_name = {p.name: p for p in b.load_patterns}
    for p in a.load_patterns:
        q = by_name.get(p.name)
        if q is None:
            out[f"pattern {p.type}"] += 1
            continue
        if p.type != "Plain":
            continue
        ra, rb = pattern_resultant(a, p), pattern_resultant(b, q)
        if np.abs(ra - rb).max() > 1e-9 * max(np.abs(ra).max(), 1e-300):
            out["loads"] += 1
    types_a = Counter(c.type for c in a.analyses)
    types_b = Counter(c.type for c in b.analyses)
    for kind, count in types_a.items():
        if types_b[kind] < count:
            out[f"case {kind}"] += count - types_b[kind]
    names_b = {c.name for c in b.combinations}
    out["combination"] += sum(1 for c in a.combinations if c.name not in names_b)
    out["diaphragm"] += max(0, len(a.diaphragms) - len(b.diaphragms))
    out["constraint"] += max(0, len(a.mp_constraints) - len(b.mp_constraints))
    if (a.mass_source is None) != (b.mass_source is None):
        out["mass source"] += 1
    if a.meta.units != b.meta.units:
        out["units"] += 1
    return Counter({k: v for k, v in out.items() if v})


def _named(kind: str, summary: str, original: Any) -> bool:
    """Whether the difference ``kind`` is one the summaries name."""
    text = summary
    types = {e.type for e in original.elements}
    if kind.startswith("element "):
        name = kind.split()[1]
        return name in text
    if kind.startswith("case "):
        return f"{kind.split()[1]} analysis case" in text
    if kind.startswith("pattern "):
        return f"{kind.split()[1]} load pattern" in text
    rules: dict[str, tuple[str, ...]] = {
        "joint mass": ("joint mass",),
        "member rho": ("member mass", "Truss element", "CorotTruss"),
        "member consistent_mass": ("consistent mass",),
        "member geom_transf": ("transformation",),
        "loads": (
            "floor load",
            "frame load on an element not written",
            "nor their loads",
            "surface load by joint pattern",
            "StructuralLoadConfiguration on a surface",
        ),
        "combination": ("empty combination", "combination term on a case not imported"),
        "diaphragm": ("rigid diaphragm",),
        "constraint": ("joint constraint", "equalDOF constraint"),
        "mass source": ("mass source",),
        # A joint only on elements a format leaves out goes with them.
        "joint": ("not in the analytical model", *(f"{t} element" for t in types)),
        "restraint": ("not in the analytical model", *(f"{t} element" for t in types)),
    }
    return any(phrase in text for phrase in rules.get(kind, ()))


def _round_trip(fmt: str, project: Any, tmp_path: Path) -> tuple[Any, str]:
    if fmt == "s2k":
        exported = export_s2k(project, tmp_path / "m.s2k")
        imported = import_s2k(tmp_path / "m.s2k", units=project.meta.units)
        return imported.project, exported.summary() + " " + imported.summary()
    report = export_ifc(project, tmp_path / "m.ifc")
    if not report.analytical:
        return None, report.summary()
    imported = import_ifc(
        tmp_path / "m.ifc", IfcImportOptions(source="analytical", units=project.meta.units)
    )
    return imported.project, report.summary() + " " + imported.summary()


@pytest.mark.parametrize("fmt", ["s2k", "ifc"])
@pytest.mark.parametrize("example", sorted(p.stem for p in EXAMPLES.glob("*.osmodel")))
def test_an_export_comes_back_or_names_what_it_left_out(
    example: str, fmt: str, tmp_path: Path
) -> None:
    original = load_project(EXAMPLES / f"{example}.osmodel")
    imported, summary = _round_trip(fmt, original, tmp_path)
    if imported is None:
        # Nothing IFC has a member for: the summary names every element left out.
        assert all(e.type in summary for e in original.elements), summary
        return
    lost = differences(original, imported)
    silent = {kind: n for kind, n in lost.items() if not _named(kind, summary, original)}
    assert not silent, f"lost without a word: {silent}\nsummary: {summary}"
