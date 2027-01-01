"""workaround: NousResearch/hermes-agent#171794

Hermes ignores a built-in speech provider (`openai`) picked in the managed config, but not a
plugin's. This one sends the audio to LiteLLM; its URL and model are in `stt.litellm`.
"""

from hermes_sdk import Plugin
from hermes_sdk.providers import TranscriptionProvider
from openai import OpenAI

plugin = Plugin()


class LiteLLM(TranscriptionProvider):
    name = "litellm"
    display_name = "LiteLLM"

    def __init__(self, services):
        self.services = services

    def setting(self, key):
        return self.services.settings.provider("transcription", self.name, key)

    def is_available(self):
        return bool(self.setting("api") and self.services.secrets.get("LITELLM_API_KEY"))

    def default_model(self):
        return self.setting("model")

    def transcribe(self, file_path, *, model=None, language=None, prompt=None, **_):
        hints = {k: v for k, v in {"language": language, "prompt": prompt}.items() if v}
        try:
            key = self.services.secrets.get("LITELLM_API_KEY")
            client = OpenAI(base_url=self.setting("api"), api_key=key, timeout=180, max_retries=1)
            with client, open(file_path, "rb") as audio:
                reply = client.audio.transcriptions.create(
                    file=audio, model=model or self.default_model(), response_format="json", **hints
                )
        except Exception as exc:  # the contract: report, never raise
            error = f"LiteLLM transcription failed: {exc}"
            return {"success": False, "transcript": "", "provider": self.name, "error": error}
        return {"success": True, "transcript": reply.text.strip(), "provider": self.name}


@plugin.provider
def litellm(services):
    return LiteLLM(services)
