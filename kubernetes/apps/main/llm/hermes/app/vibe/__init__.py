"""Mistral Vibe as a Hermes model provider, over the Agent Client Protocol.

Hermes starts Mistral's `vibe-acp` for each model call and sends it the turn as text. ACP has no
tools channel, so Hermes's tools travel as <tool_call> text that Hermes runs itself.
"""

from pathlib import Path

from agent.acp_client import ACPClient
from providers import register_provider
from providers.base import ProviderProfile

# Not resolved: a ConfigMap file links into a dated directory that each update replaces.
LAUNCHER = ("/bin/sh", str(Path(__file__).absolute().parent / "launcher.sh"))
# Vibe's session default too (config.toml), so a model it does not offer lands here.
MODEL = "mistral-medium-3.5"
# Context windows as Vibe 3.2.1 defines them; Hermes cannot ask Vibe over ACP.
WINDOWS = {MODEL: 262_144, "mistral-large-4-0": 1_048_576}
# Vibe's working directory, kept empty: its own tools are off and it has nothing to read.
WORKSPACE = Path("/data/hermes/vibe/workspace")


class VibeACPClient(ACPClient):
    default_command, default_args = LAUNCHER[0], LAUNCHER[1:]
    marker_base_url = "acp://vibe"
    placeholder_model = MODEL
    label = "Mistral Vibe"
    missing_command_hint = "vibe-acp is missing: see the hermes-plugin-sync Job."
    auth_required_hint = "Vibe refused its key: check VIBE_API_KEY in the hermes Bitwarden item."

    def __init__(self, **kwargs):
        WORKSPACE.mkdir(parents=True, exist_ok=True)
        super().__init__(**{**kwargs, "acp_cwd": str(WORKSPACE)})


class VibeProfile(ProviderProfile):
    def create_client(self, **kwargs):
        return VibeACPClient(**kwargs)

    def get_model_context_length(self, model):
        return WINDOWS.get(model)


# No model listing: the models are static, and the acp:// marker has no HTTP catalog to ask.
register_provider(VibeProfile(
    name="vibe", display_name="Mistral Vibe", base_url="acp://vibe", auth_type="external_process",
    process_command=LAUNCHER[0], process_args=LAUNCHER[1:], static_models=tuple(WINDOWS),
    supports_model_listing=False))
