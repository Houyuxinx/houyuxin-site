from pathlib import Path
import re
from PIL import Image, ImageOps

ROOT = Path(".")
TARGET_DIRS = [ROOT / "assets" / "stills", ROOT / "assets" / "frontispieces"]
TEXT_EXTENSIONS = {".html", ".htm", ".css", ".js", ".json", ".xml", ".md", ".txt", ".webmanifest"}

REFERENCE = re.compile(
    r'(?P<prefix>(?:\.\./)*assets/(?P<folder>stills|frontispieces)/)'
    r'(?P<name>[^/"\'?#\s)<>]+)\.(?P<ext>png|jpe?g|webp)'
    r'(?P<suffix>\?[^"\'\s)<>]*)?',
    re.IGNORECASE,
)

def optimize_source(source: Path):
    target = source.with_suffix(".webp")
    temporary = target.with_name(target.stem + ".lossless.tmp.webp")
    try:
        with Image.open(source) as opened:
            # Apply EXIF orientation exactly as browsers display the source.
            image = ImageOps.exif_transpose(opened)
            icc = image.info.get("icc_profile")
            has_alpha = "A" in image.getbands() or "transparency" in image.info
            image = image.convert("RGBA" if has_alpha else "RGB")
            original_size = image.size
            original_pixels = image.tobytes()

            # Lossless WebP only: no resize, no quality reduction, no chroma subsampling.
            options = {"format": "WEBP", "method": 6, "lossless": True, "exact": True}
            if icc:
                options["icc_profile"] = icc
            image.save(temporary, **options)

        # Verify exact pixel dimensions and exact decoded pixel data.
        with Image.open(temporary) as encoded:
            decoded = encoded.convert("RGBA" if has_alpha else "RGB")
            if decoded.size != original_size:
                raise RuntimeError(
                    f"Resolution changed for {source}: {original_size} -> {decoded.size}"
                )
            if decoded.tobytes() != original_pixels:
                raise RuntimeError(f"Lossless pixel verification failed for {source}")

        # Use WebP only when lossless encoding is meaningfully smaller.
        if temporary.stat().st_size < source.stat().st_size * 0.97:
            temporary.replace(target)
            return target

        temporary.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        return source
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        print(f"ERROR optimizing {source}: {exc}")
        raise

def main():
    mapping = {}
    original_total = 0
    served_total = 0
    converted = []
    unchanged = []

    for directory in TARGET_DIRS:
        if not directory.exists():
            continue
        for source in sorted(directory.rglob("*")):
            if not source.is_file() or source.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                continue
            original_total += source.stat().st_size
            target = optimize_source(source)
            mapping[source.as_posix()] = target.as_posix()
            served_total += target.stat().st_size
            if target.suffix.lower() == ".webp":
                converted.append((source.as_posix(), source.stat().st_size, target.as_posix(), target.stat().st_size))
            else:
                unchanged.append(source.as_posix())

    changed_files = []
    if mapping:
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
                folder = match.group("folder").lower()
                name = match.group("name")
                extension = match.group("ext").lower()
                prefix = match.group("prefix")
                suffix = match.group("suffix") or ""

                if extension == "webp":
                    candidates = [
                        f"assets/{folder}/{name}.png",
                        f"assets/{folder}/{name}.jpg",
                        f"assets/{folder}/{name}.jpeg",
                    ]
                    source_path = next((candidate for candidate in candidates if candidate in mapping), None)
                    if source_path is None:
                        return match.group(0)
                    target_path = mapping[source_path]
                else:
                    source_path = f"assets/{folder}/{name}.{extension}"
                    target_path = mapping.get(source_path)
                    if target_path is None:
                        return match.group(0)

                return prefix + Path(target_path).name + suffix

            updated = REFERENCE.sub(replace_reference, original)
            if updated != original:
                file.write_text(updated, encoding="utf-8")
                changed_files.append(file.as_posix())

    # Verify every referenced WebP exists before committing.
    missing = []
    for file in ROOT.rglob("*"):
        if not file.is_file() or file.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        if ".git" in file.parts or ".venv" in file.parts:
            continue
        try:
            content = file.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for match in REFERENCE.finditer(content):
            if match.group("ext").lower() != "webp":
                continue
            relative = match.group("prefix") + match.group("name") + ".webp"
            if not (file.parent / relative).resolve().exists():
                missing.append(f"{file}: {relative}")

    if missing:
        raise SystemExit("Missing WebP references:\n" + "\n".join(missing))

    saved = original_total - served_total
    reduction = (saved / original_total * 100) if original_total else 0
    print(f"Source images checked: {len(mapping)}")
    print(f"Lossless WebP images selected: {len(converted)}")
    print(f"Original images retained: {len(mapping)}")
    print(f"Original transfer bytes: {original_total}")
    print(f"Lossless optimized transfer bytes: {served_total}")
    print(f"Transfer reduction: {saved} bytes ({reduction:.1f}%)")
    print(f"Updated text references in: {len(changed_files)} files")
    print(f"Original-format fallbacks: {len(unchanged)}")
    for old, old_size, new, new_size in converted:
        print(f"LOSSLESS {old} ({old_size}) -> {new} ({new_size})")
    for path in unchanged:
        print(f"KEEP ORIGINAL: {path}")

if __name__ == "__main__":
    main()
