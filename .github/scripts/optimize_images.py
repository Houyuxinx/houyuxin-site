from pathlib import Path
import re
from PIL import Image, ImageOps

ROOT = Path(".")
TARGET_DIRS = [ROOT / "assets" / "stills", ROOT / "assets" / "frontispieces"]
TEXT_EXTENSIONS = {".html", ".htm", ".css", ".js", ".json", ".xml", ".md", ".txt", ".webmanifest"}
MAX_EDGE = 2400

def make_webp(source: Path):
    target = source.with_suffix(".webp")
    try:
        with Image.open(source) as opened:
            image = ImageOps.exif_transpose(opened)
            icc = image.info.get("icc_profile")
            has_alpha = "A" in image.getbands() or "transparency" in image.info
            if has_alpha:
                image = image.convert("RGBA")
            else:
                image = image.convert("RGB")

            if max(image.size) > MAX_EDGE:
                image.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)

            options = {"format": "WEBP", "method": 6}
            if has_alpha:
                # Keep transparent title artwork and fine edges lossless.
                options["lossless"] = True
                options["exact"] = True
            else:
                # Covers retain a little more detail; photographic stills use a
                # smaller transfer size while remaining suitable for web display.
                options["quality"] = 89 if "frontispieces" in source.parts else 83

            if icc:
                options["icc_profile"] = icc

            image.save(target, **options)

        if target.stat().st_size >= source.stat().st_size * 0.97:
            target.unlink(missing_ok=True)
            return None

        return target
    except Exception as exc:
        if target.exists():
            target.unlink()
        print(f"SKIP {source}: {exc}")
        return None

def main():
    mapping = {}
    before = 0
    after = 0
    converted = []

    for directory in TARGET_DIRS:
        if not directory.exists():
            continue
        for source in sorted(directory.rglob("*")):
            if not source.is_file() or source.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                continue
            before += source.stat().st_size
            target = make_webp(source)
            if target is None:
                continue
            mapping[source.as_posix()] = target.as_posix()
            after += target.stat().st_size
            converted.append((source.as_posix(), source.stat().st_size, target.as_posix(), target.stat().st_size))

    changed_files = []
    if mapping:
        pattern = re.compile(
            r'(?P<prefix>(?:\.\./)*assets/(?:stills|frontispieces)/)'
            r'(?P<name>[^/"\'?#\s)<>]+)\.(?P<ext>png|jpe?g)'
            r'(?P<suffix>\?[^"\'\s)<>]*)?',
            re.IGNORECASE,
        )
        for file in ROOT.rglob("*"):
            if not file.is_file() or file.suffix.lower() not in TEXT_EXTENSIONS:
                continue
            if ".git" in file.parts or ".venv" in file.parts:
                continue
            try:
                original = file.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue

            def replace_reference(match):
                old_path = f"assets/{'stills' if '/stills/' in match.group(0) else 'frontispieces'}/{match.group('name')}.{match.group('ext')}"
                # Reconstruct from the actual prefix so ../ and root-relative
                # references are also preserved.
                directory_name = "stills" if "/stills/" in f"/{match.group('prefix')}" else "frontispieces"
                old_path = f"assets/{directory_name}/{match.group('name')}.{match.group('ext')}"
                new_path = mapping.get(old_path)
                if not new_path:
                    return match.group(0)
                relative_new = match.group('prefix') + Path(new_path).name
                suffix = match.group('suffix') or ""
                return relative_new + suffix

            updated = pattern.sub(replace_reference, original)
            if updated != original:
                file.write_text(updated, encoding="utf-8")
                changed_files.append(file.as_posix())

    saved = before - after
    print(f"Converted: {len(converted)}")
    print(f"Original bytes considered: {before}")
    print(f"WebP bytes produced: {after}")
    print(f"Estimated transfer reduction: {saved} bytes ({(saved / before * 100) if before else 0:.1f}%)")
    print(f"Updated text references in: {len(changed_files)} files")
    for old, old_size, new, new_size in converted:
        print(f"{old} ({old_size}) -> {new} ({new_size})")
    if not converted:
        print("No image conversion produced a smaller file.")

if __name__ == "__main__":
    main()
