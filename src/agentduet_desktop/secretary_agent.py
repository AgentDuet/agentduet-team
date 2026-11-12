"""Team call daemon: start the local API, merge recordings and maintain the telephony channel."""

import asyncio
import json
import logging
import os
import sys
import pathlib
from datetime import datetime

from dotenv import load_dotenv

from agentduet import (
    CallAudioConfig,
    IncomingMessage,
    InboundCallMode,
    TriggerConditionsBuilder,
    Network,
    SendDduetMessage,
    SendWAMessage,
    Session,
    SessionManager,
    SessionManagerConfig,
    new_session_id,
)

# NOT `brain` and `people` — see the message handler, which imports them where it uses them.
# At module level they made carrying a call load the answering agent and the five modules behind
# it, so a product that answers nobody paid for the whole agent at startup. tests/test_boundary.py
# fails if they come back.
from . import paths
from . import status

CONNECTOR_POLL_SECONDS = 2

HERE = pathlib.Path(__file__).parent
RUN = paths.RUN
LOG = RUN / "queries.jsonl"
SESSIONS = RUN / "sessions.json"   # asker -> who we may reply to (read by secretary_mcp)
OUTBOX = RUN / "outbox.jsonl"      # owner replies queued by secretary_mcp.reply_to

# Explicitly the INSTANCE file. A bare load_dotenv() searches the CWD and found the
# install-dir .env left behind by the migration — and since load_dotenv never overrides an
# already-set variable, that stale copy won every race against the real config. The daemon
# then ran a model the owner had already replaced, reporting nothing wrong.
load_dotenv(paths.ENV_FILE)
# Log to a FILE as well as stdout. Launched from Finder as a .app — the way the owner will
# actually start it — stdout goes nowhere, so without this a failed start is completely
# silent: no window, no error, nothing to send anyone. This file is the first thing to ask
# for in a bug report.
_handlers: list[logging.Handler] = [logging.StreamHandler()]
try:
    paths.RUN.mkdir(parents=True, exist_ok=True)
    _handlers.append(logging.FileHandler(paths.RUN / "daemon.log", encoding="utf-8"))
except OSError:
    pass          # a read-only or missing instance dir must not stop the daemon starting
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=_handlers)
logger = logging.getLogger("secretary")
# The SDK's connect/inbound logs are DEBUG; without this a silent channel looks
# identical to a working one with no traffic.
logging.getLogger("agentduet.session_manager").setLevel(logging.DEBUG)
logging.getLogger("agentduet.session_manager_connection").setLevel(logging.INFO)

async def run_channel() -> None:
    """One attempt at the AgentDuet channel. Raises if it cannot connect, so main() can retry."""
    # 24 kHz, NOT the SDK's 16 kHz default. The Qwen adapter declares
    # output_audio_format="pcm24" and emits 24 kHz mono; negotiating 16 kHz meant every sample
    # was played 1.5x too slowly with the pitch dropped about a fifth. Symptom on a real call:
    # an agent that "speaks verrrry slowly" and sounds male even though the voice is female.
    # If the voice model is ever changed, this has to match ITS output rate.
    # TOKEN FIRST, API KEY SECOND. Signing in provisions the connector server-side and hands
    # back a rotating token, so a signed-in install needs neither value in .env. The api_key path
    # is untouched for installs that predate sign-in, and the SDK's `x-api-key` handshake branch
    # is likewise untouched upstream — so both work, and neither has to be migrated.
    #
    # The provider is passed as a CALLABLE, not a token: the SDK calls it before every connect
    # attempt, which is the only moment that knows whether the cached one is still good. Handing
    # over a string here would freeze a credential that expires in thirty minutes into a daemon
    # that runs for weeks.
    from . import connector, oauth
    kwargs = dict(call_audio=CallAudioConfig(sample_rate=connector.CALL_SAMPLE_RATE))
    if oauth.signed_in():
        # TOKEN ONLY. The SDK rejects a config carrying both — "token_provider is a standalone
        # auth mode: remove api_key / connector_uuid / cert_path". The connector is a CLAIM
        # inside the token, so passing it alongside is at best redundant and at worst a second
        # source of truth that can disagree with the credential actually presented.
        kwargs["token_provider"] = oauth.token_provider
    else:
        kwargs["api_key"] = os.getenv("AGENTDUET_API_KEY")
        kwargs["connector_uuid"] = os.getenv("AGENTDUET_CONNECTOR_UUID")
    config = SessionManagerConfig.create(**kwargs)

    async with SessionManager(config) as sm:
        from . import carry
        calls_on = carry.register(sm)
        status.set_voice(False)
        messages_on = False

        builder = (TriggerConditionsBuilder()
                   .inbound_message(messages_on)
                   .outbound_message(messages_on))
        if calls_on:
            builder = builder.inbound_call(InboundCallMode.ALL)
            # AND THE CALLS THIS LINE PLACES. Without this the connector never announces them,
            # so `on_outgoing_call` cannot fire however carefully it is registered — the app
            # simply sees nothing when the owner rings someone from their own phone.
            builder = builder.outbound_call(True)
        # NOT FATAL (2026-08-11). This raised, and the raise killed the whole channel: connect,
        # register, die, retry — forever, with the daemon reporting only "channel unavailable".
        #
        # Two facts make dying the wrong response. Trigger conditions PERSIST SERVER-SIDE, so a
        # connector that was configured by an earlier run is still configured when this call
        # fails. And NONE of the SDK's own examples call this at all — `basic_example`,
        # `wa_echo_bot` and `connect_spy_isolated` connect, register a handler and run — which
        # means a connector is expected to work without it. Verified: with this call skipped the
        # socket stays up indefinitely, where with it the server closes the connection.
        #
        # So try it, say plainly what happened, and carry on. Setting triggers is an attempt to
        # ENSURE a state, not a precondition for running — and refusing to answer the phone
        # because we could not re-assert a setting that may already be correct is a worse
        # failure than the one it guards against.
        try:
            await sm.setup_trigger_conditions(builder.build())
            logger.info("trigger conditions set: inbound_message=%s, outbound_message=%s, "
                        "inbound_call=%s, outbound_call=%s", messages_on, messages_on,
                        "ALL" if calls_on else "off", calls_on)
        except Exception as exc:
            logger.warning(
                "could not set trigger conditions (%s: %s) — carrying on with whatever the "
                "connector already has. If nothing arrives, that is the first thing to check.",
                type(exc).__name__, exc)

        # THE TRANSCRIPTION WORKER IS NOT STARTED HERE. It used to be, with a comment claiming
        # it was "started unconditionally" — and this function is reached only after `main`
        # waits for a connector, and is then re-entered by the reconnect loop below it. So the
        # claim was false in both directions: no connector meant no transcripts and no merge at
        # all, including for legs a previous run left unfinished, which is the case the comment
        # cited as the reason for starting it; and every channel drop started ANOTHER worker,
        # against a queue derived from the filesystem and documented as strictly sequential.
        # Moved to `main`, once, before the connector wait.

        logger.info("AgentDuet channel connected — inbound is live")
        status.set_channel("live")
        try:
            # install_signal_handlers=False is REQUIRED, not a preference: shell.py runs this
            # coroutine on a worker thread so pywebview can own the main one, and the SDK's
            # handler install calls set_wakeup_fd, which raises RuntimeError off the main
            # thread. The SDK means to degrade gracefully there but only catches
            # (NotImplementedError, AttributeError, ValueError), so the RuntimeError escaped
            # and killed the channel one line after "inbound is live" — a connector that
            # connected, set its triggers, then dropped every 5s forever.
            # We do not want them regardless: `cli stop` owns shutdown and escalates to
            # SIGKILL itself.
            watch = asyncio.create_task(_close_when_signed_out(sm))
            try:
                await sm.run_forever(install_signal_handlers=False)
            finally:
                watch.cancel()
        finally:
            # run_forever returning is a disconnect, not a shutdown: main() reconnects.
            status.set_channel("retrying", "disconnected")


async def _close_when_signed_out(sm) -> None:
    """Close a live channel once its credential is gone — a sign-out, or a key removed.

    SIGNING OUT DID NOT STOP CALLS (found 2026-09-29). The session was opened with the token,
    and the SDK asks for a token again only to refresh or reconnect, so a channel signed out of
    stayed live — the hub's light still green, calls still arriving — while Settings said they
    had stopped. `connector_ready` is the same fresh check that opens the channel; when it turns
    false the session is closed, and `main` waits for a credential as a fresh install does.
    """
    while True:
        await asyncio.sleep(CONNECTOR_POLL_SECONDS)
        if not connector_ready():
            logger.info("The connector's credential is gone (signed out, or the key removed) — "
                        "closing the channel.")
            await sm.disconnect()
            return


def connector_ready() -> bool:
    """Whether the channel can be opened — by EITHER route, checked fresh every time.

    Delegates rather than repeating the test. This asked only for the two environment variables,
    which is right for an api-key install and wrong for a signed-in one: signing in provisions
    the connector server-side, so neither variable is ever set and this returned False forever.
    The daemon would have sat polling for a credential that was never going to arrive in the
    environment, while the owner watched a completed sign-in do nothing.

    Read fresh every time, never captured at startup: the settings page and the sign-in callback
    both write into the RUNNING process, so a credential arriving later must take effect without
    a restart."""
    from . import connector
    return connector.configured()


async def main() -> None:
    """Owner site first, channel second — and never let the channel take the site down.

    Everything used to live inside `async with SessionManager(...)`, so an unreachable
    endpoint killed the whole process. After a laptop restart with the SD-WAN not yet up,
    that meant the owner could not see their OWN queue because a network they were not on
    was down. The queue, the history and the escalations are all local; none of them need
    the channel. Only inbound and outbound messages do.

    So the site binds unconditionally, and the channel is retried behind it with backoff.
    Reconnecting when the VPN returns then costs nothing.
    """
    # Localhost-only + token; see web.py. NOT fatal any more: the site is a transitional
    # surface, and the owner reaches this daemon through the mcp (docs/design.md). Answering
    # a stranger's call must not depend on a UI having bound a port — the daemon IS the
    # product. This used to raise SystemExit(1), which meant a port clash took the phone off
    # the air.
    try:
        from . import web
        logger.info("Owner site: %s", await web.start())
    except OSError as exc:
        # THE PORT BEING TAKEN IS A DIFFERENT FAILURE, and it must not be shrugged off. It means
        # ANOTHER DAEMON IS ALREADY RUNNING, and one connector has one client — a second racing
        # `call.answer()` is the documented way to break inbound. Carrying on also corrupts the
        # only way to manage them: this process has already written its pid to the pid file, so
        # `stop` now targets the impostor and leaves the real daemon serving stale code.
        #
        # Cost of getting this wrong, observed 2026-08-26: every `./dev.sh` for an hour started a
        # second daemon that could not bind, took over the pid file, and left the original
        # serving code from two hours earlier. Edits appeared to do nothing; tests of those edits
        # were meaningless.
        if getattr(exc, "errno", None) in (98, 48) or "address already in use" in str(exc).lower():
            logger.error("Port %s is already in use — another AgentDuet daemon is running. "
                         "Not starting a second one: one connector has one client, and two "
                         "would race for every call. Stop the other one first "
                         "(`agentduet-desktop stop`), or set SECRETARY_WEB_PORT.",
                         os.getenv("SECRETARY_WEB_PORT") or web.PORT)
            raise SystemExit(1)
        logger.warning("Owner site did not start (%s: %s) — carrying on. Inbound is unaffected; "
                       "reach this daemon through the mcp, or `agentduet-desktop status`.",
                       type(exc).__name__, exc, exc_info=True)
    except Exception as exc:
        # WITH THE STACK. "did not start (PermissionError: …)" named the file and not who read
        # it, which is the half needed to fix it (found in the App Store sandbox spike).
        logger.warning("Owner site did not start (%s: %s) — carrying on. Inbound is unaffected; "
                       "reach this daemon through the mcp, or `agentduet-desktop status`.",
                       type(exc).__name__, exc, exc_info=True)

    logger.info("AgentDuet Team is running")

    # SECRETARY_CHANNEL=0 runs the owner site WITHOUT connecting to AgentDuet. One client per
    # connector is a hard constraint — a second one makes call.answer() race — so anything that
    # needs the local decision path but not real inbound traffic (the behaviour suite, offline
    # work on the site) must be able to skip the channel rather than fight the live daemon.
    if os.getenv("SECRETARY_CHANNEL", "1") == "0":
        logger.info("AgentDuet channel disabled (SECRETARY_CHANNEL=0) — site only")
        status.set_channel("off", "SECRETARY_CHANNEL=0")
        while True:
            await asyncio.sleep(3600)

    # SETUP MODE — the same site-only state as above, entered from the instance's own state
    # instead of from an env var.
    #
    # WHY THIS IS A MODE AND NOT A DETAIL. The process an owner double-clicks is BOTH the
    # installer and the daemon: it serves setup.html and, until now, also took the connector
    # while doing it. One client per connector is a hard constraint, so that is what forces
    # `service.handover` to start the installed copy and have it WAIT on this pid — the installer
    # is holding the one client the connector allows. Nothing in an unfinished setup needs the
    # channel: the only thing anyone can do with this process is fill in the pages.
    #
    # DERIVED FROM STATE, NOT FROM A FLAG. Whoever double-clicks a downloaded binary passes no
    # arguments at all — cli.main() turns an empty argv into `run` — so a `--setup` flag would
    # have to be supplied by the one person who is not there to supply it. State also answers
    # correctly for the case a flag cannot see: an install whose model key was removed stops
    # answering strangers with no brain, instead of holding the channel open.
    #
    # A POLL, NOT ONE CHECK, for the same reason the connector wait below is one: attaching a
    # model and recording a name both happen in THIS process (the setup pages write os.environ as
    # well as .env), so the channel can open the moment setup finishes — pressing Done and
    # handing over to the installed copy is how the owner tidies up, not how they get a channel.
    # cannot_answer, NOT setup_pending: only "answering is impossible" may close the channel.
    # setup_pending is a superset that also covers a blank name, and gating on it took a LIVE
    # secretary off the air — this machine's instance had a working key, a claimed connector and
    # inbound calls being answered, with no name ever filled in. See owner.cannot_answer.
    from . import owner
    if why := owner.cannot_answer():
        logger.info("Cannot answer anyone yet (%s) — serving the setup pages only. The AgentDuet "
                    "channel stays closed and the connector is not claimed until this is fixed.",
                    why)
        status.set_channel("setup", why)
        while owner.cannot_answer():
            await asyncio.sleep(CONNECTOR_POLL_SECONDS)
        logger.info("A model is attached — opening the channel, no restart needed.")

    # No connector configured — the ordinary state on a machine that has just installed this.
    # Entering the retry loop would fill the log with connection failures for a channel the
    # owner has not been given yet, which reads as broken rather than as not-yet-set-up.
    # No connector yet — the ordinary state of a fresh install. Entering the retry loop would
    # fill the log with failures for a channel the owner has not been given yet, which reads as
    # broken rather than as not-yet-set-up.
    #
    # But WAIT for one rather than sleeping forever. The owner adds a connector on the settings
    # page minutes after first launch, and `save_connector` puts it in os.environ of THIS
    # process — so the only thing that made a restart necessary was this branch never looking
    # again. The symptom was a chip reading "not connected" while the credential sat there
    # correct, advising the owner to check a network that was fine.
    # RECORDINGS BECOME TRANSCRIPTS REGARDLESS OF THE CHANNEL, and exactly once. The queue is
    # derived from the filesystem, so this is a no-op when nothing was carried — and it is the
    # only thing that picks up legs a previous run left unfinished, which must not depend on a
    # connector the owner may have signed out of. Started here rather than in `run_channel`
    # because that is re-entered on every reconnect: one worker per drop, all draining the same
    # directory, against a queue whose whole design is one file at a time.
    # THE RECORDER EDITION has no transcription, so its queue only merges each call's two legs
    # into the one file the owner keeps (merge.py) — the same step the full edition does after
    # the words.
    from . import edition
    from . import merge as _m
    asyncio.create_task(_m.worker())

    # IS THERE A NEWER BUILD? Started here for the same reason as the queue above — after the
    # site is bound, on the daemon's own loop, and regardless of the connector. It sleeps first
    # and asks GitHub four times a day; an offline machine gets a log line at info and nothing
    # else, which is the supported case rather than a fault.
    from . import update as _u
    asyncio.create_task(_u.worker())

    # WAS ANYTHING ARRANGED? A pass over recent messages and transcripts that offers ONE
    # calendar entry under the balloon it came from. Same placement argument as the two above:
    # the daemon's own loop, after the site binds, regardless of the connector — the queue is
    # derived from what is already on disk, so it is a no-op on an install with no model and
    # nothing to read.
    #
    # NONE OF THESE THREE IN THE RECORDER EDITION, which contains no speech engine and no model.
    pass

    # AGENTDUET AI HAS NO LINE: it reads the recordings AgentDuet Recorder leaves in the folder
    # (ingest.py), and never waits for, or opens, a channel.
    pass

    if not connector_ready():
        logger.info("No AgentDuet connector yet — running the owner's view only. "
                    "Sign in, or set AGENTDUET_API_KEY and AGENTDUET_CONNECTOR_UUID. "
                    "Everything local works; only inbound needs a connector. "
                    "Waiting for one to arrive.")
        status.set_channel("unset")
        while not connector_ready():
            await asyncio.sleep(CONNECTOR_POLL_SECONDS)
        logger.info("A connector was added — connecting without a restart.")

    status.load_number(SESSIONS)      # so a restart shows the number before new traffic
    delay = 5
    while True:
        # SIGNED OUT SINCE THE LAST CONNECT: wait for a credential rather than retry without one.
        if not connector_ready():
            status.set_channel("unset")
            while not connector_ready():
                await asyncio.sleep(CONNECTOR_POLL_SECONDS)
            logger.info("A connector was added — connecting without a restart.")
            delay = 5
        try:
            status.set_channel("connecting")
            await run_channel()
        except Exception as exc:
            logger.warning("AgentDuet channel unavailable (%s: %s) — owner site stays up, "
                           "retrying in %ds", type(exc).__name__, exc, delay)
            status.set_channel("retrying", f"{type(exc).__name__}: {str(exc)[:120]}")
            await asyncio.sleep(delay)
            delay = min(delay * 2, 120)      # back off, but keep trying: the VPN may return
        else:
            delay = 5                        # a clean exit from run_forever: reconnect promptly


def run() -> int:
    """Synchronous entry point, for `agentduet-desktop run`."""
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(run())
