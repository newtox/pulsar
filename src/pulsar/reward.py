"""The Twitch channel point reward: viewers choose a language, and the streamer speaks it."""
import asyncio
import json

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from .constants import TWITCH_CLIENT_ID
from .i18n import tr
from .log import log
from .translator import TranslationError
from .twitch import SignedOut, Twitch, TwitchError
from .updater import ssl_context
from .wishes import find_language

EVENTS_URL = "wss://eventsub.wss.twitch.tv/ws"
REWARDS = "/channel_points/custom_rewards"
RETRY_SECONDS = 5
CLOSE_SECONDS = 5
WELCOME_SECONDS = 15


def open_events(url):
    return connect(url, ssl=ssl_context() if url.startswith("wss:") else None)


class Reward:
    """Shows the reward on Twitch while it's switched on, and translates whenever somebody redeems it."""

    def __init__(self, engine):
        self.engine = engine
        self.twitch = Twitch(TWITCH_CLIENT_ID)
        self.active = False
        self.connected = False
        # The address and the code while the streamer signs in.
        self.login = None
        self.error = ""
        # What happened with the last redemption.
        self.last = ""
        self.reward_id = None
        self.task = None
        self.seen = set()
        self.redemptions = set()

    # Called from the engine's thread

    def start(self):
        """Hides the reward if it's still visible after a crash."""
        if self.twitch.channel and self.engine.cfg["reward_visible"]:
            self._run(self._clean_up)

    def sign_in(self):
        if self.login is None:
            self.error = ""
            self._run(self._sign_in)

    def cancel_sign_in(self):
        if self.login is not None:
            self.task.cancel()

    def sign_out(self):
        self.switch(False)
        self._run(self._sign_out)

    def switch(self, on):
        """Shows or hides the reward.

        Raises:
            TranslationError: If nobody is signed in to Twitch.
        """
        if on and not self.twitch.channel:
            raise TranslationError(tr("Sign in to Twitch first."))
        if on == self.active:
            return
        self.active = on
        if on:
            self.error = self.last = ""
            self._run(self._serve)
        else:
            self.task.cancel()

    async def close(self):
        """Hides the reward and gives the points back for what is still running."""
        if self.task:
            self.task.cancel()
        if waiting := [task for task in (self.task, *self.redemptions) if task and not task.done()]:
            await asyncio.wait(waiting, timeout=CLOSE_SECONDS)

    # Also called from the window

    def text(self):
        """The state as a sentence."""
        if self.login:
            return tr("Confirm the login on Twitch")
        if self.error:
            return self.error
        if not self.twitch.channel:
            return tr("Not signed in")
        if not self.active:
            return tr("The reward is hidden")
        return tr("The reward is visible") if self.connected else tr("Connecting …")

    def _run(self, work):
        """Starts the work once the previous one has cleaned up after itself."""
        previous = self.task

        async def wait_and_work():
            if previous and not previous.done():
                await asyncio.wait([previous])
            await work()

        self.task = asyncio.create_task(wait_and_work())

    async def _sign_in(self):
        self.login = {"url": "", "code": ""}
        try:
            code = await asyncio.to_thread(self.twitch.ask_for_login)
            self.login = {"url": code["verification_uri"], "code": code["user_code"]}
            async with asyncio.timeout(code["expires_in"]):
                while not await asyncio.to_thread(self.twitch.finish_login, code["device_code"]):
                    await asyncio.sleep(code["interval"])
        except TimeoutError:
            self.error = tr("The code has expired. Please try again.")
        except (OSError, TwitchError) as e:
            self.error = tr("The login didn't work: {error}", error=e)
        finally:
            self.login = None

    async def _sign_out(self):
        self.twitch.forget()
        self.reward_id = None
        self.error = self.last = ""

    async def _clean_up(self):
        try:
            rewards = await asyncio.to_thread(self._own_rewards)
            if rewards:
                self.reward_id = rewards[0]["id"]
                await asyncio.to_thread(self._hide)
        except (OSError, TwitchError) as e:
            log.info("Twitch: the reward can't be hidden: %s", e)

    async def _serve(self):
        """Keeps the reward visible until it's cancelled."""
        try:
            shown = False
            while True:
                try:
                    if not shown:
                        await self._in_thread(self._show)
                        shown = True
                    await self._listen()
                except (OSError, WebSocketException) as e:
                    self.connected = False
                    log.info("Twitch: connection lost: %s", e or type(e).__name__)
                    await asyncio.sleep(RETRY_SECONDS)
        except TwitchError as e:
            log.info("Twitch: %s", e)
            self.error = self._explain(e)
            self.active = False
            if isinstance(e, SignedOut):
                self.twitch.forget()
        finally:
            self.connected = False
            if self.engine.cfg["reward_visible"] and self.twitch.channel:
                try:
                    await asyncio.to_thread(self._hide)
                except (OSError, TwitchError) as e:
                    log.info("Twitch: the reward can't be hidden: %s", e)

    def _explain(self, error):
        # Only affiliates and partners have channel points.
        if error.status == 403:
            return tr("Twitch refuses the reward. Channel points need a channel that is affiliate or partner.")
        return tr("Twitch: {error}", error=error) if not isinstance(error, SignedOut) else str(error)

    async def _in_thread(self, function):
        """Like to_thread, but a cancelled call is still finished. Otherwise nobody knew about the new reward."""
        work = asyncio.create_task(asyncio.to_thread(function))
        try:
            return await asyncio.shield(work)
        except asyncio.CancelledError:
            await asyncio.wait([work])
            if not work.cancelled():
                work.exception()
            raise

    # Requests, in other threads

    def _own_rewards(self):
        """The rewards that Pulsar has created. Twitch doesn't let it change any others."""
        query = {"broadcaster_id": self.twitch.channel["id"], "only_manageable_rewards": "true"}
        return self.twitch.call("GET", REWARDS, query)["data"]

    def _show(self):
        """Shows the reward, and creates it the first time. An existing one keeps its title, price and limits,
        so the streamer can change them on Twitch.
        """
        # Twitch allows 200 characters.
        ask = {"is_user_input_required": True,
               "prompt": tr("I'll speak your language for a while! Write which one, e.g. English, Japanese or ja. "
                            "If I don't know it, you get your points back.")}
        rewards = self._own_rewards()
        if rewards:
            self.reward_id = rewards[0]["id"]
            # Rewards from before the text field get it once. After that, the streamer may turn it off.
            first = not self.engine.cfg["reward_asks"] and not rewards[0].get("is_user_input_required")
            self._change(is_enabled=True, **(ask if first else {}))
        else:
            reward = {"title": tr("Live translation"), "cost": 1000, "is_global_cooldown_enabled": True,
                      "global_cooldown_seconds": 600, **ask}
            answer = self.twitch.call("POST", REWARDS, {"broadcaster_id": self.twitch.channel["id"]}, reward)
            self.reward_id = answer["data"][0]["id"]
        self.engine.set("reward_asks", True)
        self.engine.set("reward_visible", True)

    def _hide(self):
        self._change(is_enabled=False)
        self.engine.set("reward_visible", False)

    def _change(self, **changes):
        self.twitch.call("PATCH", REWARDS, {"broadcaster_id": self.twitch.channel["id"], "id": self.reward_id}, changes)

    def _subscribe(self, session):
        self.twitch.call("POST", "/eventsub/subscriptions", body={
            "type": "channel.channel_points_custom_reward_redemption.add", "version": "1",
            "condition": {"broadcaster_user_id": self.twitch.channel["id"], "reward_id": self.reward_id},
            "transport": {"method": "websocket", "session_id": session}})

    def _settle(self, redemption_id, success):
        query = {"broadcaster_id": self.twitch.channel["id"], "reward_id": self.reward_id, "id": redemption_id}
        self.twitch.call("PATCH", REWARDS + "/redemptions", query, {"status": "FULFILLED" if success else "CANCELED"})

    # Redemptions

    async def _listen(self):
        """Waits for redemptions until the connection is lost."""
        socket = await open_events(EVENTS_URL)
        try:
            session = await self._welcome(socket)
            await asyncio.to_thread(self._subscribe, session["id"])
            self.connected = True
            log.info("Twitch: connected")
            # Twitch sends something regularly. Silence means that the connection is gone.
            timeout = session["keepalive_timeout_seconds"] + 5
            while True:
                message = json.loads(await asyncio.wait_for(socket.recv(), timeout))
                kind = message["metadata"]["message_type"]
                if kind == "notification":
                    self._on_redemption(message["payload"]["event"])
                elif kind == "session_reconnect":
                    # The new connection takes over the subscription.
                    old, socket = socket, await open_events(message["payload"]["session"]["reconnect_url"])
                    await self._welcome(socket)
                    await old.close()
                elif kind == "revocation":
                    raise SignedOut
        finally:
            await socket.close()

    async def _welcome(self, socket):
        return json.loads(await asyncio.wait_for(socket.recv(), WELCOME_SECONDS))["payload"]["session"]

    def _on_redemption(self, redemption):
        # Twitch may send the same one more than once.
        if redemption["id"] in self.seen:
            return
        self.seen.add(redemption["id"])
        task = asyncio.create_task(self._redeem(redemption))
        self.redemptions.add(task)
        task.add_done_callback(self.redemptions.discard)

    async def _redeem(self, redemption):
        """Translates, and gives the points back if that didn't work."""
        viewer = redemption["user_name"]
        try:
            success = await self._translate(viewer, redemption.get("user_input", "").strip())
        except TranslationError as e:
            self.last = tr("{viewer} got the points back: {reason}", viewer=viewer, reason=e)
            success = False
        try:
            await asyncio.to_thread(self._settle, redemption["id"], success)
        except (OSError, TwitchError) as e:
            log.info("Twitch: a redemption can't be settled: %s", e)

    async def _translate(self, viewer, wish):
        """Returns True after the translation.

        Raises:
            TranslationError: If it didn't work.
        """
        engine = self.engine
        # Without the text field, it's the language chosen in Pulsar.
        language = find_language(wish) if wish else engine.cfg["target"]
        if language is None:
            raise TranslationError(tr("There is no language called “{wish}”.", wish=wish[:30]))
        if engine.is_running():
            raise TranslationError(tr("Another translation was running."))
        engine.translate(language, engine.cfg["reward_seconds"])
        self.last = tr("{viewer} wished for {language}", viewer=viewer, language=engine.names[language])
        translator = engine.translator
        await asyncio.wait([translator.task])
        # Without the sound, there is no translator anymore.
        if engine.translator is not translator:
            raise TranslationError(engine.problem)
        if translator.error:
            raise TranslationError(translator.error)
        return True
