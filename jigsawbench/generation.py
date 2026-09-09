"""Reusable OpenAI Images API source generation; no SDK dependency.

Generation is nondeterministic. Cache returned bytes and provenance before
building tasks. Evaluation never invokes this generator.
"""
import base64
import io
import json
import os
from pathlib import Path
import urllib.error
import urllib.request
from PIL import Image
from .common import sha256,write_json


def generate(prompt: str,output: Path,model: str="gpt-image-2",size: str="1024x1024",
             quality: str="high",timeout: int=600) -> dict:
    if output.exists() or output.with_suffix(".provenance.json").exists():
        raise FileExistsError("Image or provenance output already exists")
    if not prompt.strip(): raise ValueError("Prompt cannot be empty")
    if quality not in ("auto","low","medium","high"): raise ValueError("Invalid quality")
    try: expected=None if size=="auto" else [int(n) for n in size.split("x")]
    except (ValueError,AttributeError): raise ValueError("Size must be WIDTHxHEIGHT or auto") from None
    if expected is not None and (len(expected)!=2 or min(expected)<1): raise ValueError("Invalid dimensions")
    if output.suffix.lower()!=".png": raise ValueError("Generated sources must use a .png filename")
    key=os.environ.get("OPENAI_API_KEY")
    if not key: raise ValueError("Set OPENAI_API_KEY in your environment to use the generate command")
    payload={"model":model,"prompt":prompt,"n":1,"size":size,"quality":quality,"output_format":"png"}
    request=urllib.request.Request("https://api.openai.com/v1/images/generations",
            data=json.dumps(payload).encode(),headers={"Authorization":"Bearer "+key,
                                                       "Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(request,timeout=timeout) as response:
            result=json.load(response)
    except urllib.error.HTTPError as e:
        # Never print request headers, API keys or the entire server body.
        raise RuntimeError(f"OpenAI Images API returned HTTP {e.code}; inspect your account/model access. "
                           "No automatic retry is performed, to avoid accidental duplicate charges.") from None
    items=result.get("data",[])
    if len(items)!=1 or not items[0].get("b64_json"):
        raise RuntimeError("Expected one base64-encoded generated image")
    data=base64.b64decode(items[0]["b64_json"],validate=True)
    with Image.open(io.BytesIO(data)) as im:
        if im.format!="PNG": raise RuntimeError("API returned a non-PNG image")
        im.load()
        actual=list(im.size)
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_bytes(data)
    record={"provider":"openai-images-api","request":payload,"actual_size":actual,
            "source_sha256":sha256(data),"created":result.get("created"),
            "revised_prompt":items[0].get("revised_prompt"),"usage":result.get("usage"),
            "deterministic":False}
    record["requested_dimensions_match"]=expected is None or actual==expected
    record["accepted_for_preparation"]=record["requested_dimensions_match"]
    write_json(output.with_suffix(".provenance.json"),record)
    if not record["requested_dimensions_match"]:
        raise RuntimeError(f"Generated dimensions {actual} differ from requested {expected}; bytes and rejection provenance were saved. No resizing was performed.")
    return record
