"""
vision_control.py — Find a UI element on screen with a vision model and act on it.

Flow:
  1. Take a screenshot and shrink it to at most 1024 px for the model.
  2. Ask the vision model for the element's box and the action to take.
  3. Scale the box back up to real screen pixels.
  4. Show the box in the dashboard and ask for approval.
  5. On approval, act on the exact coordinates that were shown (the model is
     not asked again, so the click always matches what the user approved).
"""
import asyncio
import base64
import io
import json
import logging
import time

try:
    import pyautogui
    import mss
    from PIL import Image
    VISION_AVAILABLE = True
except ImportError:
    VISION_AVAILABLE = False

logger = logging.getLogger("VisionController")

PLUGIN_METADATA = {
    "name": "vision_control",
    "description": "Uses a vision model to locate UI elements on screen and perform actions (click, type, drag) based on natural language prompts. Args: 'prompt'.",
    "keywords": ["vision", "click", "screen", "ui", "find", "locate", "type", "drag"]
}

# prompt -> (timestamp, action dict in real screen pixels)
_PENDING: dict[str, tuple[float, dict]] = {}
_PENDING_TTL = 120.0

_agent = None


def _get_agent():
    global _agent
    if _agent is None:
        from backend.core.agent import OptimusAgent
        _agent = OptimusAgent()
    return _agent


def _grab_screen() -> tuple[str, float, float, int, int]:
    """Returns (jpeg base64, x scale, y scale, monitor left, monitor top)."""
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        shot = sct.grab(monitor)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        full_w, full_h = img.size
        img.thumbnail((1024, 1024))
        sx, sy = full_w / img.size[0], full_h / img.size[1]
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=75)
        return base64.b64encode(buf.getvalue()).decode("utf-8"), sx, sy, monitor["left"], monitor["top"]


def _parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


async def _locate(prompt: str) -> dict:
    b64_image, sx, sy, left, top = await asyncio.to_thread(_grab_screen)
    vlm_prompt = (
        f"Find the UI element for '{prompt}'. Return only JSON: "
        '{"x": int, "y": int, "w": int, "h": int, "action": "click|type|drag", '
        '"text": "optional text to type", "target_x": int, "target_y": int}. '
        "x and y are the centre of the element in this image's pixels."
    )
    cmd = _parse_json(await _get_agent()._llm_generate_vision(vlm_prompt, b64_image))
    if cmd.get("x") is None or cmd.get("y") is None:
        raise ValueError("the model did not return coordinates")

    def sx_(v):
        return int(round(float(v) * sx)) + left

    def sy_(v):
        return int(round(float(v) * sy)) + top

    return {
        "x": sx_(cmd["x"]), "y": sy_(cmd["y"]),
        "w": int(float(cmd.get("w", 50)) * sx), "h": int(float(cmd.get("h", 50)) * sy),
        "action": str(cmd.get("action", "click")).lower(),
        "text": str(cmd.get("text", "")),
        "target_x": sx_(cmd.get("target_x", cmd["x"])),
        "target_y": sy_(cmd.get("target_y", cmd["y"])),
    }


async def execute(args: dict = None) -> str:
    if not args or "prompt" not in args:
        return "Error: 'prompt' argument is required (e.g., 'Click the submit button')."
    if not VISION_AVAILABLE:
        return "Error: Vision modules (pyautogui, mss, Pillow) are not installed."

    prompt = str(args["prompt"])
    approved = bool(args.get("_approved", False))

    try:
        if not approved:
            cmd = await _locate(prompt)
            _PENDING[prompt] = (time.monotonic(), cmd)
            from backend.main import manager
            await manager.broadcast({"type": "vision_intercept", "data": cmd})
            return (
                f"__APPROVAL_REQUIRED__:vision_control: {cmd['action']} at ({cmd['x']}, {cmd['y']})"
                f" for '{prompt}'"
            )

        pending = _PENDING.pop(prompt, None)
        if not pending or time.monotonic() - pending[0] > _PENDING_TTL:
            return "Error: The approved screen position expired. Ask again so the screen can be checked again."
        cmd = pending[1]

        from backend.core.security import hardware_lock
        async with hardware_lock:
            if cmd["action"] == "type":
                await asyncio.to_thread(pyautogui.click, cmd["x"], cmd["y"])
                await asyncio.sleep(0.2)
                await asyncio.to_thread(pyautogui.write, cmd["text"], interval=0.04)
            elif cmd["action"] == "drag":
                await asyncio.to_thread(pyautogui.moveTo, cmd["x"], cmd["y"])
                await asyncio.to_thread(pyautogui.dragTo, cmd["target_x"], cmd["target_y"], 0.5, button="left")
            else:
                await asyncio.to_thread(pyautogui.click, cmd["x"], cmd["y"])
        return f"Vision executed {cmd['action']} at ({cmd['x']}, {cmd['y']})"
    except Exception as e:
        logger.error(f"Visual execution failed: {e}")
        return f"Error: Visual execution failed: {e}. Nothing was clicked."
