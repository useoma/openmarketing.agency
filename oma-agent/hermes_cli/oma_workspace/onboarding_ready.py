"""Whether onboarding can start: its research needs agents that can run commands, a model that answers and Composio.

Saving a key doesn't try it, so without this check onboarding opened with a key that nobody accepts and then waited for its
first card without an end. Only a clear yes counts: the model answered, and Composio took the key. Without an answer nothing
starts either, and the owner can try again.

Run as a script (``python -m hermes_cli.oma_workspace.onboarding_ready``) it asks the model once, in a process of its own: only
there are the agent's keys and settings loaded the way the agent loads them.
"""

from concurrent.futures import ThreadPoolExecutor
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile

from hermes_cli.oma_broker.protocol import ENV_RUNTIME, ENV_SHELL
from terminal_backends import sandbox_required

from . import custom_mcp, host_keys
from .errors import WorkspaceError
from .process import project_command, run_campaign_command

logger = logging.getLogger(__name__)

PATH = "/workspace/onboarding/ready"
# A model on the owner's computer first has to load. All under the minute the Console waits for the answer.
ASK_SECONDS, MODEL_SECONDS = 25, 50
SILENT = "silent"  # no answer, or none that says whether the key works

# What the model's provider said, and what the owner can do about it.
_MODEL = {
    "missing": "Your AI model has no API key yet. Add it, then try again.",
    "key": "Your AI model’s provider didn’t accept the API key. Check the key, then try again.",
    "credit": "Your AI model’s account has no credit left. Add credit with the provider, then try again.",
    "model": "Your AI model’s provider doesn’t offer this model with your key. Choose another model, then try again.",
    SILENT: "OMA couldn’t confirm that your AI model works, because it didn’t answer. Check your internet connection and the model’s settings, then try again.",
}
_COMPOSIO = {
    "missing": "Add your Composio API key, then try again.",
    "key": "Composio didn’t accept the API key. Check the key, then try again.",
    SILENT: "OMA couldn’t confirm your Composio API key, because Composio didn’t answer. Check your internet connection, then try again.",
}
_COMMANDS = "Your agents can’t run commands on this computer yet, so OMA can’t research your business. Nothing was started."
# A host's keys aren't the owner's to look after.
_HOSTED = "OMA can’t use its AI model or tools right now, so it didn’t start. Try again later."


def _commands_run() -> bool:
    """OMA Desktop closes every command in. Where it can't, no command runs, and each card waits for good. A server has its
    own switch for this, and says so in Settings."""
    return not sandbox_required.desktop() or any(os.environ.get(name, "").strip() for name in (ENV_RUNTIME, ENV_SHELL))


def _model_problem(home: Path) -> str | None:
    try:
        with TemporaryFile() as answer:
            run_campaign_command(home / "oma", project_command("-m", __name__), {"HERMES_HOME": str(home)}, stdout=answer, timeout=MODEL_SECONDS)
            answer.seek(max(0, answer.seek(0, os.SEEK_END) - 4096))  # its last line, whatever a provider printed before
            said = json.loads(answer.read().splitlines()[-1])
            problem, why = said["problem"], said["why"]
    except (OSError, ValueError, LookupError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
        problem, why = SILENT, type(error).__name__
    if problem is None:
        return None
    logger.warning("The AI model isn't ready for onboarding: %s (%s)", problem, why)
    return problem if problem in _MODEL else SILENT


def _composio_problem(home: Path) -> str | None:
    from .server import composio_credentials  # the server imports this module

    composio, key = composio_credentials(home / "oma")
    if not key:
        # A host that left Composio out did so on purpose, and its owner has no key to add.
        return None if host_keys.supplied(home / "oma") else "missing"
    return {True: None, False: "key", None: SILENT}[custom_mcp.accepts(composio["url"], {composio["header"]: key}, seconds=ASK_SECONDS)]


def problem(home: Path) -> dict | None:
    """What keeps onboarding from starting, as ``{code, message}``, or ``None`` once the model and Composio both said yes."""
    with ThreadPoolExecutor(2) as pool:
        model, composio = pool.submit(_model_problem, home), pool.submit(_composio_problem, home)
        found = [(code, words, said) for code, words, said in (("model", _MODEL, model.result()), ("composio", _COMPOSIO, composio.result())) if said]
    if not found:
        # Last: the screen where the owner enters the keys passes over what no key can put right, and must still hear of a refused one.
        return None if _commands_run() else {"code": "commands", "message": _COMMANDS}
    # A refused key before a silent one. ``unchecked`` has a code of its own: the key may be right, so nobody has to enter it again.
    code, words, said = min(found, key=lambda each: each[2] == SILENT)
    return {"code": "unchecked" if said == SILENT else code, "message": _HOSTED if host_keys.supplied(home / "oma") else words[said]}


def require(home: Path) -> None:
    """Refuse to start onboarding while something it needs doesn't work."""
    if found := problem(home):
        raise WorkspaceError(422, found["message"], code=f"not_ready_{found['code']}")


def ask_model() -> tuple[str | None, str]:
    """Ask the default agent's model for one word. Return what is wrong, if anything, and the kind of answer for the log."""
    from agent.auxiliary_client import auxiliary_max_tokens_param, resolve_provider_client
    from agent.error_classifier import TRANSIENT_REASONS, FailoverReason, classify_api_error
    from hermes_cli.auth import MODEL_RATE_LIMITED_CODE, AuthError
    from hermes_cli.config import load_config_readonly
    from hermes_cli.runtime_provider import resolve_runtime_provider

    model = str(((load_config_readonly() or {}).get("model") or {}).get("default") or "").strip()
    try:
        runtime = resolve_runtime_provider()
    except AuthError as error:
        # A key that rests for a while does work.
        return (None, "resting") if error.code == MODEL_RATE_LIMITED_CODE else ("missing", "no credentials")
    provider, base_url, key = runtime.get("provider") or "", runtime.get("base_url") or "", runtime.get("api_key") or ""
    client, name = resolve_provider_client(provider, model or None, explicit_base_url=base_url or None, explicit_api_key=key or None,
                                           api_mode=runtime.get("api_mode"))
    if client is None:
        return "missing", "no client"
    said = {FailoverReason.auth: "key", FailoverReason.auth_permanent: "key", FailoverReason.billing: "credit",
            FailoverReason.model_not_found: "model", FailoverReason.model_entitlement: "model",
            # The provider knows the key and the model: it only asks for a pause, or the model thought without a word.
            FailoverReason.rate_limit: None, FailoverReason.upstream_rate_limit: None, FailoverReason.incomplete_response: None}
    reason = None
    # Some models take no cap on the answer, or none this low. Such a complaint says nothing about the key, so ask once more without.
    for cap in (auxiliary_max_tokens_param(16, model=name or model), {}):
        try:
            client.chat.completions.create(model=name or model, messages=[{"role": "user", "content": "Say OK."}], timeout=ASK_SECONDS, **cap)
            return None, "answered"
        except Exception as error:
            reason = classify_api_error(error, provider=provider, model=model, base_url=base_url, api_key=key).reason
        if reason in said or reason in TRANSIENT_REASONS:
            break
    return said.get(reason, SILENT), reason.value


def main() -> None:
    from hermes_cli.env_loader import load_hermes_dotenv

    load_hermes_dotenv(hermes_home=os.environ["HERMES_HOME"])
    problem, why = ask_model()
    sys.stdout.write(json.dumps({"problem": problem, "why": why}) + "\n")


if __name__ == "__main__":
    main()
