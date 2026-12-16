"""Run two reproducible checks on eight synthetic RGBA samples."""

from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from pngmaskcheck import compare


def demo(directory: Path) -> None:
    master = directory / "master.png"
    candidate = directory / "candidate.png"
    mask = directory / "mask.png"
    size = (4, 2)
    clear = (0, 0, 0, 0)
    ink = (16, 90, 72, 255)
    Image.new("RGBA", size, clear).save(master)
    Image.frombytes("L", size, bytes([0, 255, 255, 0, 0, 0, 0, 0])).save(mask)

    for label, last_pixel in [("clean", clear), ("leak", (0, 0, 0, 1))]:
        samples = [clear, ink, ink, clear, clear, clear, clear, last_pixel]
        Image.frombytes("RGBA", size, b"".join(map(bytes, samples))).save(candidate)
        result = compare(master, candidate, [mask])
        print(
            f"{label}: {result.status}  inside={result.inside_changed}  "
            f"outside={result.outside_changed}/{result.outside_pixels}  "
            f"first={result.first_difference}  max_delta={result.max_delta}"
        )


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        demo(Path(temp))
