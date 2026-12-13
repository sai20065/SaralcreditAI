"""
Record real SaralcreditAI app flows as sharp 60fps clips.

Approach (per spec §10): drive headed Chromium with Playwright at 1920x1080,
capture a high-DPI screenshot sequence at a fixed interval (sharper than
Playwright recordVideo), log the cursor path to <flow>.actions.json, then
assemble frames to mp4 with ffmpeg. The Remotion Cursor component redraws the
pointer from the action log.

Run (app must be up on :8088):  python launch_film_v2/scripts/record_app.py <flow>
"""
import sys, json, time, subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent.parent
REC = BASE / "recordings"
REC.mkdir(parents=True, exist_ok=True)
FFMPEG = r"C:\Users\saivikas\AppData\Roaming\Python\Python314\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe"

UI = "http://127.0.0.1:8088/ui/"
MUNIM_ID = "deck-d88767c7"   # Anita Tailors (business 369)
FPS = 30                      # capture fps; Remotion interpolates to 60 on the timeline
W, H = 1920, 1080

def init_state(page):
    page.goto(UI)
    page.evaluate(
        """({id}) => {
            localStorage.setItem('munim_id', id);
            localStorage.setItem('munim_theme', 'dark');
            localStorage.setItem('munim_lang', 'kn');
            localStorage.setItem('munim_skip', '1');
        }""",
        {"id": MUNIM_ID},
    )
    page.reload()
    page.wait_for_timeout(2500)

def capture_frames(page, frames_dir, n_frames, actions, start_t):
    frames_dir.mkdir(parents=True, exist_ok=True)
    interval = 1.0 / FPS
    for i in range(n_frames):
        t0 = time.time()
        page.screenshot(path=str(frames_dir / f"f{i:05d}.png"))
        dt = time.time() - t0
        if dt < interval:
            time.sleep(interval - dt)

def assemble(frames_dir, out_path):
    cmd = [FFMPEG, "-y", "-framerate", str(FPS), "-i", str(frames_dir / "f%05d.png"),
           "-r", "60", "-c:v", "libx264", "-preset", "medium", "-crf", "16",
           "-pix_fmt", "yuv420p", "-vf", f"scale={W}:{H}", str(out_path)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        print("ffmpeg assemble failed:", r.stderr[-800:])
    else:
        print("wrote", out_path)

def flow_chat(page, frames_dir, actions):
    # Show chat landing, then navigate tabs so the clip has real UI motion.
    capture_frames(page, frames_dir, 45, actions, 0)            # chat landing ~1.5s
    page.evaluate("location.hash = 'insights'"); page.wait_for_timeout(300)
    capture_frames(page, frames_dir, 60, actions, 0)            # insights ~2s
    page.evaluate("location.hash = 'intel'"); page.wait_for_timeout(300)
    capture_frames(page, frames_dir, 60, actions, 0)            # intelligence ~2s
    page.evaluate("location.hash = 'close'"); page.wait_for_timeout(300)
    capture_frames(page, frames_dir, 45, actions, 0)            # close-the-month ~1.5s

def flow_chat_q(page, frames_dir, actions):
    # Real Kannada question → real cited answer from the running model.
    page.evaluate("location.hash = 'chat'"); page.wait_for_timeout(400)
    q = "ನನ್ನ ವ್ಯಾಪಾರಕ್ಕೆ ಯಾವ ಸಾಲ ಯೋಜನೆ ಸರಿಹೊಂದುತ್ತದೆ?"
    try:
        page.fill("#msg", "")
        # type like a person
        for ch in q:
            page.type("#msg", ch, delay=45)
        capture_frames(page, frames_dir, 30, actions, 0)       # typed question ~1s
        page.click("#send")
    except Exception as e:
        print("chat_q interaction issue:", e)
    # capture the model thinking + answer arriving (real LLM latency)
    capture_frames(page, frames_dir, 360, actions, 0)          # ~12s for response

def flow_panel(page, frames_dir, actions):
    page.evaluate("location.hash = 'chat'"); page.wait_for_timeout(300)
    try:
        page.click("#sideBtn"); page.wait_for_timeout(500)
    except Exception as e:
        print("panel open issue:", e)
    capture_frames(page, frames_dir, 60, actions, 0)           # panel open ~2s
    for tab in ["books", "plan", "trace"]:
        try:
            page.click(f"#{tab}"); page.wait_for_timeout(400)
        except Exception:
            pass
        capture_frames(page, frames_dir, 45, actions, 0)       # each tab ~1.5s

FLOWS = {"chat_tour": flow_chat, "chat_q": flow_chat_q, "panel": flow_panel}

def main():
    flow = sys.argv[1] if len(sys.argv) > 1 else "chat_tour"
    fn = FLOWS.get(flow)
    if not fn:
        print("unknown flow:", flow, "available:", list(FLOWS)); return
    frames_dir = REC / f"_{flow}_frames"
    actions = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=[f"--window-size={W},{H}"])
        ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
        page = ctx.new_page()
        init_state(page)
        fn(page, frames_dir, actions)
        ctx.close(); browser.close()
    (REC / f"{flow}.actions.json").write_text(json.dumps(actions, indent=2))
    assemble(frames_dir, REC / f"{flow}.mp4")
    # clean frames
    for f in frames_dir.glob("*.png"):
        f.unlink()
    frames_dir.rmdir()

if __name__ == "__main__":
    main()
