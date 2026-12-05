"""Mistral Vibe as a Hermes model provider, over the Agent Client Protocol.

Hermes starts Mistral's own `vibe-acp` for each call and sends it the turn as text (ACP has no
tools channel, so Hermes's tools travel as <tool_call> text that Hermes runs itself). The
launcher next to this file starts it with an empty environment, so it never sees Hermes's keys.
"""

from pathlib import Path

from agent.acp_client import ACPClient
from providers import register_provider
from providers.base import ProviderProfile

# Not resolved: a ConfigMap file is a link into a dated directory that each update replaces.
HERE = Path(__file__).absolute().parent
LAUNCHER = ("/bin/sh", str(HERE / "launcher.sh"))
# Also the session default in config.toml, so a failed model choice lands on it too.
MODEL = "mistral-medium-3.5"
# An empty directory: Vibe's own tools are off, so it has no reason to read or write files.
CWD = "/data/hermes/vibe/workspace"


class VibeACPClient(ACPClient):
    default_command = LAUNCHER[0]
    default_args = LAUNCHER[1:]
    marker_base_url = "acp://vibe"
    placeholder_model = MODEL
    label = "Mistral Vibe"
    missing_command_hint = "The vibe-acp binary is missing; check the hermes-plugin-sync Job."
    auth_required_hint = "Vibe refused the key; check VIBE_API_KEY in the hermes Bitwarden item."

    def __init__(self, **kwargs):
        Path(CWD).mkdir(parents=True, exist_ok=True)
        kwargs["acp_cwd"] = CWD
        super().__init__(**kwargs)


class VibeProfile(ProviderProfile):
    def create_client(self, **client_kwargs):
        return VibeACPClient(**client_kwargs)


register_provider(VibeProfile(
    name="vibe", display_name="Mistral Vibe", api_mode="chat_completions", env_vars=(),
    base_url="acp://vibe", auth_type="external_process", process_command=LAUNCHER[0],
    process_args=LAUNCHER[1:], static_models=(MODEL,), supports_health_check=False,
    supports_model_listing=False))
