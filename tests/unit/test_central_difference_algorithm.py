"""CentralDifference runs with the Linear algorithm only, and says so.

OpenSees refuses a second ``update`` within a CentralDifference step, so an
iterating algorithm passed the first step (the displacement was still zero)
and stopped at the second. The live runs are in
tests/integration/test_analysis_options_live.py, the editor in
tests/gui/test_case_forms.py.
"""

from __future__ import annotations

import pytest

from opensees_studio.core import TransientCase
from opensees_studio.core.analysis import (
    ALGORITHMS,
    EXPLICIT_INTEGRATORS,
    transient_case_problem,
    transient_integrator_args,
)


def _case(algorithm: str, integrator: str = "CentralDifference") -> TransientCase:
    return TransientCase(
        id=2,
        name="Blast",
        pattern_ids=[1],
        dt=1e-4,
        n_steps=10,
        integrator=integrator,
        algorithm=algorithm,
    )


def test_central_difference_with_linear_runs() -> None:
    assert transient_case_problem(_case("Linear")) is None
    assert transient_integrator_args(_case("Linear")) == ()


@pytest.mark.parametrize("algorithm", [a for a in ALGORITHMS if a != "Linear"])
def test_central_difference_with_an_iterating_algorithm_is_refused(algorithm: str) -> None:
    problem = transient_case_problem(_case(algorithm))
    assert problem is not None
    assert "'Blast'" in problem and "Linear algorithm only" in problem and algorithm in problem
    with pytest.raises(ValueError, match="CentralDifference is explicit"):
        transient_integrator_args(_case(algorithm))


@pytest.mark.parametrize("integrator", ["Newmark", "GeneralizedAlpha", "TRBDF2"])
def test_implicit_integrators_iterate_with_any_algorithm(integrator: str) -> None:
    assert integrator not in EXPLICIT_INTEGRATORS
    params = {"GeneralizedAlpha": (1.0, 0.8)}.get(integrator, (0.5, 0.25))
    case = _case("Newton", integrator).model_copy(update={"integrator_params": params})
    assert transient_case_problem(case) is None
