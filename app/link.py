"""The socket a conversation talks through. Hall wifi drops: the phone comes back on a new socket with the token
from its hello and the count of messages it got, and the same conversation carries on. Messages the phone missed
are sent again; nothing is written anywhere, and a conversation nobody comes back to ends after RESUME_SECONDS."""

import asyncio
import json
import os
import secrets
from collections import deque
from contextlib import suppress
from typing import Callable

from fastapi import WebSocket, WebSocketDisconnect

# Conversations a phone can come back to, by the token in their hello. In memory only.
LINKS: dict[str, "Link"] = {}
# Messages kept to send again, newest first to stay. A phone that missed more than this starts afresh.
KEEP_BYTES = 4_000_000
# A send that has not gone out by then is to a socket that is gone (wifi dropped, the server has not noticed).
SEND_SECONDS = 10.0


def resume_seconds() -> float:
    """RESUME_SECONDS (default 120): how long a conversation waits for its phone after the socket drops. 0: never."""
    try:
        return max(0.0, float(os.getenv("RESUME_SECONDS", "120") or 120))
    except ValueError:
        return 120.0


class Resumed(Exception):
    """The phone came back on a new socket while the old one still looked open."""


class Link:
    def __init__(self, socket: WebSocket, hello: Callable[[], dict]):
        self.socket: WebSocket | None = socket
        self.hello = hello
        self.token = secrets.token_urlsafe(24) if resume_seconds() > 0 else None
        self.count = 0  # Messages sent so far; the phone counts the same ones it gets.
        self.kept: deque[tuple[int, str]] = deque()
        self.kept_bytes = 0
        self.offers: asyncio.Queue = asyncio.Queue()
        self.lent: asyncio.Event | None = None  # Set to give a socket back to the handler that accepted it.
        self.closed = False
        if self.token:
            LINKS[self.token] = self

    async def send(self, event: dict) -> None:
        """Numbered and kept, then sent if the phone is here. A dropped socket never fails the turn that sends.
        Nothing awaits between numbering a message and writing it, so the socket carries them in number order
        while sends still run side by side (a slow one never holds up the rest)."""
        self.count += 1
        if self.token:
            text = json.dumps(event, separators=(",", ":"), ensure_ascii=False)
            self.kept.append((self.count, text))
            self.kept_bytes += len(text)
            while self.kept_bytes > KEEP_BYTES and len(self.kept) > 1:
                self.kept_bytes -= len(self.kept.popleft()[1])
        await self._put(event)

    async def send_bytes(self, data: bytes) -> None:
        """Portal frames: never kept, as the next frame replaces this one."""
        socket = self.socket
        if socket is not None:
            with suppress(Exception):
                await asyncio.wait_for(socket.send_bytes(data), SEND_SECONDS)

    async def _put(self, event: dict) -> None:
        socket = self.socket
        if socket is None:
            return
        try:
            await asyncio.wait_for(socket.send_json(event), SEND_SECONDS)
        except Exception:
            if self.socket is socket:
                self.socket = None

    async def receive(self) -> dict:
        """The next message from the phone. Raises WebSocketDisconnect when the socket drops, and Resumed when the
        phone came back on a new one first (its old socket may look open for a long time after wifi drops)."""
        socket = self.socket
        if socket is None:
            raise WebSocketDisconnect(1006)
        incoming = asyncio.ensure_future(socket.receive_json())
        try:
            while True:
                offer = asyncio.ensure_future(self.offers.get())
                try:
                    await asyncio.wait({incoming, offer}, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    if not offer.done():
                        offer.cancel()
                if not offer.cancelled() and offer.done():
                    if await self._take(offer.result()):
                        raise Resumed()
                    if not incoming.done():  # Refused: this socket carries on.
                        continue
                return incoming.result()
        finally:
            if not incoming.done():
                incoming.cancel()
                with suppress(BaseException):
                    await incoming

    async def wait_back(self) -> bool:
        """After the socket dropped: True once the phone is back on a new one, False if it did not come back."""
        self._let_go(self.socket)
        self.socket = None
        deadline = asyncio.get_running_loop().time() + resume_seconds()
        while self.token:
            left = deadline - asyncio.get_running_loop().time()
            if left <= 0:
                return False
            try:
                offer = await asyncio.wait_for(self.offers.get(), left)
            except TimeoutError:
                return False
            if await self._take(offer):
                return True
        return False

    async def offer(self, socket: WebSocket, seen: int) -> bool:
        """From the new socket's handler. False: start a new conversation on it. True: it was used, and is done."""
        if self.closed:
            return False
        answer = asyncio.get_running_loop().create_future()
        done = asyncio.Event()
        self.offers.put_nowait((socket, seen, answer, done))
        if not await answer:
            return False
        await done.wait()
        return True

    async def _take(self, offer) -> bool:
        socket, seen, answer, done = offer
        first = self.kept[0][0] if self.kept else self.count + 1
        if self.closed or not first - 1 <= seen <= self.count:
            answer.set_result(False)  # Missed more than was kept (or a count that never was): start afresh.
            return False
        old, self.socket = self.socket, None  # Messages sent from here on are kept, and go out below.
        self._let_go(old)
        self.lent = done
        answer.set_result(True)
        try:
            # Not counted: the phone keeps its count across a hello that says resumed.
            welcome = {**self.hello(), "resume": self.token, "resumed": True}
            await asyncio.wait_for(socket.send_json(welcome), SEND_SECONDS)
            sent = seen
            while sent < self.count:  # Messages sent during these awaits join the end.
                for number, text in list(self.kept):
                    if number > sent:
                        await asyncio.wait_for(socket.send_text(text), SEND_SECONDS)
                        sent = number
        except Exception:
            return True  # That socket dropped too: the receive loop sees it and waits again.
        self.socket = socket  # Caught up, with no await since the last check: nothing slips past.
        return True

    def _let_go(self, socket: WebSocket | None) -> None:
        """Stops using a socket: closes it if it may still be open, and frees the handler that lent it."""
        lent, self.lent = self.lent, None
        if socket is not None:
            asyncio.ensure_future(_close(socket))
        if lent is not None:
            lent.set()

    def finish(self) -> None:
        """The conversation ended: nobody can come back to it."""
        self.closed = True
        if self.token:
            LINKS.pop(self.token, None)
        while not self.offers.empty():
            _, _, answer, _ = self.offers.get_nowait()
            if not answer.done():
                answer.set_result(False)
        self._let_go(None)
        self.kept.clear()
        self.kept_bytes = 0


async def _close(socket: WebSocket) -> None:
    with suppress(Exception):
        await asyncio.wait_for(socket.close(), 1)
