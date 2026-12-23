"""Generate separate tune/test DEMO datasets and evaluate detection honestly.

Usage:
  python evaluate.py --generate          # create eval_data/tune and eval_data/test
  python evaluate.py --split test        # evaluate held-out test set & save CSV
  python evaluate.py --split tune        # evaluate separate tune set & save CSV

Note: All banks here are fictional DEMO banks. Zero real bank pages or domains.
Tuning and reported test sets use distinct banks, layouts, colours, and logos.
"""

import argparse
import csv
import json
from pathlib import Path
import sys
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.core import analyze_screenshot, clear_reference_cache, load_config  # noqa: E402

EVAL_DIR = ROOT / "eval_data"
RESULTS_DIR = ROOT / "eval_results"


def _font(size: int):
    return ImageFont.load_default(size=size)


def draw_logo(
    accent: str,
    primary: str,
    shape: str,
    size: int = 96,
) -> Image.Image:
    """Render a distinct synthetic geometric DEMO logo."""
    im = Image.new("RGB", (size, size), primary)
    d = ImageDraw.Draw(im)
    pad = 10
    if shape == "diamond":
        d.polygon([(size // 2, pad), (size - pad, size // 2), (size // 2, size - pad), (pad, size // 2)], fill=accent)
        d.ellipse([size // 3, size // 3, 2 * size // 3, 2 * size // 3], fill=primary)
    elif shape == "stripes":
        for i in range(4):
            y0 = pad + i * 20
            d.rectangle([pad, y0, size - pad, y0 + 11], fill=accent)
        d.rectangle([size // 2 - 10, pad, size // 2 + 10, size - pad], fill="white")
    elif shape == "rings":
        d.ellipse([pad, pad, size - pad, size - pad], outline=accent, width=10)
        d.ellipse([26, 26, size - 26, size - 26], fill="white")
        d.ellipse([38, 38, size - 38, size - 38], fill=accent)
    else:  # shield
        d.polygon([(pad, pad), (size - pad, pad), (size - pad, size // 2 + 10), (size // 2, size - pad), (pad, size // 2 + 10)], fill=accent)
        d.line([(pad + 14, size // 2), (size - pad - 14, size // 2)], fill=primary, width=6)
        d.line([(size // 2, pad + 12), (size // 2, size - pad - 14)], fill=primary, width=6)
    return im


def draw_bank_page(
    name: str,
    primary: str,
    accent: str,
    style: int,
    logo_shape: str,
    *,
    dy: int = 0,
    dx: int = 0,
    bg_color: str = "#f3f5f8",
    card_color: str = "#ffffff",
    text_color: str = "#1a202c",
    subtitle: str = "DEMO Online Banking",
) -> tuple[Image.Image, Image.Image]:
    """Render a fictional DEMO bank login page and return (page_img, logo_img)."""
    im = Image.new("RGB", (1280, 800), bg_color)
    d = ImageDraw.Draw(im)
    logo = draw_logo(accent, primary, logo_shape, size=88)

    if style == 0:
        d.rectangle([0, 0, 1280, 118], fill=primary)
        im.paste(logo, (40, 15))
        d.text((150, 26), f"{name} (DEMO)", font=_font(38), fill="white")
        d.text((150, 74), subtitle, font=_font(18), fill=accent)
        d.text((52, 220), "DEMO Secure Sign-In", font=_font(34), fill=primary)
        d.text((52, 275), "Fictional test page. Zero data collected.", font=_font(20), fill=text_color)
        for idx, bullet in enumerate(["Check the URL before signing in.", "Never share OTP codes.", "Report lookalike domains."]):
            d.ellipse([58, 340 + idx * 46, 72, 354 + idx * 46], fill=accent)
            d.text((88, 334 + idx * 46), bullet, font=_font(22), fill=text_color)
        card_x, card_y = 740 + dx, 200 + dy
    else:
        d.rectangle([0, 0, 420, 800], fill=primary)
        im.paste(logo, (48, 56))
        d.text((48, 170), name, font=_font(36), fill="white")
        d.text((48, 220), "DEMO BANK", font=_font(20), fill=accent)
        d.text((48, 290), "Protected test portal\nNo forms submit data\nOffline evaluation only", font=_font(20), fill="white")
        d.rectangle([420, 0, 1280, 12], fill=accent)
        card_x, card_y = 560 + dx, 190 + dy

    card_w, card_h = 460, 420
    d.rounded_rectangle([card_x, card_y, card_x + card_w, card_y + card_h], radius=10, fill=card_color, outline="#cbd5e1", width=2)
    d.text((card_x + 34, card_y + 28), "Customer Login (DEMO)", font=_font(26), fill=primary)
    for i, label in enumerate(["User ID", "Password"]):
        y = card_y + 92 + i * 102
        d.text((card_x + 34, y), label, font=_font(20), fill=text_color)
        d.rectangle([card_x + 34, y + 32, card_x + card_w - 34, y + 78], fill=bg_color, outline="#94a3b8", width=2)
    btn_y = card_y + 318
    d.rectangle([card_x + 34, btn_y, card_x + card_w - 34, btn_y + 58], fill=primary)
    d.text((card_x + 172, btn_y + 14), "LOG IN", font=_font(24), fill="white")
    d.text((40, 748), f"DEMO {name} - Fictional evaluation fixture", font=_font(18), fill="#64748b")
    return im, logo


def draw_unrelated_login(title: str, color: str, variant: int) -> Image.Image:
    """Render a completely different non-bank login page for Unknown testing."""
    im = Image.new("RGB", (1280, 800), "#faf8f5" if variant % 2 == 0 else "#f0f4f3")
    d = ImageDraw.Draw(im)
    if variant % 2 == 0:
        d.ellipse([580, 42, 700, 162], fill=color)
        d.text((455, 182), title, font=_font(38), fill=color)
        x, y = 440, 260
    else:
        d.rectangle([0, 0, 1280, 80], fill=color)
        d.text((480, 20), title, font=_font(34), fill="white")
        d.rectangle([100, 180, 460, 620], fill="#e2e8f0")
        d.text((140, 360), "Community News\nand Announcements", font=_font(26), fill=color)
        x, y = 620, 240
    d.rectangle([x, y, x + 400, y + 360], fill="white", outline=color, width=3)
    d.text((x + 30, y + 28), "Member Access", font=_font(26), fill=color)
    d.rectangle([x + 30, y + 96, x + 370, y + 144], outline="#94a3b8", width=2)
    d.rectangle([x + 30, y + 186, x + 370, y + 234], outline="#94a3b8", width=2)
    d.rectangle([x + 30, y + 276, x + 370, y + 324], fill=color)
    d.text((x + 150, y + 288), "ENTER", font=_font(22), fill="white")
    return im


def _build_split(split_name: str, bank_specs: list[dict[str, Any]], unrelated_specs: list[tuple[str, str, int]]) -> None:
    split_dir = EVAL_DIR / split_name
    refs_dir = split_dir / "refs"
    logos_dir = refs_dir / "logos"
    cases_dir = split_dir / "cases"
    logos_dir.mkdir(parents=True, exist_ok=True)
    cases_dir.mkdir(parents=True, exist_ok=True)

    domains: dict[str, list[str]] = {}
    manifest: list[dict[str, Any]] = []

    for spec in bank_specs:
        slug = spec["slug"]
        domains[slug] = [spec["domain"]]
        ref_img, logo_img = draw_bank_page(
            spec["name"],
            spec["primary"],
            spec["accent"],
            spec["style"],
            spec["logo_shape"],
        )
        ref_img.save(refs_dir / f"{slug}.png")
        logo_img.save(logos_dir / f"{slug}.png")

        # 1. Genuine
        _add_case(cases_dir, manifest, f"{slug}_genuine", "genuine", f"https://login.{spec['domain']}", "Safe", ref_img)
        # 2. Mock copy on unrelated URL
        _add_case(cases_dir, manifest, f"{slug}_mock_copy", "mock_copy", "http://account-verify.test/login", "Suspicious", ref_img)
        # 3. Lookalike domain
        _add_case(cases_dir, manifest, f"{slug}_lookalike", "lookalike_domain", f"https://{spec['domain']}.evil.test/login", "Suspicious", ref_img)
        # 4. Resized (smaller)
        resized = ref_img.resize((880, 550))
        _add_case(cases_dir, manifest, f"{slug}_resized", "resized", "http://promo-check.test", "Suspicious", resized)
        # 5. Cropped (trimmed margins)
        cropped = ref_img.crop((60, 0, 1220, 720))
        _add_case(cases_dir, manifest, f"{slug}_cropped", "cropped", "http://fast-portal.test", "Suspicious", cropped)
        # 6. Moved form
        moved, _ = draw_bank_page(
            spec["name"], spec["primary"], spec["accent"], spec["style"], spec["logo_shape"], dx=-45, dy=55
        )
        _add_case(cases_dir, manifest, f"{slug}_moved_form", "moved_form", "http://moved-demo.test", "Suspicious", moved)
        # 7. Changed colour
        recoloured, _ = draw_bank_page(
            spec["name"], spec["alt_primary"], spec["alt_accent"], spec["style"], spec["logo_shape"]
        )
        _add_case(cases_dir, manifest, f"{slug}_changed_colour", "changed_colour", "http://recolor-demo.test", "Suspicious", recoloured)
        # 8. Dark mode
        dark_img = ImageOps.invert(ref_img)
        _add_case(cases_dir, manifest, f"{slug}_dark_mode", "dark_mode", "http://dark-login.test", "Suspicious", dark_img)

    # 9. Unrelated login pages
    for idx, (title, color, variant) in enumerate(unrelated_specs):
        unrel = draw_unrelated_login(title, color, variant)
        _add_case(cases_dir, manifest, f"unrelated_{idx}_{title.lower().replace(' ', '_')}", "unrelated_login", "http://other-site.test", "Unknown", unrel)

    (split_dir / "domains.json").write_text(json.dumps(domains, indent=2) + "\n", encoding="utf-8")
    (split_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {split_name} split: {len(bank_specs)} DEMO banks, {len(manifest)} cases -> {split_dir}")


def _add_case(
    cases_dir: Path,
    manifest: list[dict[str, Any]],
    case_id: str,
    category: str,
    url: str,
    expected: str,
    image: Image.Image,
) -> None:
    filename = f"{case_id}.png"
    image.save(cases_dir / filename)
    manifest.append(
        {
            "case_id": case_id,
            "category": category,
            "file": filename,
            "url": url,
            "expected": expected,
        }
    )


def generate_datasets() -> None:
    """Create strictly separated tune and test DEMO datasets."""
    tune_banks = [
        {
            "slug": "harbor_tune",
            "name": "Harbor Trust",
            "domain": "harbortrust.example",
            "primary": "#14396b",
            "accent": "#f59e0b",
            "alt_primary": "#374151",
            "alt_accent": "#22c55e",
            "style": 0,
            "logo_shape": "diamond",
        },
        {
            "slug": "cedar_tune",
            "name": "Cedar Union",
            "domain": "cedarunion.example",
            "primary": "#7c2d12",
            "accent": "#fde047",
            "alt_primary": "#312e81",
            "alt_accent": "#38bdf8",
            "style": 1,
            "logo_shape": "stripes",
        },
    ]
    tune_unrelated = [
        ("Metro Library", "#2f6f4e", 0),
        ("Oakwood Clinic", "#475569", 1),
    ]

    test_banks = [
        {
            "slug": "veridian_test",
            "name": "Veridian Civic",
            "domain": "veridiancivic.example",
            "primary": "#0f3d5e",
            "accent": "#38bdf8",
            "alt_primary": "#065f46",
            "alt_accent": "#fbbf24",
            "style": 0,
            "logo_shape": "shield",
        },
        {
            "slug": "cobalt_test",
            "name": "Cobalt Reserve",
            "domain": "cobaltreserve.example",
            "primary": "#6d28d9",
            "accent": "#facc15",
            "alt_primary": "#9f1239",
            "alt_accent": "#a7f3d0",
            "style": 1,
            "logo_shape": "rings",
        },
    ]
    test_unrelated = [
        ("Riverbed Forum", "#3f6212", 0),
        ("Northstar Travel", "#0e7490", 1),
        ("Pinecrest Wiki", "#5b21b6", 0),
    ]

    _build_split("tune", tune_banks, tune_unrelated)
    _build_split("test", test_banks, test_unrelated)


def run_evaluation(split: str) -> int:
    split_dir = EVAL_DIR / split
    manifest_path = split_dir / "manifest.json"
    if not manifest_path.exists():
        print(f"Split '{split}' not found at {split_dir}. Run with --generate first.")
        return 1

    clear_reference_cache()
    cfg = load_config()
    refs_dir = split_dir / "refs"
    logos_dir = refs_dir / "logos"
    domains_file = split_dir / "domains.json"
    cases_dir = split_dir / "cases"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = RESULTS_DIR / f"evaluation_{split}.csv"

    rows: list[dict[str, Any]] = []
    category_stats: dict[str, list[bool]] = {}
    correct_exact = 0
    correct_impersonation = 0  # TP: expected Suspicious, got Suspicious
    false_alarms = 0           # FP: expected Safe/Unknown, got Suspicious
    misses = 0                 # FN: expected Suspicious, did NOT get Suspicious
    times_ms: list[float] = []

    for item in manifest:
        with Image.open(cases_dir / item["file"]) as shot:
            res = analyze_screenshot(
                shot,
                url=item["url"],
                refs=refs_dir,
                domains_file=domains_file,
                config=cfg,
                logos_dir=logos_dir,
            )
        expected = item["expected"]
        predicted = res["verdict"]
        exact_ok = predicted == expected
        if exact_ok:
            correct_exact += 1

        if expected == "Suspicious":
            if predicted == "Suspicious":
                outcome = "correct_detection"
                correct_impersonation += 1
            else:
                outcome = "miss"
                misses += 1
        elif predicted == "Suspicious":
            outcome = "false_alarm"
            false_alarms += 1
        elif exact_ok:
            outcome = "correct"
        else:
            outcome = "mismatch"

        category_stats.setdefault(item["category"], []).append(exact_ok)
        times_ms.append(res["elapsed_ms"])

        rows.append(
            {
                "case_id": item["case_id"],
                "category": item["category"],
                "expected": expected,
                "predicted": predicted,
                "outcome": outcome,
                "matched_brand": res["matched_brand"] or "",
                "similarity": res["similarity"],
                "details": res["signals"]["details"],
                "colour": res["signals"]["colour"],
                "layout": res["signals"]["layout"],
                "logo": "" if res["signals"]["logo"] is None else res["signals"]["logo"],
                "url": item["url"],
                "elapsed_ms": res["elapsed_ms"],
            }
        )

    fieldnames = [
        "case_id", "category", "expected", "predicted", "outcome",
        "matched_brand", "similarity", "details", "colour", "layout",
        "logo", "url", "elapsed_ms",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    avg_ms = round(sum(times_ms) / len(times_ms), 2) if times_ms else 0.0
    print(f"\n=== Evaluation Summary ({split} split) ===")
    print(f"CSV saved to: {csv_path}")
    print(f"Total cases: {len(rows)}")
    print(f"Exact verdict matches: {correct_exact}/{len(rows)}")
    print(f"Correct impersonation detections (TP): {correct_impersonation}")
    print(f"False alarms (FP): {false_alarms}")
    print(f"Misses (FN): {misses}")
    print(f"Average scan time: {avg_ms} ms")
    print("\nBy category:")
    for cat, flags in category_stats.items():
        print(f"  {cat:<18} {sum(flags)}/{len(flags)} exact")

    failed = [r for r in rows if r["predicted"] != r["expected"]]
    if failed:
        print("\nNon-matching cases (honest breakdown):")
        for r in failed:
            print(
                f"  {r['case_id']}: expected={r['expected']} got={r['predicted']} "
                f"(sim={r['similarity']}%, d={r['details']} c={r['colour']} l={r['layout']} logo={r['logo']})"
            )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate and evaluate DEMO datasets.")
    parser.add_argument("--generate", action="store_true", help="Generate separate tune and test DEMO datasets.")
    parser.add_argument("--split", choices=["tune", "test"], default="test", help="Dataset split to evaluate.")
    args = parser.parse_args()

    if args.generate:
        generate_datasets()
    return run_evaluation(args.split)


if __name__ == "__main__":
    raise SystemExit(main())
