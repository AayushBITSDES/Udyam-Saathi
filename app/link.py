"""The socket a conversation talks through. Hall wifi drops: the phone comes back on a new socket with the token
from its hello and the count of messages it got, and the same conversation carries on. Messages the phone missed
are sent again; nothing is written anywhere, and a conversation nobody comes back to ends after RESUME_SECONDS.
Once the form acknowledges a fill, that message and every one before it are dropped, so an ID number is not kept
here after it has landed."""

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


# What became of a phone that came back: on the new socket; refused, as the conversation had ended; gone again
# at once; or starting afresh, which ends this conversation (only the phone has the token).
TAKEN, REFUSED, LOST, ENDED = "taken", "refused", "lost", "ended"
CLOSING: set[asyncio.Task] = set()  # Sockets being closed, held so their tasks run to the end.


class Resumed(Exception):
    """The phone came back on a new socket while the old one still looked open."""


class Link:
    def __init__(self, socket: WebSocket, hello: Callable[[], dict]):
        self.socket: WebSocket | None = socket
        self.hello = hello
        self.token = secrets.token_urlsafe(24) if resume_seconds() > 0 else None
        self.count = 0  # Messages sent so far; the phone counts the same ones it gets.
        self.kept: deque[tuple[int, str, int]] = deque()  # Number, text, size in bytes.
        self.kept_bytes = 0
        self.fills: dict[str, int] = {}  # Fill id to message number, until the phone acknowledges it.
        self.delivered = 0  # The phone has every message up to this number: it answered that one.
        self.offers: asyncio.Queue = asyncio.Queue()
        self.lent: asyncio.Event | None = None  # Set to give a socket back to the handler that accepted it.
        self.held = None  # A phone that came back while a message from the old socket was being handled.
        self.dropped_at: float | None = None  # When the server stopped writing to the phone's socket.
        self.stalled = asyncio.Event()  # Set then, to wake a handler waiting on that socket.
        self.closed = False
        self.waiting = False  # The phone is gone and may still come back.
        self.given_up = asyncio.Event()  # Set when its place goes to someone who is here.
        self.client: str | None = None  # Whose conversation it is, as far as the network tells (main.client_key).
        self.partner = None  # The partner whose token opened it (partners.Partner), if one did.
        self.left = False  # The phone came back only to start afresh.
        if self.token:
            LINKS[self.token] = self

    async def send(self, event: dict) -> None:
        """Numbered and kept, then sent if the phone is here. A dropped socket never fails the turn that sends.
        Nothing awaits between numbering a message and writing it, so the socket carries them in number order
        while sends still run side by side (a slow one never holds up the rest)."""
        self.count += 1
        if self.token:
            text = json.dumps(event, separators=(",", ":"), ensure_ascii=False)
            self.kept.append((self.count, text, len(text.encode())))
            self.kept_bytes += self.kept[-1][2]
            if event.get("type") == "portal_fill" and isinstance(fill := event.get("fill"), str):
                self.fills[fill] = self.count
            while self.kept_bytes > KEEP_BYTES and len(self.kept) > 1:
                self._drop_oldest()
        await self._put(event)

    def acknowledge(self, fill: object) -> None:
        """The phone answered this fill, so it has that message and, as a socket keeps order, every earlier one.
        None of them is ever sent again."""
        number = self.fills.get(fill) if isinstance(fill, str) else None
        if number is None:
            return
        self.delivered = max(self.delivered, number)
        while self.kept and self.kept[0][0] <= self.delivered:
            self._drop_oldest()

    def _drop_oldest(self) -> None:
        number, _, size = self.kept.popleft()
        self.kept_bytes -= size
        for fill in [fill for fill, at in self.fills.items() if at <= number]:
            del self.fills[fill]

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
            if self.socket is socket:  # Closed, so the phone notices and comes back for what it missed.
                self.socket = None
                self.dropped_at = asyncio.get_running_loop().time()
                self.stalled.set()
                self._let_go(socket)

    async def receive(self) -> dict:
        """The next message from the phone. Raises WebSocketDisconnect when the socket drops, and Resumed when the
        phone came back on a new one first (its old socket may look open for a long time after wifi drops)."""
        socket = self.socket
        if socket is None:
            raise WebSocketDisconnect(1006)
        incoming = asyncio.ensure_future(socket.receive_json())
        try:
            while True:
                left = None
                if self.socket is not socket:
                    # The server gave up writing to this socket after a stalled send, and its close goes out once
                    # the wifi clears. A message already on its way is still taken (later ones are lost), but only
                    # until the phone's time to come back is up: a socket to a phone that is gone may never report
                    # the drop.
                    left = (self.dropped_at or 0) + resume_seconds() - asyncio.get_running_loop().time()
                    if left <= 0 and self.held is None and not incoming.done():
                        raise WebSocketDisconnect(1006)
                if self.held is None and not incoming.done():
                    offer = asyncio.ensure_future(self.offers.get())
                    waits = {incoming, offer}
                    if left is None:  # Woken if a send stalls meanwhile, to start counting.
                        waits.add(asyncio.ensure_future(self.stalled.wait()))
                    try:
                        await asyncio.wait(waits, timeout=left, return_when=asyncio.FIRST_COMPLETED)
                    finally:
                        for waiting in waits - {incoming}:
                            if not waiting.done():
                                waiting.cancel()
                    if offer.done() and not offer.cancelled():
                        self.held = offer.result()
                    if self.held is None and not incoming.done():
                        continue  # A send stalled, or the time to come back ran out.
                dropped = incoming.done() and isinstance(incoming.exception(), WebSocketDisconnect)
                if dropped and self.held is None and self.socket is not socket:
                    raise WebSocketDisconnect(1006)  # Closed here after a stalled send: wait for the phone.
                if incoming.done() and (self.held is None or not dropped):
                    return incoming.result()  # A message that came first is handled first; the new socket waits.
                held, self.held = self.held, None
                outcome = await self._take(held)
                if outcome is TAKEN:
                    raise Resumed()
                if outcome is LOST:
                    raise WebSocketDisconnect(1006)
                if outcome is ENDED:
                    raise WebSocketDisconnect(1000)
                # Refused: this socket carries on.
        finally:
            if not incoming.done():
                incoming.cancel()
                with suppress(BaseException):
                    await incoming

    async def wait_back(self) -> bool:
        """After the socket dropped: True once the phone is back on a new one, False if it did not come back in
        RESUME_SECONDS (counted from the drop, however many tries fail in between)."""
        self._let_go(self.socket)
        self.socket = None
        now = asyncio.get_running_loop().time()
        self.dropped_at = self.dropped_at if self.dropped_at is not None else now
        deadline = self.dropped_at + resume_seconds()
        while self.token:
            if self.held is not None:
                offer, self.held = self.held, None
            else:
                left = deadline - asyncio.get_running_loop().time()
                if left <= 0:
                    return False
                offer = await self._next_offer(left)
                if offer is None:
                    return False
            outcome = await self._take(offer)
            if outcome is TAKEN:
                return True
            if outcome is ENDED:
                return False
        return False

    async def _next_offer(self, left: float):
        """A phone coming back within `left` seconds, or None: too late, or its place was given up."""
        if self.given_up.is_set():
            return None
        offer, given_up = asyncio.ensure_future(self.offers.get()), asyncio.ensure_future(self.given_up.wait())
        self.waiting = True
        try:
            await asyncio.wait({offer, given_up}, timeout=left, return_when=asyncio.FIRST_COMPLETED)
            return offer.result() if offer.done() else None
        finally:
            self.waiting = False
            offer.cancel()
            given_up.cancel()

    async def offer(self, socket: WebSocket, seen: int | None) -> bool:
        """From the new socket's handler. False: start a new conversation on it. True: it was used, and is done.
        seen None: the phone starts afresh, and this conversation ends."""
        if self.closed:
            return False
        answer = asyncio.get_running_loop().create_future()
        done = asyncio.Event()
        self.offers.put_nowait((socket, seen, answer, done))
        if not await answer:
            return False
        await done.wait()
        return True

    async def _take(self, offer) -> str:
        socket, seen, answer, done = offer
        first = self.kept[0][0] if self.kept else self.count + 1
        if self.closed:
            answer.set_result(False)
            return REFUSED
        if seen is not None and seen < self.delivered:
            # The phone answered a later message than this, so whoever holds the token is not that phone. It gets a
            # new conversation, and this one carries on untouched.
            answer.set_result(False)
            return REFUSED
        if seen is None or not first - 1 <= seen <= self.count:
            # Missed more than was kept (or a count that never was): the phone starts afresh, and nobody can
            # come back to this one, so it ends now rather than holding its place for RESUME_SECONDS. Its old
            # socket, if it still looks open, is closed: the phone has left it.
            old, self.socket = self.socket, None
            self._let_go(old)
            self.left = True
            answer.set_result(False)
            return ENDED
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
                for number, text, _ in list(self.kept):
                    if number > sent:
                        if number != sent + 1:  # Dropped from what is kept during this catch-up.
                            raise LookupError(number)
                        await asyncio.wait_for(socket.send_text(text), SEND_SECONDS)
                        sent = number
        except Exception:
            self._let_go(socket)  # That socket dropped too: the phone can come back once more.
            return LOST
        self.socket = socket  # Caught up, with no await since the last check: nothing slips past.
        self.dropped_at = None
        self.stalled.clear()
        return TAKEN

    def forget(self) -> None:
        """A Reset: what was sent before it is never sent again (a phone that missed the Reset starts afresh)."""
        self.kept.clear()
        self.kept_bytes = 0
        self.fills.clear()

    def _let_go(self, socket: WebSocket | None) -> None:
        """Stops using a socket: closes it if it may still be open, and frees the handler that lent it."""
        lent, self.lent = self.lent, None
        if socket is not None:
            task = asyncio.ensure_future(_close(socket))
            CLOSING.add(task)
            task.add_done_callback(CLOSING.discard)
        if lent is not None:
            lent.set()

    def finish(self) -> None:
        """The conversation ended: nobody can come back to it."""
        self.closed = True
        if self.token:
            LINKS.pop(self.token, None)
        waiting = [self.held] if self.held is not None else []
        self.held = None
        while not self.offers.empty():
            waiting.append(self.offers.get_nowait())
        for _, _, answer, _ in waiting:
            if not answer.done():
                answer.set_result(False)
        self._let_go(None)
        self.forget()


def give_up_oldest(client: str | None = None, partner: str | None = None) -> bool:
    """The server is full: end the conversation whose phone has been gone longest (only this client's or
    partner's, if given), so someone who is here gets its place. False when every conversation has its phone."""
    waiting = [link for link in LINKS.values() if link.waiting and not link.given_up.is_set()
               and (client is None or link.client == client)
               and (partner is None or (link.partner is not None and link.partner.name == partner))]
    if not waiting:
        return False
    min(waiting, key=lambda link: link.dropped_at or 0).given_up.set()
    return True


async def _close(socket: WebSocket) -> None:
    # Not cut short: on a congested socket the close waits behind what is already buffered, and goes out once the
    # wifi clears, so the phone notices and comes back. A socket that never clears is given up with the phone.
    with suppress(Exception):
        await asyncio.wait_for(socket.close(), resume_seconds() + SEND_SECONDS)
