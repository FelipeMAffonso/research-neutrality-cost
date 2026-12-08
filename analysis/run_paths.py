"""The folders and file names of the complete model outputs, as the Zenodo record gives them.

These functions give the paths in the Zenodo record of the complete model outputs
(https://doi.org/10.5281/zenodo.22817980), unpacked under full_outputs/: one folder for each model and condition, with a
folder for each seed of a fine-tuned model, and the names of the models, conditions and prompt sets as the README gives
them. No program in analysis/ calls these functions; the three programs of Study 1a read the judges' labels from the
folders of our runs, as we explain in the README.
"""
from pathlib import Path


def run_folder(root, model, condition):
    """The folder of an open-weight model with no training, under a prompt condition (uninstructed,
    neutrality_instruction, ...).
    """
    return Path(root) / "full_outputs" / model / condition


def trained_run_folder(root, model, condition, seed):
    """The folder of an open-weight model fine-tuned under a training condition (balanced_1927, ...) with one seed."""
    return Path(root) / "full_outputs" / model / condition / f"s{seed}"


def hosted_run_folder(root, model, condition):
    """The folder of a hosted model under a prompt condition (uninstructed, neutrality_instruction,
    truth_seeking_instruction, both_sides_instruction).
    """
    return Path(root) / "full_outputs" / model / condition


def answers_file(folder, prompt_set):
    """The answers of a model to one prompt set."""
    return Path(folder) / f"outputs_{prompt_set}.jsonl"


def judged_file(folder, prompt_set, judge):
    """The labels of one judge for the answers of a model to one prompt set."""
    return Path(folder) / f"judged_{prompt_set}_{judge}.jsonl"
