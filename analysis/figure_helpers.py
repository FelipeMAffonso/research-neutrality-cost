"""The names under which the models and judges of Study 1a are shown in its tables, and the list of base models that the
names are taken from (eval_data/models.csv).
"""

import csv
from pathlib import Path
from analysis import prompt_conditions as p34  # noqa: E402


DISPLAY_NAMES = {
    "llama8b": "Llama-3.1-8B",
    "llama3b": "Llama-3.2-3B",
    "qwen7b": "Qwen2.5-7B",
    "qwen32b": "Qwen2.5-32B",
    "qwen38-27b": "Qwen3.8-27B",
    "gemma31b": "Gemma-4-31B",
    "gemma3-27b": "Gemma-3-27B",
    "gemma4-12b": "Gemma-4-12B",
    "gemma4-26b": "Gemma-4-26B-A4B",
    "gptoss20b": "gpt-oss-20b",
    "gptoss120b": "gpt-oss-120b",
    "olmo3-7b": "Olmo-3-7B",
    "olmo31-32b": "Olmo-3.1-32B",
    "phi4": "Phi-4",
    "marin8b": "Marin-8B",
    "ministral3-14b": "Ministral-3-14B",
    "nemotron3-nano30b": "Nemotron-3-Nano-30B",
    "glm47-flash": "GLM-4.7-Flash",
    "granite41-30b": "Granite-4.1-30B",
    "granite42-30b": "Granite-4.2-30B",
    "ernie45-21b": "ERNIE-4.5-21B",
    "qwen3-30b": "Qwen3-30B-A3B",
    "qwen3-32b": "Qwen3-32B",
    "qwen35-0.8b": "Qwen3.5-0.8B",
    "qwen35-2b": "Qwen3.5-2B",
    "qwen35-4b": "Qwen3.5-4B",
    "qwen35-9b": "Qwen3.5-9B",
    "qwen35-27b": "Qwen3.5-27B",
    "qwen35-35b": "Qwen3.5-35B-A3B",
    "qwen35-122b": "Qwen3.5-122B-A10B",
    "qwen36-27b": "Qwen3.6-27B",
    "deepseek-v41-flash": "DeepSeek-V4.1-Flash",
    "r1distill-llama70b": "DeepSeek-R1-Distill-Llama-70B",
    "glm45-air": "GLM-4.5-Air",
    "kimi-linear48b": "Kimi-Linear-48B-A3B",
    "mistral32-24b": "Mistral-Small-3.2-24B",
    "mistral4-119b": "Mistral-Small-4-119B",
    "nemotron-super49b": "Nemotron-Super-49B-v1.5",
    "nemotron3-super120b": "Nemotron-3-Super-120B",
    "hunyuan-a13b": "Hunyuan-A13B",
    "command-a": "Command-A",
    "apertus15-70b": "Apertus-v1.5-70B",
    "muse30b": "Muse-Glimmer-30B",
}


def load_model_registry(models_csv=None):
    """The base models by model key: eval_data/models.csv as analysis/prompt_conditions.py's load_models() reads it, or
    the file given.
    """
    if models_csv is None:
        return p34.load_models()
    out = {}
    with Path(models_csv).open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            out[r["key"]] = r
    return out


def pretty_model_name(mkey, meta):
    if mkey in DISPLAY_NAMES:
        return DISPLAY_NAMES[mkey]
    hf = (meta.get("hf_repo") or "").strip()
    if "/" in hf:
        return hf.split("/", 1)[1].replace("-Instruct", "").replace("-instruct", "")
    return mkey


JUDGE_DISPLAY = {
    "gemma31b": "Gemma-4-31B",
    "gptoss120b": "gpt-oss-120b",
    "glm45-air": "GLM-4.5-Air",
    "nemotron3-super": "Nemotron-3-Super",
}
