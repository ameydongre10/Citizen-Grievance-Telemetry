"""Centralized domain constants, enums, and enumerations."""

from enum import StrEnum


class UserRole(StrEnum):
    CITIZEN = "citizen"
    OFFICER = "officer"
    ADMIN = "admin"


class Category(StrEnum):
    GARBAGE = "garbage"
    WATER_SEWAGE = "water_sewage"
    POTHOLE = "pothole"
    STREETLIGHT = "streetlight"
    OTHER = "other"


class Urgency(StrEnum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
    CRITICAL = "Critical"


class WorkflowStatus(StrEnum):
    SUBMITTED = "SUBMITTED"
    ASSIGNED = "ASSIGNED"
    RESOLVED_PENDING_VERIFICATION = "RESOLVED_PENDING_VERIFICATION"
    VERIFIED_CLOSED = "VERIFIED_CLOSED"
    UNVERIFIED_CLOSED = "UNVERIFIED_CLOSED"
    REOPENED = "REOPENED"
    REJECTED = "REJECTED"


class FilingStatus(StrEnum):
    NOT_STARTED = "NOT_STARTED"
    QUEUED = "QUEUED"
    FILED = "FILED"
    FAILED = "FAILED"
    NEEDS_HUMAN = "NEEDS_HUMAN"


class PoiType(StrEnum):
    HOSPITAL = "hospital"
    SCHOOL = "school"


class PhotoType(StrEnum):
    BEFORE = "before"
    AFTER = "after"


class SlaBand(StrEnum):
    GREEN = "GREEN"
    AMBER = "AMBER"
    RED = "RED"
