"""Bounded WGS84 import and local metric grid contracts."""

from typing import Annotated, Literal, Self, TypedDict
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_INPUT = 2_000_000
MAX_OUTPUT = 16_000_000
type Text = Annotated[
    str, Field(min_length=1, max_length=256, pattern=r"^[^\x00-\x1f\x7f]+$")
]
type Bounds = tuple[float, float, float, float]
type Position = tuple[float, float]


class SpatialError(Exception):
    def __init__(self, code: str, status: int = 422):
        self.code = code
        self.status = status
        super().__init__(code)


class Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, str_strip_whitespace=True
    )


class Options(Contract):
    name: Text
    attribution: Text
    cell_size_m: float = Field(default=25.0, ge=5, le=250)
    sigma_m: float = Field(default=50.0, ge=5, le=1000)


class Location(Contract):
    environment_id: UUID
    longitude: float | None = Field(default=None, ge=-180, le=180)
    latitude: float | None = Field(default=None, ge=-90, le=90)

    @model_validator(mode="after")
    def paired(self) -> Self:
        if (self.longitude is None) != (self.latitude is None):
            raise ValueError("Provide longitude and latitude together")
        return self


class Assignment(Location):
    cell_id: UUID | None = None


class Context(Contract):
    road_distance_m: float | None = Field(ge=0)
    building_fraction: float | None = Field(ge=0, le=1)
    vegetation_fraction: float | None = Field(ge=0, le=1)
    land_use: Text | None
    max_known_height_m: float | None = Field(gt=0)
    missing: list[str]


class PolygonGeometry(TypedDict):
    type: Literal["Polygon"]
    coordinates: list[list[Position]]


class Cell(Contract):
    id: UUID
    key: str
    row: int
    column: int
    centroid_m: Position
    area_m2: float = Field(gt=0)
    geometry: PolygonGeometry
    context: Context


class Edge(Contract):
    source: UUID
    target: UUID
    weight: float = Field(gt=0, le=1)


class GraphInfo(Contract):
    id: UUID
    version: Literal["rook-context-v1"] = "rook-context-v1"
    sigma_m: float
    edge_count: int
    components: int
    isolated: int


class Environment(Contract):
    schema_version: Literal[1] = 1
    id: UUID
    name: Text
    attribution: Text
    license: Text
    source: Text
    synthetic: bool
    geographic_crs: Literal["EPSG:4326"] = "EPSG:4326"
    projected_crs: str
    bounds_wgs84: Bounds
    geometry_version: str
    grid_version: Literal["clipped-v1"] = "clipped-v1"
    cell_size_m: float
    cell_count: int
    graph: GraphInfo
    geometry_artifact_id: UUID
    export_artifact_id: UUID


class Bundle(Contract):
    environment: Environment
    cells: list[Cell]
    edges: list[Edge]
