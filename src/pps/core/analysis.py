"""
Run the area/volume/distribution calculation pipeline.

Both steps clean the distances the same way (|d|, < 12 mm -> 0) and leave
out points above `max_measurable_mm`; neither modifies `distances`.
"""

from typing import Tuple

import numpy as np

from pps.core.calculator import (
    DEFAULT_MAX_MEASURABLE_MM,
    CalculationResult,
    ThicknessDistribution,
    calculate_area_and_volume,
    calculate_thickness_distribution,
)
from pps.core.surface_area import DEFAULT_AREA_PARAMS, AreaParams, surface_area


def run_analysis(
    points: np.ndarray,
    distances: np.ndarray,
    target_min: float,
    target_max: float,
    max_measurable_mm: float = DEFAULT_MAX_MEASURABLE_MM,
    area_params: AreaParams = DEFAULT_AREA_PARAMS,
) -> Tuple[CalculationResult, ThicknessDistribution]:
    calc = calculate_area_and_volume(
        points, distances, target_min=target_min, max_measurable_mm=max_measurable_mm,
        area_params=area_params,
    )
    dist = calculate_thickness_distribution(
        distances, target_min, target_max, max_measurable_mm=max_measurable_mm
    )
    return calc, dist


def compute_area_m2(points: np.ndarray, area_params: AreaParams = DEFAULT_AREA_PARAMS) -> float:
    """Surface area (m²) of a raw point set with the same BPA settings as
    the report's surface area — used by the Measure Area tool."""
    return surface_area(points, area_params)
