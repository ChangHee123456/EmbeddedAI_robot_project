# -*- coding: utf-8 -*-
"""Detector-label routing only; no camera, kinematics, or motor imports.

The detector supplies quality, not this module: the six object labels mean
``normal`` and the generic ``defective`` label means ``defective``. This is not
an independent inspection of whether an object is physically defective.

A semantic destination is not a motion command. Every decision still requires
verified geometry and measured bin coordinates. A generic defect label cannot
identify its object type, pose, grasp height, or width.
"""

NORMAL_OBJECT_CLASSES = ("AA", "ball", "bita500", "cup", "eraser", "square")


def sorting_decision(detector_label):
    """Return a planning-only quality/bin decision for an exact detector label.

    Unknown labels are held for review. Aliases and quality guesses are not
    applied: a model's class names must be checked before it is connected.
    ``route`` means a semantic destination was identified; it never authorizes
    execution. ``defective`` still lacks an object-specific grasp definition.
    """
    object_class = None
    quality = "unknown"
    destination_bin = None
    action = "hold"
    if isinstance(detector_label, str):
        if detector_label in NORMAL_OBJECT_CLASSES:
            object_class = detector_label
            quality = "normal"
            destination_bin = "normal"
            action = "route"
        elif detector_label == "defective":
            quality = "defective"
            destination_bin = "defective"
            action = "route"
    return {
        "detector_label": detector_label,
        "quality": quality,
        "quality_basis": "detector_label_only",
        "object_class": object_class,
        "destination_bin": destination_bin,
        "destination_base_mm": None,
        "action": action,
        "requires_geometry": True,
        "planning_only": True,
    }
