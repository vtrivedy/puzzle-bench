"""Small tool-free OpenAI-compatible multimodal transport; no SDK dependency."""
import json
import urllib.error
import urllib.parse
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError("Model endpoint redirects are not allowed")


class ChatPolicy:
    def __init__(self, model, api_key, base_url="https://api.openai.com/v1", *,
                 max_output_tokens=4096, timeout=90, sampling=None):
        url=urllib.parse.urlsplit(base_url)
        if url.scheme!="https" and not (url.scheme=="http" and url.hostname in ("localhost","127.0.0.1","::1")):
            raise ValueError("Use HTTPS for remote model endpoints")
        if url.username or url.password or url.query or url.fragment: raise ValueError("Invalid model endpoint")
        if not model or not api_key: raise ValueError("Model and API key are required")
        if type(max_output_tokens) is not int or not 1<=max_output_tokens<=32768: raise ValueError("Invalid output token limit")
        sampling=sampling or {}
        if type(sampling) is not dict or set(sampling)-{"temperature","top_p","reasoning_effort","seed"}:
            raise ValueError("Sampling permits temperature, top_p, reasoning_effort and seed only")
        self.model=model;self.key=api_key;self.url=base_url.rstrip("/")+"/chat/completions"
        self.max_output_tokens=max_output_tokens;self.timeout=timeout;self.sampling=sampling
        self.opener=urllib.request.build_opener(NoRedirect)

    def complete(self, messages):
        payload={"model":self.model,"messages":messages,"max_completion_tokens":self.max_output_tokens,
                 **self.sampling}
        request=urllib.request.Request(self.url,json.dumps(payload,allow_nan=False).encode(),
                    {"Content-Type":"application/json","Authorization":"Bearer "+self.key},method="POST")
        try:
            with self.opener.open(request,timeout=self.timeout) as response:
                raw=response.read(2_097_153)
        except urllib.error.HTTPError as e:
            # Endpoint bodies can echo keys, requests or private provider diagnostics.
            raise RuntimeError(f"Model HTTP error {e.code}") from None
        except (urllib.error.URLError,TimeoutError):
            raise RuntimeError("Model network request failed or timed out") from None
        if len(raw)>2_097_152: raise RuntimeError("Model response exceeded 2 MiB")
        try:
            data=json.loads(raw)
            choice=data["choices"][0]
            message=choice["message"]
            if message.get("tool_calls") or message.get("function_call"):
                raise RuntimeError("Unexpected tool call from a tool-free endpoint")
            content=message.get("content")
            if type(content) is not str: content=""  # refusal/truncation spends a turn as invalid JSON
            usage=data.get("usage") or {}
            tokens={"input_tokens":usage.get("prompt_tokens",0),"output_tokens":usage.get("completion_tokens",0),
                    "cached_tokens":(usage.get("prompt_tokens_details") or {}).get("cached_tokens",0)}
            if any(type(v) is not int or v<0 for v in tokens.values()): raise ValueError("Invalid usage")
            tokens["usage_reported"]=bool(usage)
            tokens["finish_reason"]=choice.get("finish_reason")
            return content,tokens
        except (ValueError,KeyError,TypeError,IndexError):
            raise RuntimeError("Malformed model API response") from None


class ScriptPolicy:
    """Replay user-supplied actions. An engineering control, not a visual solver."""
    def __init__(self, actions): self.actions=iter(actions)
    def complete(self, messages):
        action=next(self.actions,{"op":"finish"})
        return (action if isinstance(action,str) else json.dumps(action)),{
            "input_tokens":0,"output_tokens":0,"cached_tokens":0,"usage_reported":False}
