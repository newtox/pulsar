"""Signing in to Twitch, and its web addresses."""
import json
import threading
import urllib.error
import urllib.parse
import urllib.request

from . import config
from .i18n import tr
from .updater import ssl_context

AUTH_URL = "https://id.twitch.tv/oauth2"
API_URL = "https://api.twitch.tv/helix"
SCOPE = "channel:manage:redemptions"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
TIMEOUT = 10


class TwitchError(Exception):
    """Twitch refuses something, and trying again wouldn't help. The message is shown as it is."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class SignedOut(TwitchError):
    """The login isn't valid anymore."""

    def __init__(self):
        super().__init__(tr("Twitch doesn't accept the login anymore. Please sign in again."))


def _send(method, url, headers=None, data=None):
    """Raises:
        TwitchError: If Twitch refuses it.
        OSError: If Twitch can't be reached right now.
    """
    request = urllib.request.Request(url, data, headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT, context=ssl_context()) as response:
            content = response.read()
    except urllib.error.HTTPError as e:
        if e.code >= 500 or e.code == 429:
            raise ConnectionError(f"Twitch: HTTP {e.code}") from e
        try:
            message = json.loads(e.read()).get("message")
        except ValueError:
            message = None
        raise TwitchError(message or f"HTTP {e.code}", e.code) from e
    return json.loads(content) if content else {}


class Twitch:
    """One signed-in channel. The methods wait for the answer, so they belong in a thread."""

    def __init__(self, client_id):
        self.client_id = client_id
        self.file = config.CONFIG_FILE.with_name("twitch.json")
        # Holds the tokens, and the "channel" with its ID and name.
        self.login = {}
        # Every refresh token works only once, so two threads must not use the same one.
        self.lock = threading.Lock()
        try:
            self.login = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError):
            pass

    @property
    def channel(self):
        return self.login.get("channel")

    def ask_for_login(self):
        """Gets a code for the streamer to confirm in the browser. This needs no client secret.

        Returns:
            Twitch's answer with device_code, user_code, verification_uri, interval and expires_in.
        """
        return self._authorize("/device", scopes=SCOPE)

    def finish_login(self, device_code):
        """Returns whether the streamer has confirmed the code.

        Raises:
            TwitchError: If the code has expired.
        """
        try:
            token = self._authorize("/token", scopes=SCOPE, device_code=device_code, grant_type=DEVICE_GRANT)
        except TwitchError as e:
            if str(e) == "authorization_pending":
                return False
            raise
        with self.lock:
            self.login = token
            user = self._call("GET", "/users")["data"][0]
            self._save({**token, "channel": {"id": user["id"], "name": user["display_name"]}})
        return True

    def forget(self):
        self.login = {}
        self.file.unlink(missing_ok=True)

    def call(self, method, path, query=None, body=None):
        """Raises:
            TwitchError: If Twitch refuses it.
            OSError: If Twitch can't be reached right now.
        """
        with self.lock:
            if not self.login:
                raise SignedOut
            try:
                return self._call(method, path, query, body)
            except TwitchError as e:
                if e.status != 401:
                    raise
            self._refresh()
            return self._call(method, path, query, body)

    def _call(self, method, path, query=None, body=None):
        headers = {"Client-Id": self.client_id, "Authorization": f"Bearer {self.login['access_token']}",
                   "Content-Type": "application/json"}
        url = API_URL + path + ("?" + urllib.parse.urlencode(query) if query else "")
        return _send(method, url, headers, json.dumps(body).encode() if body else None)

    def _refresh(self):
        try:
            token = self._authorize("/token", grant_type="refresh_token", refresh_token=self.login["refresh_token"])
        except TwitchError as e:
            raise SignedOut from e
        self._save({**self.login, **token})

    def _authorize(self, path, **fields):
        data = urllib.parse.urlencode({"client_id": self.client_id, **fields}).encode()
        return _send("POST", AUTH_URL + path, data=data)

    def _save(self, login):
        self.login = login
        config.write_private(self.file, json.dumps(login))
