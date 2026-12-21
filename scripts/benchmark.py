"""
benchmark.py — Measure Optimus on your own PC.

    python scripts/benchmark.py            # everything except the microphone test
    python scripts/benchmark.py --mic      # also say "Hey Optimus" into the mic

Run it from the project folder with your venv active and Ollama running.
Nothing here changes your system: it only reads system stats, takes a
screenshot in memory, asks Ollama a few short questions, and (with --mic)
records 4 seconds of audio. Results are printed and saved to
benchmark_results.json (git-ignored).

Each section is skipped, with the reason, if its part isn't installed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import platform
import statistics
import sys
import time
import timeit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
logging.disable(logging.CRITICAL)

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

OLLAMA_URL = os.getenv("OLLAMA_API_URL", "http://127.0.0.1:11434").rstrip("/")
TEXT_MODEL = os.getenv("OLLAMA_TEXT_MODEL", "qwen2.5-coder:7b")

results: dict = {"machine": {}, "results": {}}


def record(key: str, value, unit: str, how: str) -> None:
    results["results"][key] = {"value": value, "unit": unit, "how": how}
    print(f"  {key:<38} {value:>10} {unit:<8} ({how})")


def skip(section: str, reason: str) -> None:
    results["results"][f"{section} (skipped)"] = reason
    print(f"  skipped {section}: {reason}")


def heading(title: str) -> None:
    print(f"\n== {title} ==")


def machine_info() -> None:
    info = {"os": platform.platform(), "python": platform.python_version(), "cpu": platform.processor()}
    try:
        import psutil
        info["cores"] = psutil.cpu_count(logical=True)
        info["ram_gb"] = round(psutil.virtual_memory().total / 1024**3, 1)
    except ImportError:
        pass
    results["machine"] = info
    print("Machine:", ", ".join(f"{k}={v}" for k, v in info.items()))


def bench_routing() -> float:
    heading("Fast router (skips the LLM for simple commands)")
    from backend.core.routing import classify_task, get_semantic_route
    msgs = ["open notepad", "how do I start a python project", "mute", "research electric cars", "what is the weather"]
    n = 100_000
    route_us = timeit.timeit(lambda: [get_semantic_route(m) for m in msgs], number=n // len(msgs)) / n * 1e6
    cls_us = timeit.timeit(lambda: [classify_task(m) for m in msgs], number=n // len(msgs)) / n * 1e6
    record("fast router decision", round(route_us, 2), "us", f"average of {n:,} messages")
    record("task classifier decision", round(cls_us, 2), "us", f"average of {n:,} messages")
    return route_us


def bench_plugins() -> dict:
    heading("Plugins")
    from backend.core.plugin_manager import plugin_manager
    t0 = time.perf_counter()
    plugin_manager.load_plugins()
    ms = (time.perf_counter() - t0) * 1000
    record("plugins loaded", len(plugin_manager.plugins), "plugins", "discovered at startup")
    record("plugin discovery time", round(ms), "ms", "import and register all plugins")

    timings = {}
    for name, args in (("system_vitals", {}), ("screenshot", {})):
        if name not in plugin_manager.plugins:
            skip(name, "plugin did not load")
            continue
        runs = []
        for _ in range(5):
            t0 = time.perf_counter()
            asyncio.run(plugin_manager.execute_async(name, {"command": "", **args}))
            runs.append((time.perf_counter() - t0) * 1000)
        timings[name] = statistics.median(runs)
        note = "median of 5 runs, includes a 0.3 s CPU sample" if name == "system_vitals" else "median of 5 runs, no LLM"
        record(f"{name} plugin run", round(timings[name]), "ms", note)
    return timings


def bench_ollama() -> dict:
    heading(f"Local LLM through Ollama ({TEXT_MODEL})")
    try:
        import httpx
    except ImportError:
        skip("ollama", "httpx not installed")
        return {}
    prompts = [
        "In one sentence, what is a CPU?",
        "Name three uses of Python, briefly.",
        "What does RAM stand for? One line.",
        "Give one tip for writing clean code.",
        "In one sentence, what is an operating system?",
    ]
    try:
        with httpx.Client(timeout=300) as client:
            # Warm-up also tells us the cold model load time.
            warm = client.post(f"{OLLAMA_URL}/api/generate",
                               json={"model": TEXT_MODEL, "prompt": "hi", "stream": False}).json()
            if "error" in warm:
                skip("ollama", warm["error"])
                return {}
            load_ms = warm.get("load_duration", 0) / 1e6
            ttft, total, tps = [], [], []
            for p in prompts:
                t0 = time.perf_counter()
                first = None
                final = {}
                with client.stream("POST", f"{OLLAMA_URL}/api/generate",
                                   json={"model": TEXT_MODEL, "prompt": p, "stream": True}) as r:
                    for line in r.iter_lines():
                        if not line:
                            continue
                        chunk = json.loads(line)
                        if first is None and chunk.get("response"):
                            first = time.perf_counter()
                        if chunk.get("done"):
                            final = chunk
                end = time.perf_counter()
                ttft.append(((first or end) - t0) * 1000)
                total.append((end - t0) * 1000)
                if final.get("eval_duration"):
                    tps.append(final["eval_count"] / (final["eval_duration"] / 1e9))
    except Exception as e:
        skip("ollama", f"could not reach Ollama at {OLLAMA_URL}: {e}")
        return {}
    record("model load (cold start)", round(load_ms), "ms", "Ollama load_duration on first call")
    record("time to first token", round(statistics.median(ttft)), "ms", f"median of {len(prompts)} short prompts")
    record("full short answer", round(statistics.median(total)), "ms", f"median of {len(prompts)} short prompts")
    if tps:
        record("generation speed", round(statistics.median(tps), 1), "tokens/s", "Ollama eval_count / eval_duration")
    return {"ttft_ms": statistics.median(ttft), "total_ms": statistics.median(total)}


def bench_wake_word(use_mic: bool) -> None:
    heading("Wake word (Vosk, offline)")
    model_dir = os.path.join(ROOT, "model")
    try:
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
    except ImportError:
        skip("wake word", "vosk not installed")
        return
    if not os.path.exists(os.path.join(model_dir, "am", "final.mdl")):
        skip("wake word", "model missing, run: python download_model.py")
        return
    t0 = time.perf_counter()
    model = Model(model_dir)
    record("wake-word model load", round((time.perf_counter() - t0) * 1000), "ms", "Vosk Model() at startup")
    if not use_mic:
        skip("wake word detection", "add --mic to test detection with your voice")
        return
    try:
        import sounddevice as sd
    except (ImportError, OSError) as e:
        skip("wake word detection", f"sounddevice unavailable: {e}")
        return

    seconds = 4
    print(f"  Say 'Hey Optimus' now ({seconds} seconds)...")
    audio = sd.rec(int(seconds * 16000), samplerate=16000, channels=1, dtype="int16")
    sd.wait()
    data = audio.tobytes()

    rec = KaldiRecognizer(model, 16000)
    chunk = 8000 * 2  # same 0.5 s blocks the app uses (int16 = 2 bytes)
    t0 = time.perf_counter()
    for i in range(0, len(data), chunk):
        rec.AcceptWaveform(data[i:i + chunk])
    t_last = time.perf_counter()
    text = json.loads(rec.FinalResult()).get("text", "")
    t_end = time.perf_counter()
    detected = "hey" in text and "optimus" in text
    print(f"  heard: '{text}'")
    record("wake phrase detected", "yes" if detected else "no", "", "Vosk transcript of your recording")
    record("speech recognition speed", round(seconds / (t_end - t0), 1), "x realtime",
           f"{seconds} s of audio decoded in {(t_end - t0) * 1000:.0f} ms")
    record("decode delay after you stop", round((t_end - t_last) * 1000 + 500), "ms",
           "final result time plus one 0.5 s audio block")


def bench_tts() -> None:
    heading("Text to speech (Kokoro-ONNX)")
    try:
        from kokoro_onnx import Kokoro
    except ImportError:
        skip("tts", "kokoro-onnx not installed (pip install -r requirements-optional.txt)")
        return
    model_path = os.path.join(ROOT, "model", "kokoro.onnx")
    voices = os.path.join(ROOT, "model", "voices.json")
    if not (os.path.exists(model_path) and os.path.exists(voices)):
        skip("tts", "model/kokoro.onnx or model/voices.json missing")
        return
    kokoro = Kokoro(model_path, voices)
    sentence = "Good evening. All systems are running normally."

    async def first_audio():
        t0 = time.perf_counter()
        first = None
        samples = 0
        rate = 24000
        async for chunk, sr in kokoro.create_stream(sentence, voice="af_heart"):
            if first is None:
                first = time.perf_counter()
            samples += len(chunk)
            rate = sr
        end = time.perf_counter()
        return (first - t0) * 1000, (end - t0), samples / rate

    asyncio.run(first_audio())  # warm-up
    ttfa, synth_s, audio_s = asyncio.run(first_audio())
    record("time to first audio", round(ttfa), "ms", "one sentence, after warm-up")
    record("speech synthesis speed", round(audio_s / synth_s, 1), "x realtime",
           f"{audio_s:.1f} s of speech made in {synth_s * 1000:.0f} ms")


def bench_memory() -> None:
    heading("Memory")
    try:
        import psutil
        rss = psutil.Process().memory_info().rss / 1024**2
        record("benchmark process memory", round(rss), "MB", "RSS after loading plugins (excludes Ollama)")
    except ImportError:
        skip("memory", "psutil not installed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mic", action="store_true", help="record 4 s from the microphone to test the wake word")
    args = parser.parse_args()

    machine_info()
    route_us = bench_routing()
    plugin_ms = bench_plugins()
    llm = bench_ollama()
    bench_wake_word(args.mic)
    bench_tts()
    bench_memory()

    # "screenshot" is one of the real fast-path commands, so compare it with
    # how long the same request would take through the LLM.
    if llm and plugin_ms.get("screenshot"):
        heading("Fast path vs LLM")
        fast_ms = route_us / 1000 + plugin_ms["screenshot"]
        record("fast path speed-up", round(llm["total_ms"] / fast_ms, 1), "x",
               "LLM short answer time / (router + screenshot plugin)")

    out = os.path.join(ROOT, "benchmark_results.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"\nSaved to {out}. Paste it back in the chat and I'll turn it into resume lines.")


if __name__ == "__main__":
    main()
