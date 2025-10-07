"""ORM model definitions."""

from __future__ import annotations

import enum
import uuid

from geoalchemy2 import Geometry
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.sql import func

from app.db.base import Base


class CommuteMode(enum.Enum):
    """Enumeration of supported commute modes."""

    DRIVE_ALONE = "drive_alone"
    CARPOOL = "carpool"
    TRANSIT = "transit"
    BIKE = "bike"
    WALK = "walk"
    TELEWORK = "telework"
    OTHER = "other"


class ZipCentroid(Base):
    """Stores centroid coordinates for ZIP codes."""

    __tablename__ = "zip_centroid"

    zip_code = Column(String(10), primary_key=True)
    lat = Column(Numeric(9, 6), nullable=False)
    lon = Column(Numeric(9, 6), nullable=False)
    geom = Column(Geometry(geometry_type="POINT", srid=4326), nullable=False)


class SurveyResponse(Base):
    """Represents a single commute survey response."""

    __tablename__ = "survey_response"
    __table_args__ = (
        Index("ix_survey_response_survey_date", "survey_date"),
        Index("ix_survey_response_home_zip", "home_zip"),
        Index("ix_survey_response_primary_mode", "primary_mode"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    respondent_id = Column(String(64), nullable=True)
    survey_date = Column(Date, nullable=False)
    home_zip = Column(String(10), ForeignKey("zip_centroid.zip_code", onupdate="CASCADE"), nullable=False)
    work_zip = Column(String(10), nullable=True)
    primary_mode = Column(
        Enum(CommuteMode, name="primary_mode_enum", create_constraint=True, native_enum=False),
        nullable=False,
    )
    days_per_week_on_site = Column(SmallInteger, nullable=False)
    one_way_distance_miles = Column(Numeric(6, 2), nullable=True)
    co2_kg_per_week = Column(Numeric(8, 2), nullable=True)
    telework_days_per_week = Column(SmallInteger, nullable=False, server_default="0")
    parking_utilization = Column(Boolean, nullable=True)
    raw_payload = Column(JSONB, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class TrafficObservation(Base):
    """Traffic monitoring observation record."""

    __tablename__ = "traffic_observation"
    __table_args__ = (Index("ix_traffic_observation_timestamp", "timestamp"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sensor_id = Column(String(64), nullable=False)
    timestamp = Column(DateTime(timezone=True), nullable=False)
    volume = Column(Integer, nullable=False)
    avg_speed_mph = Column(Numeric(5, 2), nullable=True)
    corridor = Column(String(128), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class AnalyticsRollupDaily(Base):
    """Daily analytics rollups for client/project combinations."""

    __tablename__ = "analytics_rollup_daily"
    __table_args__ = (
        UniqueConstraint("date", "client", "project", name="uq_rollup_date_client_project"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    date = Column(Date, nullable=False)
    client = Column(String(128), nullable=False)
    project = Column(String(128), nullable=False)
    mode_share_json = Column(JSONB, nullable=False, default=dict)
    avg_distance_miles = Column(Numeric(6, 2), nullable=True)
    estimated_co2_kg = Column(Numeric(10, 2), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
