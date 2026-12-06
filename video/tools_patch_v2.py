p = "make_demo2.py"
s = open(p, encoding="utf-8").read()


def rep(old, new, label):
    global s
    assert old in s, "missing: " + label
    s = s.replace(old, new, 1)


# narration + captions: the language scenes
rep(' "fit1":', ' "ready_kn": "Now in Kannada. She asks out loud how ready her books are, and the answer comes back in Kannada, spoken aloud.",\n "fit1":', "narr kn")
rep(' "fit3": "She can also just ask, in plain words.",',
    ' "fit3": "And in Hindi. She types the question in Hindi, and the answer comes back in Hindi, spoken aloud. Same checks, same clauses, any of the three languages.",', "narr hi")
rep(' "fit1": "Scheme fit: answer what you know.",', ' "ready_kn": "Kannada voice in, Kannada voice out.",\n "fit1": "Scheme fit: answer what you know.",', "caps kn")
rep(' "fit3": "Or just ask in chat.",', ' "fit3": "Hindi in, Hindi out. Same clauses.",', "caps hi")
rep('"intro": "Last time, SaralcreditAI answered in your own language. Now three',
    '"intro": "SaralcreditAI speaks English, Hindi and Kannada. Now three', "intro")

# kannada microphone asset
rep('    udyam = ASSETS / "udyam.pdf"',
    '''    q2 = ASSETS / "q2.mp3"
    if not q2.exists():
        asyncio.run(edge_tts.Communicate("ಸಾಲಕ್ಕಾಗಿ ನನ್ನ ಪುಸ್ತಕಗಳು ಎಷ್ಟು ಸಿದ್ಧವಾಗಿವೆ?", "kn-IN-SapnaNeural").save(str(q2)))
    run("-i", str(q2), "-af", "adelay=700|700,apad=pad_dur=4", "-ar", "16000", "-ac", "1", str(ASSETS / "mic2.wav"))
    udyam = ASSETS / "udyam.pdf"''', "mic asset")

rep('browser = p.chromium.launch(channel="msedge", headless=True, args=["--autoplay-policy=no-user-gesture-required"])',
    '''browser = p.chromium.launch(channel="msedge", headless=True, args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-audio-capture={ASSETS / 'mic2.wav'}%noloop", "--autoplay-policy=no-user-gesture-required"])''', "launch")
rep('record_video_size={"width": 1280, "height": 720})\n        ctx.add_init_script("try',
    'record_video_size={"width": 1280, "height": 720}, permissions=["microphone"])\n        ctx.add_init_script("try', "ctx")

# helpers
rep("        def pdf_pages(data", '''        fast = []   # (start, end) of waits to speed up; narration is never playing during these

        def fast_wait(fn, label="Working...  (sped up)"):
            page.evaluate("t => window.__cap(t)", label)
            a = now(); fn(); b = now(); page.evaluate("window.__cap('')")
            if b - a > 4:
                fast.append((a + 1.0, b))

        seen = [0]

        def collect_clips():
            clips = page.evaluate("window.__clips")
            for c in clips[seen[0]:]:
                wav = ASSETS / f"v2clip_{len(mix)}.wav"
                wav.write_bytes(base64.b64decode(c["src"].split(",", 1)[1]))
                mix.append((nav_t + c["t"] / 1000.0, wav))
            seen[0] = len(clips)

        def set_lang(code):
            click(f".seg button[data-l={code}]"); time.sleep(0.4)

        def pdf_pages(data''', "helpers")
rep('        page.wait_for_selector("#setup.on", timeout=20000)\n\n        # 1 intro',
    '        page.wait_for_selector("#setup.on", timeout=20000)\n        nav_t = now()\n\n        # 1 intro', "nav_t")

# readiness scenes
rep('''        s, d = say("ready2")
        page.locator("#ready").scroll_into_view_if_needed(); time.sleep(0.5)
        ask("How ready are my books for a loan?")
        finish(s, d)''', '''        s, d = say("ready_kn")
        set_lang("kn"); time.sleep(0.8)
        click("#orb")
        page.wait_for_function("document.getElementById('orb').dataset.s==='listening'", timeout=15000)
        page.wait_for_function("document.getElementById('orb').dataset.s==='thinking'", timeout=40000)
        page.wait_for_selector(".msg.them .bubble:not(:has(.dots))", timeout=120000)
        finish(s, d, 0.2)
        page.wait_for_function("document.getElementById('orb').dataset.s==='speaking'", timeout=90000)
        try:
            page.wait_for_function("document.getElementById('orb').dataset.s==='idle'", timeout=70000)
        except Exception:
            click("#orb")
        collect_clips(); time.sleep(0.8)

        s, d = say("ready2")
        set_lang("en")
        page.locator("#ready").scroll_into_view_if_needed(); time.sleep(0.5)
        page.evaluate("document.getElementById('side').scrollBy({top: 140, behavior: 'smooth'})")
        finish(s, d)''', "ready scenes")

# udyam: wait for the score to change
rep('''        page.wait_for_selector("#docs .doc", timeout=120000)
        time.sleep(1.0)
        click("#readyBtn"); time.sleep(1.5)
        page.locator("#readySec").scroll_into_view_if_needed()
        after = page.locator("#ready .score b").first.inner_text()
        print("readiness", before, "->", after)
        finish(s, d)''', '''        finish(s, d)
        fast_wait(lambda: page.wait_for_function(
            "b => document.querySelector('#ready .score b') && document.querySelector('#ready .score b').textContent !== b",
            arg=before, timeout=150000), "Reading the certificate...  (sped up)")
        page.locator("#readySec").scroll_into_view_if_needed(); time.sleep(2.2)
        print("readiness", before, "->", page.locator("#ready .score b").first.inner_text())''', "udyam")

# hindi scene
rep('''        s, d = say("fit3")
        ask("What would make me eligible for the startup scheme?")
        finish(s, d)''', '''        s, d = say("fit3")
        set_lang("hi"); time.sleep(0.4)
        n0 = page.locator(".msg.them").count()
        click("#msg"); page.keyboard.type("स्टार्टअप योजना के लिए मैं पात्र कैसे बन सकती हूँ?", delay=45); time.sleep(0.3)
        page.keyboard.press("Enter")
        page.wait_for_function(f"document.querySelectorAll('.msg.them').length>{n0}", timeout=60000)
        time.sleep(1.0)
        try:
            page.wait_for_function("document.getElementById('orb').dataset.s==='speaking'", timeout=60000)
            page.wait_for_function("document.getElementById('orb').dataset.s==='idle'", timeout=80000)
        except Exception:
            pass
        collect_clips()
        finish(s, d)
        set_lang("en")''', "hindi")

# bank file
rep('''        click("#bankBtn")
        page.wait_for_function("document.querySelectorAll('a.chip').length>=2", timeout=240000)''', '''        click("#bankBtn")
        finish(s, d)
        fast_wait(lambda: page.wait_for_function("document.querySelectorAll('a.chip').length>=2", timeout=240000),
                  "Sealing the books and building the file...  (sped up)")
        s, d = now(), 3.0''', "bank")
rep('''        page.evaluate("([i,l]) => window.__lb(i,l)", [imgs, "Page 1: books sealed, scan to verify"])
        finish(s, d); page.evaluate("window.__lbOff()")''', '''        page.evaluate("([i,l]) => window.__lb(i,l)", [imgs, "Page 1: books sealed, scan to verify"])
        time.sleep(3.0); page.evaluate("window.__lbOff()")''', "lb")

rep("'github.com/sai20065/MunimAI')\")\n        finish(s, d, 1.2)", "'English · हिन्दी · ಕನ್ನಡ   ·   github.com/sai20065/MunimAI')\")\n        finish(s, d, 1.2)", "outro card")

# remap narration offsets and speed up the waits
rep('''    cmd = [FF, "-y", "-v", "error"]
    for _, pth in mix:''', '''    def remap(t):
        off = 0.0
        for a, b in fast:
            if t >= b:
                off += (b - a) * (1 - 1 / SPEED)
            elif t > a:
                off += (t - a) * (1 - 1 / SPEED)
        return t - off
    mix[:] = [(remap(t), pth) for t, pth in mix]
    new_total = remap(total)
    if fast:
        segs, last = [], 0.0
        for a, b in sorted(fast):
            segs += [(last, a, 1), (a, b, SPEED)]
            last = b
        segs.append((last, total, 1))
        fc = [f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=(PTS-STARTPTS)/{f}[v{i}]" for i, (a, b, f) in enumerate(segs)]
        fc.append("".join(f"[v{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0[vout]")
        sped = OUT / "sped.mp4"
        run("-i", str(video_path), "-filter_complex", ";".join(fc), "-map", "[vout]", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-crf", "20", "-r", "30", str(sped))
        video_path = sped
        total = new_total
    cmd = [FF, "-y", "-v", "error"]
    for _, pth in mix:''', "remap")
rep('NARR_VOICE = "en-IN-NeerjaNeural"', 'NARR_VOICE = "en-IN-NeerjaNeural"\nSPEED = 6', "speed")
open(p, "w", encoding="utf-8").write(s)
print("patched")
