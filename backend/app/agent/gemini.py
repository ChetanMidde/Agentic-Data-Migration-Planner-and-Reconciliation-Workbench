import json
import time

import httpx2
from google import genai
from google.genai import errors, types

from .. import config
from ..errors import AppError
from .openai import MAX_TURNS, OVERLOADED, RETRY_WAITS, SYSTEM, first_message
from .tools import DECLARATIONS, Toolbox


def make_client():
    key = config.gemini_api_key()
    if not key:
        raise AppError(409, "gemini_not_configured",
                       "GEMINI_API_KEY is not set. Add it to backend/.env and restart the server, "
                       "or use the rule-based planner.")
    return genai.Client(api_key=key, http_options=types.HttpOptions(timeout=60_000))


class ModelUnavailable(Exception):
    pass


def run(toolbox: Toolbox, answers: list[dict], client=None) -> str:
    client = client or make_client()
    models = list(dict.fromkeys([config.gemini_model(), *config.gemini_fallback_models()]))
    failures = []
    for model in models:
        try:
            _converse(client, model, toolbox, answers)
            return model
        except ModelUnavailable as exc:
            failures.append(f"{model}: {exc}")
    raise AppError(502, "gemini_failed", "Gemini is unavailable right now. Try again in a few minutes, or use the "
                   f"rule-based planner. ({'; '.join(failures)})")


def _generate(client, model: str, contents, cfg):
    for wait in (*RETRY_WAITS, None):
        try:
            return client.models.generate_content(model=model, contents=contents, config=cfg)
        except httpx2.TimeoutException as exc:
            raise ModelUnavailable("no response within 60 seconds") from exc
        except errors.APIError as exc:
            if exc.code not in OVERLOADED:
                raise AppError(502, "gemini_failed", f"Gemini request failed: {str(exc)[:400]}") from exc
            if exc.code == 504 or wait is None:
                raise ModelUnavailable(f"{exc.code} {exc.status}") from exc
            time.sleep(wait)
        except Exception as exc:
            raise AppError(502, "gemini_failed", f"Gemini request failed: {str(exc)[:400]}") from exc


def _converse(client, model: str, toolbox: Toolbox, answers: list[dict]) -> None:
    contents = [types.Content(role="user", parts=[types.Part(text=first_message(answers))])]
    cfg = types.GenerateContentConfig(
        system_instruction=SYSTEM,
        tools=[types.Tool(function_declarations=[
            types.FunctionDeclaration(name=d["name"], description=d["description"], parameters_json_schema=d["parameters"])
            for d in DECLARATIONS])],
        tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode="ANY")),
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    for _ in range(MAX_TURNS):
        response = _generate(client, model, contents, cfg)
        content = response.candidates[0].content if response.candidates else None
        calls = [p.function_call for p in (content.parts if content else None) or [] if p.function_call]
        if not calls:
            raise AppError(502, "gemini_failed", "Gemini returned no tool call, so no plan was produced.")
        contents.append(content)
        replies = []
        for call in calls:
            result = toolbox.call(call.name, dict(call.args or {}))
            if toolbox.plan is not None:
                return
            replies.append(types.Part(function_response=types.FunctionResponse(
                id=call.id, name=call.name, response=result)))
        contents.append(types.Content(role="user", parts=replies))
    raise AppError(502, "gemini_failed", f"Gemini did not submit a valid plan within {MAX_TURNS} turns.")
