"""A microphone button and spoken answers. Both use the browser; the app never receives sound."""

import streamlit as st

_HTML = """
<div class="row">
  <button id="mic" type="button">
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor"
      d="M12 15a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3Zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.9V22h2v-3.1A7 7 0 0 0 19 12Z"/></svg>
    <span id="label">Speak</span>
  </button>
  <button id="quiet" type="button" hidden>Stop reading</button>
  <span id="status" role="status" aria-live="polite"></span>
</div>
"""

_CSS = """
.row { display: flex; align-items: center; flex-wrap: wrap; gap: 0.75rem; min-height: 3rem;
  font-family: var(--st-font); color: var(--st-text-color); }
button { display: inline-flex; align-items: center; gap: 0.5rem; padding: 0.6rem 1.2rem; cursor: pointer;
  font: inherit; font-weight: 600; border-radius: 999px; border: 1px solid var(--st-primary-color);
  background: transparent; color: var(--st-text-color); }
button[hidden] { display: none; }
button:hover:not(:disabled) { background: var(--st-secondary-background-color); }
button:focus-visible { outline: 3px solid var(--st-primary-color); outline-offset: 2px; }
button:disabled { opacity: 0.6; cursor: not-allowed; }
#mic.on { background: #b3261e; border-color: #b3261e; color: #fff; animation: pulse 1.4s infinite; }
@keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(179, 38, 30, 0.5); }
  100% { box-shadow: 0 0 0 0.9rem rgba(179, 38, 30, 0); } }
@media (prefers-reduced-motion: reduce) { #mic.on { animation: none; } }
"""

_JS = """
const instances = new WeakMap()
const PROBLEMS = {
  "not-allowed": "The microphone is blocked. Allow it in the address bar of the browser.",
  "service-not-allowed": "This browser does not allow speech recognition here.",
  "no-speech": "Nothing was heard. Try again.",
  "audio-capture": "No microphone was found.",
  "network": "The speech service of the browser could not be reached.",
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component
  const find = (id) => parentElement.querySelector("#" + id)
  const mic = find("mic"), label = find("label"), status = find("status"), quiet = find("quiet")
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition
  const voice = window.speechSynthesis

  let state = instances.get(parentElement)
  if (!state) {
    // An answer from an earlier visit of the page is not read again.
    state = { turn: data.turn, listening: null, count: 0 }
    instances.set(parentElement, state)
  }

  const stopReading = () => { if (voice) voice.cancel(); quiet.hidden = true }
  const show = (listening) => {
    mic.classList.toggle("on", listening)
    mic.setAttribute("aria-pressed", String(listening))
    label.textContent = listening ? "Listening..." : "Speak"
  }

  if (!Recognition) {
    mic.disabled = true
    status.textContent = "This browser cannot recognise speech. Use Chrome, Edge or Safari, or write below."
  }

  mic.onclick = () => {
    if (state.listening) { state.listening.stop(); return }
    stopReading()
    const recognition = new Recognition()
    recognition.lang = (navigator.language || "").startsWith("en") ? navigator.language : "en-US"
    recognition.interimResults = true
    let heard = "", problem = ""
    recognition.onresult = (event) => {
      heard = Array.from(event.results, (result) => result[0].transcript).join(" ").trim()
      status.textContent = heard
    }
    recognition.onerror = (event) => { problem = PROBLEMS[event.error] || "Speech recognition failed." }
    recognition.onend = () => {
      state.listening = null
      show(false)
      if (heard && !problem) {
        state.count += 1
        setTriggerValue("heard", { text: heard, count: state.count })
      } else {
        status.textContent = problem || PROBLEMS["no-speech"]
      }
    }
    try {
      recognition.start()
      state.listening = recognition
      status.textContent = "Say a command, for example: surface of copper one one one."
      show(true)
    } catch (error) {
      status.textContent = PROBLEMS["service-not-allowed"]
    }
  }
  quiet.onclick = stopReading

  if (!data.aloud) stopReading()
  if (data.turn !== state.turn) {
    state.turn = data.turn
    if (data.aloud && data.say && voice) {
      voice.cancel()
      const speech = new SpeechSynthesisUtterance(data.say)
      speech.lang = "en-US"
      // Prefer a voice of this computer, which sends the text to no service.
      const voices = voice.getVoices().filter((v) => v.lang.replace("_", "-").startsWith("en"))
      const local = voices.find((v) => v.localService)
      if (local) speech.voice = local
      speech.onend = speech.onerror = () => { quiet.hidden = true }
      quiet.hidden = false
      voice.speak(speech)
    }
  }

  return () => {
    if (state.listening) { state.listening.onend = null; state.listening.abort() }
    if (voice) voice.cancel()
    instances.delete(parentElement)
  }
}
"""

_bar = st.components.v2.component("dft_voice_bar", html=_HTML, css=_CSS, js=_JS)

PRIVACY = (
    "The app receives only the recognised text, no sound. Chrome, Edge and Safari can send your voice to a "
    "service of Google, Microsoft or Apple to recognise it. Do not speak about unpublished work "
    "if that is a problem; writing does not use these services."
)


def bar(key: str, say: str, turn: int, aloud: bool, on_heard) -> None:
    """Show the microphone. `say` is read aloud when `turn` changes and `aloud` is on."""
    _bar(key=key, data={"say": say, "turn": turn, "aloud": aloud}, on_heard_change=on_heard)


def heard(key: str) -> str:
    """Return the text of the event; for use in `on_heard`."""
    event = st.session_state[key].heard
    return str(event["text"])[:300] if event else ""
