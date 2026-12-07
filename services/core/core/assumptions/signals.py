"""Signals the extractor may put into `JobSpec.signals`. Plain strings, listed here once."""

from __future__ import annotations

from enum import StrEnum


class Signal(StrEnum):
    OLD_BUILDING = "building:old"  # tenement or pre-1990 block
    DEVELOPER_STATE = "building:developer_state"  # new build, no demolition
    PIPES_HIDDEN = "pipes:hidden"
    PIPES_UNKNOWN = "pipes:unknown"  # nothing said about pipes
    WALK_IN_SHOWER = "shower:walk_in"
    LINEAR_DRAIN = "drain:linear"
    WATERPROOFING_UNSPECIFIED = "waterproofing:unspecified"
    FLOOR_AREA_ONLY = "dims:floor_area_only"
    TILES_TO_CEILING_UNSPECIFIED = "tiles:to_ceiling_unspecified"
    LONG_SIDE_100 = "tiles:long_side_100"  # long side >= 100 cm
    HERRINGBONE = "tiles:herringbone"
    DIAGONAL = "tiles:diagonal"
    MOSAIC = "tiles:mosaic"
    # Wet devices, one signal per device. Used to count plumbing points when state is not developer.
    DEVICE_WC = "device:wc"
    DEVICE_SINK = "device:sink"
    DEVICE_SHOWER_OR_TUB = "device:shower_or_tub"
    DEVICE_WASHER = "device:washer"
    WC_FLOOR_STANDING = "wc:floor_standing"  # client wants a compact or floor-standing WC
    AREA_WITHOUT_UNIT = "dims:area_without_unit"  # "lazienka ok. 5 m": 5 is m2 of floor
    FULL_RENOVATION = "scope:full_renovation"  # renovation from scratch
    WOODEN_STAIRS = "access:wooden_stairs"  # upper floor reached by wooden stairs
    UPPER_FLOOR_NO_LIFT = "access:upper_floor_no_lift"
