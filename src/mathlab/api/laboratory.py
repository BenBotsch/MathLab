"""Read endpoints of the Model and Benchmark Laboratory (UI §2.1, §13.3; F-21.06).

``/laboratory/configurations`` lists the stored measurements, ``/laboratory/comparison`` compares
two of them with budget, seeds and confidence intervals (F-11.12). Neither starts a measurement.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict

from mathlab.api.errors import ApiError, ErrorType
from mathlab.laboratory import (
    Configuration,
    Laboratory,
    LaboratoryComparison,
    NotComparableError,
    UnknownConfigurationError,
)

router = APIRouter(tags=["laboratory"])

ConfigurationId = Annotated[str, Query(min_length=1, max_length=300)]


def _laboratory(request: Request) -> Laboratory:
    value = getattr(request.app.state, "laboratory", None)
    if value is None:
        raise ApiError(ErrorType.UNAVAILABLE, "laboratory not configured")
    result: Laboratory = value
    return result


Lab = Annotated[Laboratory, Depends(_laboratory)]


class ConfigurationList(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    configurations: list[Configuration]


@router.get("/laboratory/configurations")
def list_configurations(laboratory: Lab) -> ConfigurationList:
    """Every measured configuration, also those without repeated seeds."""
    return ConfigurationList(configurations=laboratory.configurations())


@router.get("/laboratory/comparison")
def get_comparison(laboratory: Lab, a: ConfigurationId, b: ConfigurationId) -> LaboratoryComparison:
    """``a`` against ``b``; ``409`` if the two were not measured under equal conditions."""
    try:
        return laboratory.compare(a, b)
    except UnknownConfigurationError as error:
        raise ApiError(ErrorType.NOT_FOUND, str(error)) from error
    except NotComparableError as error:
        raise ApiError(ErrorType.CONFLICT, str(error)) from error
