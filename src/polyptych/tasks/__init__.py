"""Task modules for the slide, infographic and comic pipelines."""

from .task_01_genre import run_task_01
from .task_02_analysis import run_task_02
from .task_03_structure import run_task_03
from .task_04_content import run_task_04
from .task_05_design import run_task_05
from .task_06_slides import run_task_06
from .task_07_prompts import run_task_07, run_task_07_single_slide

# Infographic pipeline tasks
from .task_i0_analysis import run_task_i0
from .task_i1_design import run_task_i1
from .task_i2_prompts import run_task_i2
from .task_i2_critique import run_task_i2_critique, run_task_i2_refine

# Comic pipeline tasks
from .task_a0_characters import run_task_a0
from .task_k0_count import run_task_k0
from .task_k1_beats import run_task_k1
from .task_k2_pages import run_task_k2
from .task_k3_panels import run_task_k3
from .task_kc_critique import (
    run_task_kc_read,
    run_task_kc_refine_k3,
    run_task_kc_review,
)
from .task_refs import run_task_refs

__all__ = [
    "run_task_01",
    "run_task_02",
    "run_task_03",
    "run_task_04",
    "run_task_05",
    "run_task_06",
    "run_task_07",
    "run_task_07_single_slide",
    # Infographic pipeline
    "run_task_i0",
    "run_task_i1",
    "run_task_i2",
    "run_task_i2_critique",
    "run_task_i2_refine",
    # Comic pipeline
    "run_task_a0",
    "run_task_k0",
    "run_task_k1",
    "run_task_k2",
    "run_task_k3",
    "run_task_kc_read",
    "run_task_kc_refine_k3",
    "run_task_kc_review",
    "run_task_refs",
]
