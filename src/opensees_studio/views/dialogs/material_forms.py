"""Material parameter forms.

For each Material subclass, a small ``QWidget`` exposing its parameters.
Forms expose ``read()`` which returns a fully-validated material instance
(or raises ``ValidationError``) and ``populate(material)`` to fill in
fields when editing an existing one.

Adding a new material type to the project = (a) define it in core, (b)
add a form here, (c) register it in :data:`FORM_REGISTRY` below. A type
defined in core but not registered here still opens: :func:`form_for`
falls back to a read-only placeholder instead of raising ``KeyError``.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QFormLayout,
    QLabel,
    QLineEdit,
    QWidget,
)

from opensees_studio.core import (
    Concrete01,
    Concrete02,
    Concrete04,
    ElasticIsotropic,
    ElasticPP,
    ElasticUniaxial,
    Hardening,
    HystereticMaterial,
    HystereticSM,
    Steel01,
    Steel02,
)
from opensees_studio.core._base import NU_MAX
from opensees_studio.views.float_field import FloatField


# ─────────────────────────── helpers ───────────────────────────
def _spin(
    default: float = 0.0,
    *,
    minimum: float = -1e15,
    maximum: float = 1e15,
    step: float = 1.0,
) -> FloatField:
    sb = FloatField()
    sb.setRange(minimum, maximum)
    sb.setSingleStep(step)
    sb.setValue(default)
    return sb


# ─────────────────────────── base ───────────────────────────
class MaterialFormBase(QWidget):
    """Common name field + concrete-class subclasses fill the rest."""

    type_label: str = "Material"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._material_id: int | None = None
        self._layout = QFormLayout(self)
        self._name_edit = QLineEdit()
        self._layout.addRow("Name:", self._name_edit)

    def populate(self, material: Any) -> None:
        """Fill the form fields from an existing material (used in edit mode)."""
        self._material_id = material.id
        self._name_edit.setText(material.name)
        self._populate_specific(material)

    def _populate_specific(self, material: Any) -> None: ...

    def read(self, material_id: int | None = None) -> Any:
        """Return a validated Material instance built from current field values."""
        mid = self._material_id if self._material_id is not None else material_id
        if mid is None:
            raise ValueError("Material id required.")
        return self._read_specific(mid)

    def _read_specific(self, material_id: int) -> Any:
        raise NotImplementedError


# ─────────────────────────── Steel01 ───────────────────────────
class Steel01Form(MaterialFormBase):
    type_label = "Steel01 — bilinear with kinematic hardening"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # Unit-agnostic: type any positive value directly. Arrow keys
        # step by 1.0 so kip-in users (Fy ≈ 60) get useful increments;
        # SI-Pa users (Fy ≈ 4e8) still type directly.
        self._fy = _spin(420e6, step=1.0, minimum=1e-9)
        self._e0 = _spin(200e9, step=1.0, minimum=1e-9)
        self._b = _spin(0.01, minimum=0.0, maximum=1.0, step=0.01)
        self._layout.addRow("Fy:", self._fy)
        self._layout.addRow("E0:", self._e0)
        self._layout.addRow("b (hardening ratio):", self._b)

    def _populate_specific(self, m: Steel01) -> None:
        self._fy.setValue(m.Fy)
        self._e0.setValue(m.E0)
        self._b.setValue(m.b)

    def _read_specific(self, mid: int) -> Steel01:
        return Steel01(
            id=mid,
            name=self._name_edit.text(),
            Fy=self._fy.value(),
            E0=self._e0.value(),
            b=self._b.value(),
        )


# ─────────────────────────── Steel02 ───────────────────────────
class Steel02Form(MaterialFormBase):
    type_label = "Steel02 — Giuffré-Menegotto-Pinto"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fy = _spin(355e6, step=1.0, minimum=1e-9)
        self._e0 = _spin(200e9, step=1.0, minimum=1e-9)
        self._b = _spin(0.005, minimum=0.0, maximum=1.0, step=0.001)
        self._r0 = _spin(18.0, minimum=10.0, maximum=20.0, step=0.5)
        self._cR1 = _spin(0.925, step=0.01)
        self._cR2 = _spin(0.15, step=0.01)
        for label, w in (
            ("Fy:", self._fy),
            ("E0:", self._e0),
            ("b:", self._b),
            ("R0:", self._r0),
            ("cR1:", self._cR1),
            ("cR2:", self._cR2),
        ):
            self._layout.addRow(label, w)

    def _populate_specific(self, m: Steel02) -> None:
        self._fy.setValue(m.Fy)
        self._e0.setValue(m.E0)
        self._b.setValue(m.b)
        self._r0.setValue(m.R0)
        self._cR1.setValue(m.cR1)
        self._cR2.setValue(m.cR2)

    def _read_specific(self, mid: int) -> Steel02:
        return Steel02(
            id=mid,
            name=self._name_edit.text(),
            Fy=self._fy.value(),
            E0=self._e0.value(),
            b=self._b.value(),
            R0=self._r0.value(),
            cR1=self._cR1.value(),
            cR2=self._cR2.value(),
        )


# ─────────────────────────── Concrete01 ───────────────────────────
class Concrete01Form(MaterialFormBase):
    type_label = "Concrete01 — Kent-Scott-Park, no tension"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # f'c, f'cu: any non-zero negative value. The old -1e3 max
        # assumed SI-Pa and locked out kip-in users who wanted
        # values like -6 ksi; -1e-6 leaves the full unit range open.
        self._fpc = _spin(-30e6, step=1.0, maximum=0.0)
        self._epsc0 = _spin(-0.002, minimum=-1.0, maximum=0.0, step=1e-4)
        self._fpcu = _spin(-15e6, step=1.0, maximum=0.0)
        self._epsU = _spin(-0.005, minimum=-1.0, maximum=0.0, step=1e-4)
        for label, w in (
            ("f'c (-):", self._fpc),
            ("ε_c0 (-):", self._epsc0),
            ("f'cu (-):", self._fpcu),
            ("ε_U (-):", self._epsU),
        ):
            self._layout.addRow(label, w)

    def _populate_specific(self, m: Concrete01) -> None:
        self._fpc.setValue(m.fpc)
        self._epsc0.setValue(m.epsc0)
        self._fpcu.setValue(m.fpcu)
        self._epsU.setValue(m.epsU)

    def _read_specific(self, mid: int) -> Concrete01:
        return Concrete01(
            id=mid,
            name=self._name_edit.text(),
            fpc=self._fpc.value(),
            epsc0=self._epsc0.value(),
            fpcu=self._fpcu.value(),
            epsU=self._epsU.value(),
        )


# ─────────────────────────── Concrete02 ───────────────────────────
class Concrete02Form(MaterialFormBase):
    type_label = "Concrete02 — Kent-Scott-Park with linear tension"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # Same range fix as Concrete01 — permissive so kip-in values
        # like -6 aren't clamped by a hard-coded SI-Pa maximum.
        self._fpc = _spin(-30e6, step=1.0, maximum=0.0)
        self._epsc0 = _spin(-0.002, minimum=-1.0, maximum=0.0, step=1e-4)
        self._fpcu = _spin(-15e6, step=1.0, maximum=0.0)
        self._epsU = _spin(-0.005, minimum=-1.0, maximum=0.0, step=1e-4)
        self._lambda = _spin(0.1, minimum=0.0, maximum=1.0, step=0.01)
        self._ft = _spin(3e6, step=1.0, minimum=1e-9)
        self._ets = _spin(2e9, step=1.0, minimum=1e-9)
        for label, w in (
            ("f'c (-):", self._fpc),
            ("ε_c0 (-):", self._epsc0),
            ("f'cu (-):", self._fpcu),
            ("ε_U (-):", self._epsU),
            ("λ (unload ratio):", self._lambda),
            ("ft (tensile):", self._ft),
            ("Ets (soften):", self._ets),
        ):
            self._layout.addRow(label, w)

    def _populate_specific(self, m: Concrete02) -> None:
        self._fpc.setValue(m.fpc)
        self._epsc0.setValue(m.epsc0)
        self._fpcu.setValue(m.fpcu)
        self._epsU.setValue(m.epsU)
        self._lambda.setValue(m.lambda_)
        self._ft.setValue(m.ft)
        self._ets.setValue(m.Ets)

    def _read_specific(self, mid: int) -> Concrete02:
        return Concrete02(
            id=mid,
            name=self._name_edit.text(),
            fpc=self._fpc.value(),
            epsc0=self._epsc0.value(),
            fpcu=self._fpcu.value(),
            epsU=self._epsU.value(),
            ft=self._ft.value(),
            Ets=self._ets.value(),
            **{"lambda": self._lambda.value()},
        )


# ─────────────────────────── Concrete04 ───────────────────────────
class Concrete04Form(MaterialFormBase):
    type_label = "Concrete04 — Popovics concrete (optional tension)"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fpc = _spin(-30e6, step=1.0, maximum=0.0)
        self._epsc0 = _spin(-0.002, minimum=-1.0, maximum=0.0, step=1e-4)
        self._epscu = _spin(-0.005, minimum=-1.0, maximum=0.0, step=1e-4)
        self._Ec = _spin(30e9, step=1.0, minimum=1e-9)
        # fct=0 means no-tension model; positive value activates tensile branch.
        self._fct = _spin(0.0, step=1.0, minimum=0.0)
        self._et = _spin(0.0, minimum=0.0, step=1e-5)
        for label, w in (
            ("f'c (-):", self._fpc),
            ("ε_c0 (-):", self._epsc0),
            ("ε_cu (-):", self._epscu),
            ("Ec:", self._Ec),
            ("fct (0 = no tension):", self._fct),
            ("et (if fct > 0):", self._et),
        ):
            self._layout.addRow(label, w)

    def _populate_specific(self, m: Concrete04) -> None:
        self._fpc.setValue(m.fpc)
        self._epsc0.setValue(m.epsc0)
        self._epscu.setValue(m.epscu)
        self._Ec.setValue(m.Ec)
        self._fct.setValue(m.fct if m.fct is not None else 0.0)
        self._et.setValue(m.et if m.et is not None else 0.0)

    def _read_specific(self, mid: int) -> Concrete04:
        fct_val = self._fct.value()
        et_val = self._et.value()
        return Concrete04(
            id=mid,
            name=self._name_edit.text(),
            fpc=self._fpc.value(),
            epsc0=self._epsc0.value(),
            epscu=self._epscu.value(),
            Ec=self._Ec.value(),
            fct=fct_val if fct_val > 0.0 else None,
            et=et_val if et_val > 0.0 else None,
        )


# ─────────────────────────── ElasticUniaxial ───────────────────────────
class ElasticUniaxialForm(MaterialFormBase):
    type_label = "Elastic (uniaxial)"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._e = _spin(200e9, step=1.0, minimum=1e-9)
        self._eta = _spin(0.0)
        self._layout.addRow("E:", self._e)
        self._layout.addRow("η (damping):", self._eta)

    def _populate_specific(self, m: ElasticUniaxial) -> None:
        self._e.setValue(m.E)
        self._eta.setValue(m.eta)

    def _read_specific(self, mid: int) -> ElasticUniaxial:
        return ElasticUniaxial(
            id=mid,
            name=self._name_edit.text(),
            E=self._e.value(),
            eta=self._eta.value(),
        )


# ─────────────────────────── ElasticIsotropic ───────────────────────────
class ElasticIsotropicForm(MaterialFormBase):
    type_label = "Elastic Isotropic (3D)"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._e = _spin(200e9, step=1.0, minimum=1e-9)
        self._nu = _spin(0.3, minimum=-1.0, maximum=NU_MAX, step=0.01)
        self._rho = _spin(7850.0, minimum=0.0, step=100.0)
        self._layout.addRow("E:", self._e)
        self._layout.addRow("ν (Poisson):", self._nu)
        self._layout.addRow("ρ (density):", self._rho)

    def _populate_specific(self, m: ElasticIsotropic) -> None:
        self._e.setValue(m.E)
        self._nu.setValue(m.nu)
        self._rho.setValue(m.rho)

    def _read_specific(self, mid: int) -> ElasticIsotropic:
        return ElasticIsotropic(
            id=mid,
            name=self._name_edit.text(),
            E=self._e.value(),
            nu=self._nu.value(),
            rho=self._rho.value(),
        )


# ─────────────────────────── ElasticPP ───────────────────────────
class ElasticPPForm(MaterialFormBase):
    type_label = "Elastic-Perfectly-Plastic"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._e = _spin(200e9, step=1.0, minimum=1e-9)
        self._epsy = _spin(0.002, minimum=1e-6, step=1e-4)
        self._layout.addRow("E:", self._e)
        self._layout.addRow("ε_y (yield strain):", self._epsy)

    def _populate_specific(self, m: ElasticPP) -> None:
        self._e.setValue(m.E)
        self._epsy.setValue(m.epsy_pos)

    def _read_specific(self, mid: int) -> ElasticPP:
        return ElasticPP(
            id=mid,
            name=self._name_edit.text(),
            E=self._e.value(),
            epsy_pos=self._epsy.value(),
        )


# ─────────────────────────── Hardening ───────────────────────────
class HardeningForm(MaterialFormBase):
    type_label = "Hardening: linear isotropic and kinematic hardening"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._e = _spin(200e9, minimum=1e-9)
        self._sigma_y = _spin(355e6, minimum=1e-9)
        self._h_iso = _spin(0.0, minimum=0.0)
        self._h_kin = _spin(0.0, minimum=0.0)
        self._eta = _spin(0.0, minimum=0.0, step=0.01)
        for label, w in (
            ("E:", self._e),
            ("sigmaY (yield stress):", self._sigma_y),
            ("H_iso (isotropic):", self._h_iso),
            ("H_kin (kinematic):", self._h_kin),
            ("eta (viscosity, 0 = none):", self._eta),
        ):
            self._layout.addRow(label, w)

    def _populate_specific(self, m: Hardening) -> None:
        self._e.setValue(m.E)
        self._sigma_y.setValue(m.sigmaY)
        self._h_iso.setValue(m.H_iso)
        self._h_kin.setValue(m.H_kin)
        self._eta.setValue(m.eta)

    def _read_specific(self, mid: int) -> Hardening:
        return Hardening(
            id=mid,
            name=self._name_edit.text(),
            E=self._e.value(),
            sigmaY=self._sigma_y.value(),
            H_iso=self._h_iso.value(),
            H_kin=self._h_kin.value(),
            eta=self._eta.value(),
        )


# ─────────────────────────── registry ───────────────────────────
#: Maps a "type" key (matches the Pydantic discriminator) to a form class.
FORM_REGISTRY: dict[str, type[MaterialFormBase]] = {
    "Steel01": Steel01Form,
    "Steel02": Steel02Form,
    "Concrete01": Concrete01Form,
    "Concrete02": Concrete02Form,
    "Concrete04": Concrete04Form,
    "Elastic": ElasticUniaxialForm,
    "ElasticIsotropic": ElasticIsotropicForm,
    "ElasticPP": ElasticPPForm,
    "Hardening": HardeningForm,
}


def _register_generic_forms() -> None:
    """Every signature material, plus Hysteretic and HystereticSM, through the generic form."""
    from opensees_studio.core.materials.library import (
        ND_SIGNATURE_MATERIALS,
        SIGNATURE_MATERIALS,
    )
    from opensees_studio.views.dialogs.signature_material_form import form_class

    for model in (*SIGNATURE_MATERIALS, *ND_SIGNATURE_MATERIALS):
        FORM_REGISTRY[model.model_fields["type"].default] = form_class(model)
    FORM_REGISTRY["Hysteretic"] = form_class(
        HystereticMaterial,
        {
            "s1p": 1e5,
            "e1p": 0.001,
            "s2p": 1.2e5,
            "e2p": 0.01,
            "s3p": 0.6e5,
            "e3p": 0.05,
            "s1n": -1e5,
            "e1n": -0.001,
            "s2n": -1.2e5,
            "e2n": -0.01,
            "s3n": -0.6e5,
            "e3n": -0.05,
        },
    )
    FORM_REGISTRY["HystereticSM"] = form_class(
        HystereticSM, {"pos_env": [(1e5, 0.001), (1.2e5, 0.01), (0.6e5, 0.05)]}
    )


_register_generic_forms()


def make_form(cls: type[MaterialFormBase], project: Any = None) -> MaterialFormBase:
    """A new form of ``cls``; the generic ones get ``project`` for their material choices."""
    if getattr(cls, "needs_project", False):
        return cls(project=project)  # type: ignore[call-arg]
    return cls()


def form_for(material: Any, project: Any = None) -> MaterialFormBase:
    """Return a form instance pre-populated for ``material``."""
    cls = FORM_REGISTRY.get(material.type)
    if cls is None:
        # Graceful fallback — core can define a material before its form
        # exists (Hysteretic and HystereticSM today). A placeholder keeps
        # the dialog usable instead of raising KeyError at it.
        form = MaterialFormBase()
        form._material_id = material.id
        form._name_edit.setText(getattr(material, "name", "") or "")
        form._name_edit.setEnabled(False)
        form._layout.addRow(
            QLabel(
                f"<i>No form registered for material type "
                f"<b>{material.type}</b> yet — edit it from a script.</i>"
            )
        )
        return form
    form = make_form(cls, project)
    form.populate(material)
    return form
