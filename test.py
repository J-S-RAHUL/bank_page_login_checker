import json, tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from detector import check

def page(name, colour, style, dy=0):
    im = Image.new("RGB", (1200, 800), "white")
    d = ImageDraw.Draw(im)
    f = lambda s: ImageFont.load_default(size=s)
    if style == 0:
        d.rectangle([0, 0, 1200, 110], fill=colour); d.text((40, 30), name, font=f(44), fill="white")
        x = 700
    elif style == 1:
        d.rectangle([0, 0, 380, 800], fill=colour); d.text((40, 60), name, font=f(40), fill="white")
        x = 540
    else:
        d.ellipse([520, 30, 680, 190], fill=colour); d.text((470, 210), name, font=f(36), fill=colour)
        x = 400
    top = 270 + dy
    for i, t in enumerate(["User ID", "Password"]):
        d.text((x, top + i * 110), t, font=f(24), fill="black")
        d.rectangle([x, top + 35 + i * 110, x + 400, top + 85 + i * 110], outline="gray", width=2)
    d.rectangle([x, top + 240, x + 400, top + 300], fill=colour)
    d.text((x + 140, top + 252), "LOG IN", font=f(28), fill="white")
    d.text((40, 750), f"DEMO {name} secure net banking terms help", font=f(20), fill="gray")
    return im

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    page("Alpha Bank", "#14396b", 0).save(tmp / "alpha.png")
    page("Beta Bank", "#8b1e2d", 1).save(tmp / "beta.png")
    (tmp / "d.json").write_text(json.dumps({"alpha": ["alpha.example"], "beta": ["beta.example"]}))
    cases = [
        ("genuine page", page("Alpha Bank", "#14396b", 0), "https://login.alpha.example", "Safe"),
        ("copy, other URL", page("Alpha Bank", "#14396b", 0), "http://secure-verify.test", "Suspicious"),
        ("lookalike domain", page("Alpha Bank", "#14396b", 0), "http://alpha.example.evil.test", "Suspicious"),
        ("moved form, smaller", page("Alpha Bank", "#14396b", 0, 40).resize((900, 600)), "http://x.test", "Suspicious"),
        ("unrelated page", page("City Library", "#2e7d4f", 2), "http://x.test", "Unknown"),
    ]
    for label, img, url, want in cases:
        r = check(img, url, refs=tmp, domains_file=tmp / "d.json")
        print("PASS" if r["verdict"] == want else "FAIL", label, r["verdict"], r["best"])
