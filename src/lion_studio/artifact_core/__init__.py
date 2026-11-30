"""LION artifactization: stable reading rules over changing representations.

Public pure API: observe_value -> immutable Observation -> artifactize or
project_from_readings. Source adapters and evolution remain separate consumers.
"""
from .profiles import (ReadingProfile, default_profile, PROFILE_SCHEMA,
                       GEOMETRY_PROFILE, SEMANTIC_AXES)
from .readers import Observation, Reader, ReaderRegistry, observe_value, READING_SCHEMA
from .projection import artifact_id, artifactize, project_from_readings
from .safety import ReadingError

__all__ = ["Observation", "ReadingProfile", "Reader", "ReaderRegistry", "ReadingError",
           "observe_value", "artifactize", "project_from_readings", "artifact_id",
           "default_profile", "PROFILE_SCHEMA", "READING_SCHEMA", "GEOMETRY_PROFILE", "SEMANTIC_AXES"]
