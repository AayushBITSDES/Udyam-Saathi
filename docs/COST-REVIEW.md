# Cost review: architecture, running costs and savings

Reviewed on 6 Dec 2026 against `main` at `91a344d`. Prices are pay-as-you-go list prices checked the same day (sources at the end). INR per USD is taken as ₹88.

## Summary

- **A full live registration costs about ₹16.5 in provider fees** (OpenAI GPT-6 Luna for the conversation, Sarvam for speech and photos). With only a Sarvam key (GLM 5.3 Flash) it is about ₹19.
- **The server is the small part:** about ₹2,060 a month for the reference `t3a.medium` setup. Past roughly 150 registrations a month, provider fees are most of the bill.
- **Text-to-speech (₹7.2) and hands-free speech-to-text (₹5.9) are 80% of each session.** The model is ₹2.4, but only while prompt caching works. Without caching it is ₹8.2.
- **Three leaks:** a tab left open in hands-free mode streams the mic to Sarvam at about ₹29 an hour with no limit; turning the speaker off in the app still pays for every reply's audio; every page load makes a paid model call (warm-up) even if the visitor only watches the Demo.
- **The recommended changes cut a session to about ₹12.6 (−24%), close the leaks, and keep all four hard rules as they are.** None of them changes what reaches the model, what reaches the portal, who presses Submit, or what is stored.

| Change | Saves per session | Effort | Touches hard rules? |
| --- | --- | --- | --- |
| 1. Send hands-free audio only around speech, and pause after idle | ~₹3.9, and stops the idle-tab leak | Medium | No (sends less audio to Sarvam) |
| 2. Speaker off means no TTS | up to ₹7.2 for owners who mute | Small | No |
| 3. `prompt_cache_key` per session, and log cached-token counts | protects ~₹5.7 of caching | Small | No |
| 4. Warm the prompt once per process, not per connection | 1 model call per page load | Small | No |
| 5. Spend caps: live minutes, connections per IP, require `ACCESS_CODE` with keys | worst case, not average | Small | No |
| 6. Graviton `t4g.small` or a savings plan | ~₹850 a month | Small | No |

## 1. The architecture, from a cost point of view

```
Phone browser (plain JS)
   |  one WebSocket /ws per visit: JSON, PCM mic frames (hands-free), TTS clips, JPEG frames (browser mode)
FastAPI, one process, one in-memory Session per socket, no database
   |-- every turn: 1 to 12 Responses API rounds ----> OpenAI or Sarvam Token Factory   (billed per token)
   |-- hands-free: mic relayed for as long as on ---> Sarvam realtime STT              (billed per minute)
   |-- press-to-talk: one clip per message --------> Sarvam STT                        (billed per minute)
   |-- every reply sentence -----------------------> Sarvam Bulbul TTS                 (billed per character)
   |-- each document photo ------------------------> Sarvam Document AI Parse         (billed per page)
   '-- PORTAL_MODE=browser: one Chromium page per session (RAM, CPU, frames)
```

What is already right for cost, and should stay:

- **Stateless and single-container.** No database, cache or sticky sessions, so there is nothing to pay for besides one VM.
- **Iframe portal by default.** Browser mode needs about 4x the RAM per session and a larger instance; it stays opt-in.
- **Reply audio as Ogg Opus at 32 kbps** where the browser plays it: about a quarter of the MP3 bandwidth.
- **Bulbul v4 Flash (₹2.00 per 1,000 characters) instead of v3 (₹3.00).** Only Malayalam falls back to v3, because v4 has no Malayalam voice yet.
- **Document AI Parse (₹0.50 a page), not Extraction (₹1.00).** The fields are pulled out locally.
- **Short replies are already in the prompt** ("usually one or two sentences"), and read-back cards show values on screen instead of having them read aloud.
- **`MAX_TURNS` and `MAX_CONNECTIONS`** cap one socket's turns and the server's sockets.

## 2. What one session costs

### What one request carries

Measured from the code with the `o200k_base` tokenizer:

| Part of every model round | Tokens |
| --- | --- |
| Instructions (`basics` + `prompts/system.md` + `skills/udyam.md` + voice note) | 7,010 |
| 11 tool schemas | 1,992 |
| Turn state (empty form → full form) | 59 → ~400 |
| History (owner and assistant text of earlier turns) | 0 → ~3,000 |
| This turn's tool calls and results (replayed each round) | ~300 |

So every round sends about **9,000 fixed tokens** plus the conversation so far. Each round of a turn resends all of it (`agent.py` `_run`), and the turn ends when the model answers in text.

### Assumptions for one full live registration

- 40 model turns: owner messages, taps, secure entries, card confirmations, photos and the two portal events. The scripted Demo has about 30. Real owners ask questions and correct things.
- 1.9 rounds per turn (a tool round, then the reply), so **76 model calls and about 0.85 M input tokens**.
- 85% of input tokens served from the provider's prompt cache. Every round shares the fixed prefix, and each turn extends the last one's history.
- Output: about 200 tokens a round on Luna (low reasoning, tool arguments, a short reply), about 400 on GLM, DeepSeek or Sarvam 105B (more reasoning tokens).
- Hands-free on (the default with a Sarvam key) for about 12 minutes of streamed audio. Streaming pauses while the portal is in front, the secure box is open or the tab is hidden. The owner speaks for about 3 of those minutes.
- 40 spoken replies of about 90 characters: 3,600 characters.
- Two document photos.

### Per session

| Item | Rate | Use | Cost |
| --- | --- | --- | --- |
| Model, GPT-6 Luna | $0.10 / $0.01 cached / $0.50 per M | 0.85 M in, 15 k out | **₹2.4** (₹8.2 with no cache hits) |
| Hands-free STT | ₹0.49 per minute | 12 min | **₹5.9** |
| TTS, Bulbul v4 Flash | ₹2.00 per 1,000 chars | 3,600 chars | **₹7.2** (₹10.8 in Malayalam on v3) |
| Document AI Parse | ₹0.50 per page | 2 pages | **₹1.0** |
| **Total, OpenAI + Sarvam** | | | **₹16.5** |
| **Total, Sarvam only (GLM 5.3 Flash)** | | | **₹19.0** |

The same session on each conversation model (speech and photos unchanged):

| Model | Input / cached / output per M | With 85% cache | With no cache |
| --- | --- | --- | --- |
| OpenAI GPT-6 Luna | ₹8.80 / ₹0.88 / ₹44 | ₹2.4 | ₹8.2 |
| Sarvam 105B (introductory price) | ₹10 / ₹0.25 / ₹25 | ₹2.2 | ₹9.3 |
| GLM 5.3 Flash (the Token Factory default here) | ₹13.5 / ₹2.5 / ₹45 | ₹4.9 | ₹12.9 |
| DeepSeek V4.1 Flash 1017 | ₹25 / ₹0.5 / ₹105 | ₹6.8 | ₹24.5 |

Press-to-talk instead of hands-free sends only the owner's clips (about 3 minutes, ₹1.5). The Demo costs nothing: it is scripted and uses the browser's own voice.

### Fixed monthly costs

| Item (ap-south-1, on demand) | Monthly |
| --- | --- |
| `t3a.medium`, 2 vCPU, 4 GB ($0.0246 an hour) | $18.0 |
| 20 GB gp3 disk | $1.8 |
| Public IPv4 address, for outbound calls ($0.005 an hour) | $3.7 |
| Cloudflare Tunnel for HTTPS | $0 |
| Data out: ~2 MB of reply audio a session | within the free 100 GB |
| **Iframe mode** | **~$23.4 ≈ ₹2,060** |
| **Browser mode** (`t3a.large`, and at most 4 portal pages per server) | **~$41.4 ≈ ₹3,640** |

GitHub Actions is free for a public repository, so CI costs nothing.

### By volume (OpenAI + Sarvam, iframe mode)

| Registrations a month | Provider fees | Server | Total | Per registration |
| --- | --- | --- | --- | --- |
| 100 | ₹1,650 | ₹2,060 | ₹3,710 | ₹37 |
| 1,000 | ₹16,500 | ₹2,060 | ₹18,560 | ₹18.6 |
| 10,000 | ₹1,65,000 | ₹2,060 | ₹1,67,060 | ₹16.7 |

One server holds 50 sockets (`MAX_CONNECTIONS`). 10,000 registrations of about 15 minutes each average 3 to 4 open sessions at a time, so one instance still covers the peak.

## 3. Leaks found in the code

1. **Hands-free streams the mic with no end.** `web/live.js` sends every 100 ms frame while the chat is in front and visible, whether or not anyone is talking, and keeps going while the assistant thinks and speaks. Nothing on the server limits it: `MAX_TURNS` counts messages, and `live_audio` is not a message turn. A phone left on the chat screen bills about **₹29.40 an hour** until the tab closes. Of the ~12 minutes streamed in a normal session, only about 3 are speech.
2. **Speaker off still pays for TTS.** The speaker button in `web/screens.js` (`toggleAudio`) only stops playback in the browser. The server never hears of it, so `Voice.speak` stays on and every sentence is still sent to Bulbul, encoded and sent down the socket to be thrown away.
3. **Every connection makes a model call.** `serve()` in `app/main.py` runs `agent.warm()` on each new socket: a full 9,000-token request. That includes Demo-only visitors, every reconnect, and anyone who finds `/ws` when `ACCESS_CODE` is unset. The prefix is identical for everyone, so one warm call per few minutes per process is enough.
4. **Prompt caching is left to chance.** Requests carry no `prompt_cache_key`, and the app never logs whether caching worked. OpenAI routes a request to a cache by its first few hundred tokens, which are the same for every session. Under load, requests for one prefix spill to other machines, and the history part of each session (which differs per session) misses more often. At 0% hits a session's model cost goes from ₹2.4 to ₹8.2.
5. **Spend has no ceiling per visitor.** `MAX_TURNS` resets on reconnect, there is no per-IP limit, and with keys set but no `ACCESS_CODE` the server only logs a warning at startup.

## 4. Recommendations

Ranked by saving per effort. Each one keeps the hard rules in `SPEC.md` exactly as they are.

### 4.1 Send hands-free audio only around speech, and pause after idle

**Saves about ₹3.9 a session (two thirds of hands-free STT), and turns the idle-tab leak into a fixed few rupees.**

- In `web/pcm-worklet.js` or `web/live.js`, add a simple energy gate. The worklet already reports `level` for the mic ring.
- Keep the last ~400 ms of frames in a ring buffer. When the level crosses the threshold, send the buffer and then live frames, so the first syllable is not clipped.
- After the level drops, keep sending for at least `LIVE_SILENCE_MS` + 300 ms (1.5 s by default), so Sarvam's own VAD still sees the silence it needs to end the turn and emit `transcript.final`. Sarvam stays the judge of turn ends; the gate only skips long silences.
- While gated, send a `ping` every 20 s. The server already does this for the secure box (`Listener.audio`, `PING_EVERY`); move that into the gated path too.
- Barge-in still works: the owner's voice crosses the gate while a reply plays, and echo cancellation is already on.
- Idle pause: after 2 to 3 minutes with no speech, stop live mode, show "Paused, tap the mic to talk", and close the Sarvam socket. That bounds a forgotten tab even if Sarvam bills by connection time rather than by audio.
- Add a server cap too (for example 30 minutes of live audio per connection), counted in `Listener.audio`, for clients that do not gate.

Hard rules: unaffected. Less audio goes to a third party, which also helps privacy.

**Check before relying on the number:** Sarvam's pricing page does not say whether realtime STT is billed per minute of audio received or per minute of open socket. Compare the dashboard usage for one gated session with its wall-clock time. If it is billed by socket time, the idle pause (which closes the socket) is the part that saves money.

### 4.2 Speaker off means no TTS

**Saves the whole ₹7.2 for owners who mute, and the bandwidth of every clip.**

- When the owner turns the speaker off or on, send `{"type": "audio_pref", "on": bool}`. Also send it with `set_lang` on connect, so a reconnect keeps the choice.
- Store it on the `Session` and use it in `Voice.__init__`: `self.speak = live and sarvam is not None and session.speaker_on`.
- With speech off, `Reply.finish` already sends `assistant` without `audio: "stream"`, so the browser has nothing to play. "Listen again" already falls back to `speechSynthesis`.
- Add the message to `SPEC.md` and a test that a muted session makes no TTS calls.

Hard rules: unaffected.

### 4.3 Make prompt caching dependable, and measure it

**Protects about ₹5.7 a session that today depends on the provider's routing.**

- In `Agent._request`, when the provider is `openai`, pass `prompt_cache_key=<a random id per Session>`. Use a random value, never anything about the owner. Requests with the same key and prefix go to the same cache. Leave it off for Token Factory until its docs say it is accepted.
- When `DEBUG_TIMING=1`, log `usage.input_tokens`, `usage.input_tokens_details.cached_tokens` and `usage.output_tokens` per round next to the existing timing line. These are counts, so they fit the "event names and timings, never text or values" logging rule.
- Keep the message order as it is: the fixed instructions and tools first, then append-only history, then the turn state and the new message. That is what makes the history part cacheable from one turn to the next. Do not move the turn state into `instructions`, because that would break the shared prefix on every turn.

Hard rules: unaffected. The cache key is random per session.

### 4.4 Warm once per process, not per connection

**Saves one 9,000-token call per page load and reconnect, and stops anonymous sockets from causing paid calls.**

- Keep a module-level timestamp in `agent.py`. `warm()` returns at once if the last warm call was under 4 minutes ago (inside OpenAI's usual cache lifetime). Optionally skip it when the socket's first message is `demo`.
- First-reply latency for real conversations stays the same, because the shared prefix stays warm while people are using the app.

Hard rules: unaffected (the warm call carries no session data today, and still does not).

### 4.5 Put a ceiling on spend per visitor

- Refuse to start with a model or Sarvam key but no `ACCESS_CODE` unless `ALLOW_OPEN=1` is set. Today it only logs a warning.
- Count `MAX_TURNS` per client IP over an hour (in memory, like everything else), so reconnecting does not reset it.
- Limit new sockets per IP per minute. Cloudflare rate limiting in front does the same without code.
- Use the live-audio cap from 4.1.

These protect against a bad month rather than lowering the average.

### 4.6 Smaller or committed compute

- **Iframe mode fits on a `t4g.small`** (Graviton, 2 vCPU, 2 GB, about $0.011 an hour, half the `t4g.medium` rate). The process uses about 130 MB, and the work is waiting on provider calls. `python:3.12-slim` and every wheel in `requirements.txt` (uvloop, httptools, pydantic-core) are published for arm64. That is about ₹1,200 a month instead of ₹2,060. Build the image with `docker buildx --platform linux/arm64`.
- **Or keep `t3a.medium` and buy a 1-year Compute Savings Plan** (roughly a third off).
- **For a small or bursty pilot**, a scale-to-zero container (Cloud Run in `asia-south1`, which supports WebSockets up to 60 minutes) bills only while sessions are open. Set `MAX_CONNECTIONS` to the container's concurrency, and keep the request timeout at the maximum.
- **Keep browser mode for `PORTAL_TARGET=official` only.** It needs the larger instance and caps each server at 4 portal pages, and the iframe gives the same practice portal.

### 4.7 Smaller savings worth taking

- **Fewer wasted TTS calls on barge-in.** `TTS_PARALLEL = 3` synthesises up to three sentences ahead. When the owner talks over a reply, calls already sent are billed. Two ahead keeps the voice gapless for one- and two-sentence replies.
- **Measure reply length.** Log the character count of each spoken reply under `DEBUG_TIMING` (a count, not text). If replies run well past 90 characters, tighten the prompt's "one or two sentences" with an example. Every 10 characters saved is about ₹0.8 a session.
- **Choose the Sarvam-only model by measurement.** If you want one vendor, Sarvam 105B costs less than half of GLM 5.3 Flash per session (₹2.2 against ₹4.9), but its price is introductory and ends at the end of 2026. Switch only after it passes the same live checks as GLM (one card per step, secure values never asked in chat, `confirm_fields` only on a plain yes), because tool-calling mistakes cost more than tokens.

## 5. Redesigns considered

| Option | Verdict | Why |
| --- | --- | --- |
| **A. Keep one stateless container and apply section 4** | **Recommended** | The architecture is already lean. The money is in provider calls, and section 4 cuts those without changing behaviour. |
| B. Scale-to-zero container (Cloud Run, Fargate) | Good for a low-traffic pilot | No database or sticky sessions are needed, so it moves as is. Idle months cost close to nothing. At steady traffic a small VM is cheaper. |
| C. Browser connects to Sarvam STT directly with a short-lived token | Rejected | It does not lower the Sarvam bill. The server would also lose its check that no audio goes out while the secure box is open (`Listener.audio`), which protects the Aadhaar, PAN and bank account rule. |
| D. Browser Web Speech API for speech-to-text | Rejected | It is free, but weak in most of the 10 languages, missing on some browsers, and sends audio to the browser vendor with no secure-box gate. |
| E. Skip the model for taps and card confirmations, with scripted next questions | Rejected | It would cut about a third of model calls (about ₹0.8), but `AGENTS.md` makes wording and order the model's call. The saving is too small for a design change. |
| F. Trim the prompt and skill file | Not for cost | With caching, the 9,000 fixed tokens cost about ₹0.6 a session on Luna. Cutting domain knowledge risks wrong fields. Make sure caching works instead (4.3). |
| G. Drop the second round after tool calls | Rejected | The model has to see refusals such as `refused: ...` to recover. Skipping that round would let a refused fill go unnoticed. |

## 6. Expected result

| Per session | Today | After 4.1 to 4.4 |
| --- | --- | --- |
| Model (Luna, caching working) | ₹2.4 | ₹2.4 (and it stays there under load) |
| Hands-free STT | ₹5.9 | ₹2.0 |
| TTS | ₹7.2 | ₹7.2, or ₹0 when muted |
| Photos | ₹1.0 | ₹1.0 |
| **Total** | **₹16.5** | **₹12.6 (−24%)** |
| A tab left open overnight (10 h) | ~₹294 | a few rupees, then paused |
| Server, iframe mode | ₹2,060 a month | ~₹1,200 a month on `t4g.small` |

At 1,000 registrations a month that is about ₹18,560 today and about ₹13,800 after.

## 7. Measure before and after

The figures above are estimates from the code and list prices. Before changing anything, run three real sessions with `DEBUG_TIMING=1` and record:

1. Model rounds per session, and input, cached and output tokens per round (after 4.3 adds the counts).
2. Minutes of live audio sent (count frames in `Listener.audio`) against Sarvam's dashboard minutes for the same sessions. This settles how realtime STT is billed.
3. Spoken characters per session, against Sarvam's TTS usage.

Then repeat after each change. If a number comes out far from the table in section 2, recompute the savings before going on.

## Sources

Prices checked 6 Dec 2026. Confirm on the providers' own pages before budgeting.

- Sarvam API pricing (STT, TTS, Document AI, LLM): https://www.sarvam.ai/api-pricing
- GPT-6 Luna pricing (secondary sources; OpenAI's own page was not checked): https://pricepertoken.com/pricing-page/model/openai-gpt-6-luna, https://reflektlab.ai/blog/openai-api-pricing/
- Sarvam Token Factory launch and introductory pricing: https://www.sarvam.ai/blogs/sarvam-token-factory, https://www.marktechpost.com/2026/11/17/sarvam-token-factory-india-inference-platform/
- EC2 in ap-south-1: https://www.doit.com/compute/spot/ap-south-1/t3a.medium, https://www.devzero.io/instances/aws/t4g.medium
