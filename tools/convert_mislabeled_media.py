from pathlib import Path
import os
import subprocess

import imageio_ffmpeg


def is_mpeg_ts(data: bytes) -> bool:
    return any(
        len(data) >= offset + stride * 2 + 1
        and data[offset] == 0x47
        and data[offset + stride] == 0x47
        and data[offset + stride * 2] == 0x47
        for stride, offset in ((188, 0), (192, 4))
    )


def main() -> None:
    media_root = Path(__file__).resolve().parents[1] / "static" / "uploads" / "content"
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    converted = []

    for source in media_root.glob("*.mp4"):
        with source.open("rb") as stream:
            header = stream.read(564)
        if not is_mpeg_ts(header):
            continue

        output = source.with_name(source.stem + ".converted.mp4")
        command = [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(output),
        ]
        subprocess.run(command, check=True)
        os.replace(output, source)
        converted.append(str(source))

    print(f"Converted {len(converted)} MPEG-TS files:")
    print("\n".join(converted))


if __name__ == "__main__":
    main()
