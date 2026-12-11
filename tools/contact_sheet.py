"""
Contact sheet: tile preview stills (or video grabs) into one image to review a whole video at a glance.

    python tools/contact_sheet.py out.png still1.png still2.png ...

7 columns of 216x384 (9:16) tiles. Needs ffmpeg on PATH.
"""
import subprocess
import sys

if len(sys.argv) < 3:
    sys.exit(__doc__)
out, files = sys.argv[1], sys.argv[2:]
ins = []
for f in files:
    ins += ["-i", f]
n, cols = len(files), 7
flt = "".join(f"[{i}]scale=216:384[v{i}];" for i in range(n))
if n == 1:
    flt += "[v0]null"
else:
    flt += "".join(f"[v{i}]" for i in range(n)) + f"xstack=inputs={n}:layout=" + "|".join(
        f"{(i % cols) * 216}_{(i // cols) * 384}" for i in range(n)) + ":fill=black"
subprocess.run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex", flt, "-frames:v", "1", out], check=True)
print(out)
