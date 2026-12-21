"""Standalone image reader (owner: P3)."""

from __future__ import annotations

import io
from math import ceil
from collections.abc import Callable

from ple_core.types import Doc


MAX_IMAGE_FRAMES = 8

# Threshold for native-resolution OCR.
MAX_IMAGE_PIXELS = 20_000_000

# Absolute decoded-image safety limit.
MAX_DECODE_PIXELS = 64_000_000

# Overview OCR configuration.
MAX_OVERVIEW_SIDE = 3400

# High-resolution tiled OCR configuration.
TILE_SIZE = 2048
TILE_OVERLAP = 256
MAX_TILED_CALLS = 24


def _image_to_bytes(image) -> bytes:
    """Normalize images to RGB PNG bytes."""

    from PIL import Image

    if (
        "A" in image.getbands()
        or "transparency" in image.info
    ):
        rgba = image.convert("RGBA")

        background = Image.new(
            "RGBA", rgba.size, "white"
        )

        rgb = Image.alpha_composite(
            background, rgba
        ).convert("RGB")

    else:
        rgb = image.convert("RGB")

    with io.BytesIO() as buffer:
        rgb.save(buffer, format="PNG")
        return buffer.getvalue()


def _tile_positions(
    length: int,
    size: int,
    overlap: int
) -> list[int]:
    """Generate evenly distributed overlapping tiles."""

    if length <= size:
        return [0]

    stride = size - overlap

    count = ceil(
        (length - size) / stride
    ) + 1

    return [
        round(i * (length - size) / (count - 1))
        for i in range(count)
    ]


def parse_image(
    name: str,
    data: bytes,
    *,
    ocr: Callable[[bytes], str],
    mode: str = "overview"
) -> Doc:
    """Extract metadata and text using bounded OCR."""

    from PIL import Image, ImageOps

    if mode not in ("overview", "tiles"):
        raise ValueError(
            f"Unsupported image OCR mode: {mode}"
        )

    chunks = []
    notes = []

    successful_frames = 0
    remaining_tiles = MAX_TILED_CALLS

    with Image.open(io.BytesIO(data)) as image:

        width, height = image.size
        image_format = image.format or "unknown"

        frame_count = getattr(
            image, "n_frames", 1
        )

        notes.append(
            f"Image format: {image_format}. "
            f"Dimensions: {width} x {height}. "
            f"Frames: {frame_count}."
        )

        for i in range(
            min(frame_count, MAX_IMAGE_FRAMES)
        ):

            try:
                image.seek(i)

                w, h = image.size

                # Avoid excessive decoded memory usage.
                if w * h > MAX_DECODE_PIXELS:

                    notes.append(
                        f"Frame {i + 1} exceeds "
                        "the decoded-image safety limit; "
                        "skipped."
                    )

                    continue

                with ImageOps.exif_transpose(
                    image
                ) as frame:

                    w, h = frame.size
                    frame_chunks = []

                    # -----------------------------
                    # High-detail tiled OCR
                    # -----------------------------

                    use_tiles = (
                        mode == "tiles"
                        and (
                            w > TILE_SIZE
                            or h > TILE_SIZE
                        )
                    )

                    if use_tiles:

                        xs = _tile_positions(
                            w, TILE_SIZE, TILE_OVERLAP
                        )

                        ys = _tile_positions(
                            h, TILE_SIZE, TILE_OVERLAP
                        )

                        count = len(xs) * len(ys)

                        if count <= remaining_tiles:

                            tile_number = 0

                            for y in ys:
                                for x in xs:

                                    tile_number += 1
                                    remaining_tiles -= 1

                                    right = min(
                                        x + TILE_SIZE, w
                                    )

                                    bottom = min(
                                        y + TILE_SIZE, h
                                    )

                                    try:
                                        with frame.crop(
                                            (
                                                x, y,
                                                right, bottom
                                            )
                                        ) as tile:

                                            text = ocr(
                                                _image_to_bytes(
                                                    tile
                                                )
                                            ).strip()

                                        if text:
                                            frame_chunks.append(
                                                f"--- Tile "
                                                f"{tile_number} "
                                                f"({x}, {y}, "
                                                f"{right}, {bottom}) "
                                                f"---\n{text}"
                                            )

                                    except Exception as exc:
                                        notes.append(
                                            f"Frame {i + 1}, "
                                            f"tile {tile_number} "
                                            f"OCR error: {exc}"
                                        )

                            notes.append(
                                f"Frame {i + 1}: Tiled OCR "
                                f"processed {count} tiles. "
                                "Overlapping regions may "
                                "contain duplicate text."
                            )

                        else:
                            use_tiles = False

                            notes.append(
                                f"Frame {i + 1}: Tile "
                                "budget exceeded; using "
                                "overview OCR instead."
                            )

                    # -----------------------------
                    # Native or resized OCR
                    # -----------------------------

                    if not use_tiles:

                        if w * h > MAX_IMAGE_PIXELS:

                            frame.thumbnail(
                                (
                                    MAX_OVERVIEW_SIDE,
                                    MAX_OVERVIEW_SIDE
                                ),
                                Image.Resampling.LANCZOS
                            )

                            new_w, new_h = frame.size

                            notes.append(
                                f"Frame {i + 1} resized "
                                f"from {w} x {h} "
                                f"to {new_w} x {new_h} "
                                "for overview OCR; small "
                                "details may be missed."
                            )

                        text = ocr(
                            _image_to_bytes(frame)
                        ).strip()

                        if text:
                            frame_chunks.append(text)

                    if frame_chunks:

                        successful_frames += 1

                        frame_text = "\n\n".join(
                            frame_chunks
                        )

                        if frame_count > 1:
                            frame_text = (
                                f"--- frame {i + 1} ---\n"
                                f"{frame_text}"
                            )

                        chunks.append(frame_text)

            except Exception as exc:

                notes.append(
                    f"Frame {i + 1} OCR error: "
                    f"{type(exc).__name__}: {exc}"
                )

        if frame_count > MAX_IMAGE_FRAMES:

            notes.append(
                f"Only the first {MAX_IMAGE_FRAMES} "
                "frames were processed."
            )

    text = "\n\n".join(chunks)

    if text:
        notes.append(
            f"OCR text extracted from "
            f"{successful_frames} frame(s)."
        )
    else:
        notes.append("No OCR text extracted.")

    return Doc(
        name,
        "image",
        text,
        note=" ".join(notes)
    )