"""
Surface area of a point cloud with Open3D's Ball Pivoting Algorithm (BPA).

Pipeline (every number comes from AreaParams, editable in Settings):
  voxel down-sample -> radius outlier removal -> normals -> consistent
  normal orientation -> BPA mesh. The area is the mesh's surface area.

`bpa_mesh()` returns the mesh as numpy arrays so the calculator can build it
once and split its area into "reached" / "not reached" triangles.
"""

from dataclasses import asdict, dataclass
from typing import Tuple

import numpy as np

from pps.utils.timing import timeit


@dataclass(frozen=True)
class AreaParams:
    """BPA area settings. Defaults: radii 0.10/0.15 m, voxel = min radius / 2,
    outliers = fewer than 8 neighbours within 2 x min radius, normals from
    2 x max radius / 30 neighbours, orientation over 50 neighbours."""

    radius_min_m: float = 0.10
    radius_max_m: float = 0.15
    voxel_size_m: float = 0.05
    outlier_nb_points: int = 8
    outlier_radius_m: float = 0.20
    normal_radius_m: float = 0.30
    normal_max_nn: int = 30
    orient_k: int = 50

    @property
    def radii(self) -> Tuple[float, float]:
        return (self.radius_min_m, self.radius_max_m)

    def as_dict(self) -> dict:
        return asdict(self)


DEFAULT_AREA_PARAMS = AreaParams()


def _to_legacy_pcd(points_or_pcd):
    import open3d as o3d

    if isinstance(points_or_pcd, o3d.t.geometry.PointCloud):
        return points_or_pcd.to_legacy()
    if isinstance(points_or_pcd, o3d.geometry.PointCloud):
        pcd = o3d.geometry.PointCloud()
        pcd.points = points_or_pcd.points
        return pcd
    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(np.asarray(points_or_pcd, dtype=np.float64))
    return pcd


@timeit
def bpa_mesh(points_or_pcd, params: AreaParams = DEFAULT_AREA_PARAMS) -> Tuple[np.ndarray, np.ndarray]:
    """BPA mesh of a point cloud: (vertices (N, 3), triangles (M, 3) int).
    Empty arrays when nothing survives the filtering."""
    import open3d as o3d

    empty = (np.empty((0, 3)), np.empty((0, 3), dtype=np.int64))
    pcd = _to_legacy_pcd(points_or_pcd)
    if len(pcd.points) == 0:
        return empty

    if params.voxel_size_m > 0:
        pcd = pcd.voxel_down_sample(voxel_size=params.voxel_size_m)
    if params.outlier_nb_points > 0:
        _, ind = pcd.remove_radius_outlier(nb_points=params.outlier_nb_points, radius=params.outlier_radius_m)
        pcd = pcd.select_by_index(ind)
    if len(pcd.points) < 3:
        return empty

    pcd.estimate_normals(
        search_param=o3d.geometry.KDTreeSearchParamHybrid(
            radius=params.normal_radius_m, max_nn=params.normal_max_nn
        )
    )
    try:
        pcd.orient_normals_consistent_tangent_plane(params.orient_k)
    except Exception:
        pass  # orientation is best-effort (fails on degenerate clouds)

    mesh = o3d.geometry.TriangleMesh.create_from_point_cloud_ball_pivoting(
        pcd, o3d.utility.DoubleVector(list(params.radii))
    )
    return np.asarray(mesh.vertices), np.asarray(mesh.triangles, dtype=np.int64)


def triangle_areas(vertices: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    """Area of every triangle (same units as the vertices, squared)."""
    if len(triangles) == 0:
        return np.empty(0)
    a, b, c = (vertices[triangles[:, i]] for i in range(3))
    return 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)


def surface_area(points_or_pcd, params: AreaParams = DEFAULT_AREA_PARAMS) -> float:
    """Total BPA surface area (m² for a cloud in metres)."""
    vertices, triangles = bpa_mesh(points_or_pcd, params)
    return float(triangle_areas(vertices, triangles).sum())
