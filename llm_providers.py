"""Model connection (Claude). A session runs one conversation (system prompt, task, then
feedback rounds) and returns plain text plus token usage in one common format, so another
provider could be added here later without touching the rest of the pipeline.

Usage keys (as in config prices): input_tokens, output_tokens (incl. thinking),
cache_creation_input_tokens, cache_read_input_tokens.
"""


class AnthropicSession:
    def __init__(self, client, config, system_text, first_user_text):
        self.client, self.config = client, config
        cache = {"type": "ephemeral"}
        if config.get("cache_ttl") == "1h":             # stays cached for an hour after its last use
            cache["ttl"] = "1h"
        self.system = [{"type": "text", "text": system_text, "cache_control": cache}]
        self.messages = [{"role": "user", "content": first_user_text}]

    def ask(self, effort, model=None):
        kw = dict(model=model or self.config["model"], max_tokens=self.config["max_tokens"], system=self.system,
                  messages=self.messages, thinking={"type": "adaptive"}, output_config={"effort": effort})
        if hasattr(self.client.messages, "stream"):
            with self.client.messages.stream(**kw) as stream:
                r = stream.get_final_message()
        else:                                   # test doubles
            r = self.client.messages.create(**kw)
        text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        self.messages.append({"role": "assistant", "content": text})
        u = r.usage
        usage = {k: int(getattr(u, k, 0) or 0) for k in
                 ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")}
        return text, usage, "max_tokens" if r.stop_reason == "max_tokens" else "end"

    def add_user(self, text):
        self.messages.append({"role": "user", "content": text})


def make_client(config):
    import anthropic
    return anthropic.Anthropic()       # reads ANTHROPIC_API_KEY


def start_session(client, config, system_text, first_user_text):
    return AnthropicSession(client, config, system_text, first_user_text)


API_KEY_VARS = {"anthropic": ("ANTHROPIC_API_KEY",)}
