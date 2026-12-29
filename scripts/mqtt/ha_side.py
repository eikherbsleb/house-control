"""Home Assistant and MQTT broker access for house_mqtt.py."""

from __future__ import annotations

import json
import queue
import time
import uuid
from datetime import datetime
from typing import Any, Callable, Container

import paho.mqtt.client as mqtt
import requests
from websockets.sync.client import connect as websocket_connect

APP = "core_mosquitto"  # the Mosquitto broker app (add-on)


class HAError(RuntimeError):
    """Home Assistant refused or failed a request."""


class LoginRejected(RuntimeError):
    """The broker did not accept the user name and password."""


class HomeAssistant:
    def __init__(self, url: str, token: str) -> None:
        self.url = url.rstrip("/")
        self.token = token

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        response = requests.request(
            method, self.url + path, timeout=60,
            headers={"Authorization": f"Bearer {self.token}"}, **kwargs,
        )
        if method == "GET" and response.status_code == 404:
            return None
        if not response.ok:
            raise HAError(f"{method} {path}: {response.status_code} {response.text[:300]}")
        return response.json()

    def ws(self, command: dict[str, Any], timeout: float = 60) -> Any:
        url = "ws" + self.url.removeprefix("http") + "/api/websocket"
        with websocket_connect(url, max_size=None, open_timeout=10) as socket:
            socket.recv(timeout=10)
            socket.send(json.dumps({"type": "auth", "access_token": self.token}))
            if json.loads(socket.recv(timeout=10))["type"] != "auth_ok":
                raise HAError("Home Assistant rejected the access token.")
            socket.send(json.dumps({"id": 1, **command}))
            reply = json.loads(socket.recv(timeout=timeout))
        if not reply.get("success"):
            raise HAError(reply.get("error", {}).get("message", "The request failed."))
        return reply.get("result")

    def is_admin(self) -> bool:
        return bool(self.ws({"type": "auth/current_user"})["is_admin"])

    def states(self) -> list[dict[str, Any]]:
        return self.request("GET", "/api/states")

    # Broker app

    def supervisor(self, endpoint: str, method: str = "get",
                   data: dict[str, Any] | None = None, timeout: int = 60) -> Any:
        command = {"type": "supervisor/api", "endpoint": endpoint,
                   "method": method, "timeout": timeout}
        if data is not None:
            command["data"] = data
        return self.ws(command, timeout + 30)

    def broker_app(self) -> dict[str, Any] | None:
        """Return the app's details, or None if it is not installed."""
        try:
            info = self.supervisor(f"/addons/{APP}/info")
        except HAError as exc:
            if "not installed" in str(exc).lower():
                return None
            raise
        if not info or info.get("installed") is False or "state" not in info:
            return None
        return info

    def install_broker(self) -> None:
        self.supervisor(f"/store/addons/{APP}/install", "post", timeout=900)

    def update_broker(self) -> None:
        self.supervisor(f"/store/addons/{APP}/update", "post", timeout=900)

    def start_broker(self) -> None:
        self.supervisor(f"/addons/{APP}/start", "post", timeout=180)

    def restart_broker(self) -> None:
        self.supervisor(f"/addons/{APP}/restart", "post", timeout=180)

    def set_broker_login(self, username: str, password: str) -> None:
        info = self.broker_app()
        if info is None:
            raise HAError("The broker app is not installed.")
        options = dict(info["options"])
        others = [login for login in options.get("logins", [])
                  if login.get("username") != username]
        options["logins"] = others + [{"username": username, "password": password}]
        self.supervisor(f"/addons/{APP}/options", "post", {"options": options})

    # MQTT integration

    def mqtt_entries(self) -> list[dict[str, Any]]:
        return self.request("GET", "/api/config/config_entries/entry",
                            params={"domain": "mqtt"})

    def add_mqtt_integration(self) -> None:
        """Walk through the integration's setup dialog."""
        flows = "/api/config/config_entries/flow"
        offered = [flow for flow in self.ws({"type": "config_entries/flow/progress"})
                   if flow["handler"] == "mqtt" and flow["context"].get("source") == "hassio"]
        if offered:
            step = self.request("GET", f"{flows}/{offered[0]['flow_id']}")
        else:
            step = self.request("POST", flows, json={"handler": "mqtt"})
        for _ in range(60):
            kind = step.get("type")
            if kind == "create_entry":
                return
            if kind == "menu":
                options = step["menu_options"]
                choice = next((o for o in ("addon", "hassio_network") if o in options), None)
                if choice is None:
                    break
                step = self.request("POST", f"{flows}/{step['flow_id']}",
                                    json={"next_step_id": choice})
            elif kind == "form" and step.get("step_id") == "hassio_confirm" \
                    and not step.get("errors"):
                step = self.request("POST", f"{flows}/{step['flow_id']}", json={})
            elif kind in ("progress", "progress_done"):
                time.sleep(3)
                step = self.request("GET", f"{flows}/{step['flow_id']}")
            else:
                break
        reason = step.get("reason") or step.get("step_id") or step.get("type")
        raise HAError(f"Setup stopped at '{reason}'. Add MQTT in the HA web interface.")

    # Automations

    def automation(self, key: str) -> dict[str, Any] | None:
        return self.request("GET", f"/api/config/automation/config/{key}")

    def save_automation(self, key: str, body: dict[str, Any]) -> None:
        self.request("POST", f"/api/config/automation/config/{key}", json=body)

    def delete_automation(self, key: str) -> None:
        self.request("DELETE", f"/api/config/automation/config/{key}")


def create_token(url: str, username: str, password: str,
                 ask_code: Callable[[], str]) -> str:
    """Log in once and create a long-lived access token."""
    url = url.rstrip("/")
    client_id = url + "/"

    def post(path: str, **kwargs: Any) -> requests.Response:
        response = requests.post(url + path, timeout=30, **kwargs)
        if not response.ok:
            raise HAError(f"Login failed: {response.status_code} {response.text[:200]}")
        return response

    flow = post("/auth/login_flow", json={
        "client_id": client_id, "handler": ["homeassistant", None],
        "redirect_uri": client_id,
    }).json()
    path = f"/auth/login_flow/{flow['flow_id']}"
    result = post(path, json={"client_id": client_id, "username": username,
                              "password": password}).json()
    if result.get("step_id") == "mfa":
        result = post(path, json={"client_id": client_id, "code": ask_code()}).json()
    if result.get("type") != "create_entry":
        raise HAError("Home Assistant did not accept the login.")

    tokens = post("/auth/token", data={
        "grant_type": "authorization_code", "code": result["result"],
        "client_id": client_id,
    }).json()
    try:
        return HomeAssistant(url, tokens["access_token"]).ws({
            "type": "auth/long_lived_access_token",
            "client_name": f"house_mqtt {datetime.now():%Y-%m-%d %H:%M:%S}",
            "lifespan": 3650,
        })
    finally:
        post("/auth/revoke", data={"token": tokens["refresh_token"]})


class Broker:
    """A connection to the MQTT broker that queues what it receives."""

    def __init__(self, host: str, port: int, username: str, password: str) -> None:
        self.messages: queue.Queue[tuple[str, str, float]] = queue.Queue()
        connected: queue.Queue[Any] = queue.Queue()
        self._subscribed: queue.Queue[int] = queue.Queue()
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"house_mqtt-{uuid.uuid4().hex[:8]}",
        )
        self.client.username_pw_set(username, password)
        self.client.on_connect = lambda c, u, flags, reason, p: connected.put(reason)
        self.client.on_subscribe = lambda c, u, mid, reasons, p: self._subscribed.put(mid)
        self.client.on_message = lambda c, u, message: self.messages.put((
            message.topic, message.payload.decode("utf-8", "replace"), time.perf_counter()))
        self.client.connect(host, port, keepalive=30)
        self.client.loop_start()
        try:
            reason = connected.get(timeout=10)
        except queue.Empty:
            self.close()
            raise OSError("The broker did not answer.") from None
        if reason.is_failure:
            self.close()
            raise LoginRejected(str(reason))

    def __enter__(self) -> Broker:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self.client.disconnect()
        self.client.loop_stop()

    def subscribe(self, *topics: str) -> None:
        self.client.subscribe([(topic, 1) for topic in topics])
        try:
            self._subscribed.get(timeout=10)
        except queue.Empty:
            raise OSError("The broker did not confirm the subscription.") from None

    def publish(self, topic: str, payload: str = "", retain: bool = False) -> None:
        self.client.publish(topic, payload, qos=1, retain=retain).wait_for_publish(10)

    def drain(self) -> None:
        while not self.messages.empty():
            self.messages.get_nowait()

    def wait(self, topic: str | Container[str], payload: str | None = None,
             timeout: float = 5) -> tuple[str, float, str] | None:
        """Wait for one topic, or any of several.

        Return (payload, arrival time, topic) of the next match, or None.
        """
        topics = {topic} if isinstance(topic, str) else topic
        end = time.monotonic() + timeout
        while (left := end - time.monotonic()) > 0:
            try:
                received, value, when = self.messages.get(timeout=left)
            except queue.Empty:
                break
            if received in topics and payload in (None, value):
                return value, when, received
        return None

    def collect(self, seconds: float) -> dict[str, str]:
        """Return the latest payload of every topic received within the time."""
        time.sleep(seconds)
        latest = {}
        while not self.messages.empty():
            topic, payload, _ = self.messages.get_nowait()
            latest[topic] = payload
        return latest
