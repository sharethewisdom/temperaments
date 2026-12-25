import math

import shutil
import subprocess
import threading
import webbrowser
from http.server import SimpleHTTPRequestHandler
from http.server import ThreadingHTTPServer
from pathlib import Path
from sympy import Rational
from pytuning.tuning_tables import create_fluidsynth_tuning
from pytuning.scales import (
    create_quarter_comma_meantone_scale,
    create_pythagorean_scale,
)


NOTES = ["A♭", "E♭", "B♭", "F", "C", "G", "D", "A", "E", "B", "F♯", "C♯"]

SYNTONIC_COMMA = 21.5062895967
PYTHAGOREAN_FIFTH = 701.955000865

# Exact temperament parameters.
TEMPERAMENTS = [
    ((PYTHAGOREAN_FIFTH - 700) / SYNTONIC_COMMA, "equal temperament"),
    (0.25, "quarter-comma meantone"),
    (0.0, "pythagorean tuning"),
]


def circle_svg(temperament, name, outputpath=None):
    fifth = PYTHAGOREAN_FIFTH - temperament * SYNTONIC_COMMA

    deg_per_cent = 360 / 1200
    step = 30 + (fifth - 700) * deg_per_cent

    # C is index 4 in NOTES.
    c_index = 4
    offset = 90 + c_index * step

    width = 500
    height = 500
    cx = width / 2
    cy = height / 2
    radius = 175

    def point(angle, r):
        a = math.radians(angle)
        return (cx + r * math.cos(a), cy - r * math.sin(a))

    def fmt(x):
        return f"{x:.1f}"

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        "<style>",
        '  * {  font-family: "serif"; font-size: 21; text-anchor: "middle"; dominant-baseline: "middle"; }',
        "  .chord { opacity 0; transition: opacity 0.2s; stroke: none; }",
        "  .chord .bad { fill: crimson; }",
        "  .chord .poor { fill: salmon; }",
        "  .chord .ok { fill: gray; }",
        "</style>",
        '<g fill="none" stroke="black" stroke-width="2">',
        '  <rect width="100%" height="100%" fill="white"/>',
        '  <circle cx="250" cy="250" r="175"/>',
    ]

    # Note marks and labels.
    for i, note in enumerate(NOTES):
        angle = offset - i * step
        x1, y1 = point(angle, radius)
        x2, y2 = point(angle, radius * 0.92)

        lx, ly = point(angle, radius * 1.13)

        parts += [
            f'  <line x1="{fmt(x1)}" y1="{fmt(y1)}" x2="{fmt(x2)}" y2="{fmt(y2)}" />',
            f'  <text x="{fmt(lx)}" y="{fmt(ly)}" fill="black" stroke="none">{note}</text>',
        ]

    parts += [
        "</g>",
        '<g fill="darkgreen" fill-opacity="0.4" stroke-width="4">',
    ]

    # Chords: root, major third, fifth.
    for i in range(12):
        r = offset - i * step
        f = offset - ((i + 1) % 12) * step
        t = offset - ((i + 4) % 12) * step

        rx, ry = point(r, radius * 0.8)
        fx, fy = point(f, radius * 0.8)
        tx, ty = point(t, radius * 0.8)
        # lx, ly = (rx + ry) / 2, (fx + fy) / 2

        # The fifth is the edge i -> i+1.
        fifth_crosses_wolf = i == 11
        lx, ly = (
            point((r + f) / 2, radius * -1.2)
            if fifth_crosses_wolf
            else point((r + f) / 2, radius * 1.2)
        )

        # The major third spans four consecutive fifths.
        third_crosses_wolf = i in (8, 9, 10, 11)

        parts.append('<g class="chord">')
        quality_class = "ok"

        if name == "equal temperament":
            label = "- ¹⁄₁₂"
            # label = "−1⁄12"
        elif name == "quarter-comma meantone":
            label = "+2 ¾" if fifth_crosses_wolf else "-¼"
            color = "crimson" if third_crosses_wolf else "darkgreen"
            quality_class = (
                "bad" if fifth_crosses_wolf else "poor" if third_crosses_wolf else "ok"
            )
            parts.append(
                f'  <line id="interval-{i}" stroke="{color}" '
                f'x1="{fmt(rx)}" y1="{fmt(ry)}" x2="{fmt(tx)}" y2="{fmt(ty)}" />'
            )
        elif name == "pythagorean tuning":
            label = "-¹²⁄₁₁" if fifth_crosses_wolf else "0"
            color = "crimson" if fifth_crosses_wolf else "darkgreen"
            quality_class = (
                "bad" if fifth_crosses_wolf else "poor" if third_crosses_wolf else "ok"
            )
            parts.append(
                f'  <line id="interval-{i}" stroke="{color}" '
                f'x1="{fmt(rx)}" y1="{fmt(ry)}" x2="{fmt(fx)}" y2="{fmt(fy)}" />'
            )

        parts.append(
            f'  <polygon class="{quality_class}" '
            f'points="{fmt(rx)},{fmt(ry)} '
            f"{fmt(tx)},{fmt(ty)} "
            f'{fmt(fx)},{fmt(fy)}"/>'
        )
        parts.append(f"</g>")
        parts.append(
            f'  <text x="{fmt(lx)}" y="{fmt(ly)}" fill="black" stroke="none">{label}</text>',
        )

    # Minute marks, every 6 degrees.
    for i in range(60):
        angle = 90 - 6 * i
        x1, y1 = point(angle, radius)
        x2, y2 = point(angle, radius * 0.95)

        parts.append(
            f'  <line x1="{fmt(x1)}" y1="{fmt(y1)}" x2="{fmt(x2)}" y2="{fmt(y2)}" />'
        )

    parts += [
        "</g>",
        '<circle cx="250" cy="250" r="3" fill="black"/>',
        f'<text x="250" y="475" font-family="serif" font-size="17" text-anchor="middle">{name}</text>',
        "</svg>",
    ]

    result = "\n".join(parts)

    if outputpath:
        Path(outputpath).write_text(result, encoding="utf-8")

    return result


def render_audio(
    midi: Path,
    tuning_config: Path | None,
    output_path: Path,
):
    exe = shutil.which("fluidsynth")
    if exe is None:
        raise RuntimeError("fluidsynth was not found on PATH")

    args = [
        exe,
        "-ni",
        "-T",
        "flac",
        "-r",
        "44100",
    ]

    if tuning_config is not None:
        args += ["-f", str(tuning_config)]

    args += ["-F", str(output_path), str(midi)]

    print("Rendering:", output_path)

    done = subprocess.run(args, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"FluidSynth failed:\n{done.stderr}")

    print("Created", output_path)


def make_handler(root: Path):
    lock = threading.Lock()

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(root), **kwargs)

        def end_headers(self) -> None:
            # applies to API responses and static files alike
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

    return Handler


def main() -> None:
    def write_tuning_config(scale, path):
        table = create_fluidsynth_tuning(
            scale,
            reference_note=69,
            chan=list(range(16)),
            bank=0,
            prog=list(range(128)),
        )
        path.write_text(table, encoding="utf-8")
        print("Created", path)

    # Quarter-comma meantone, with the wolf relocated to C#–Ab.
    meantone_scale = create_quarter_comma_meantone_scale(number_down_fifths=7)
    # wolf_ratio = Rational(128, 125)
    # meantone_scale[1] /= wolf_ratio
    # meantone_scale[6] /= wolf_ratio
    write_tuning_config(meantone_scale, Path("meantone.cfg"))

    # Standard Pythagorean scale.
    pythagorean_scale = create_pythagorean_scale(number_down_fifths=7)
    # pythagorean_comma = Rational(531441, 524288)
    # pythagorean_scale[2] *= pythagorean_comma
    # pythagorean_scale[7] *= pythagorean_comma
    write_tuning_config(pythagorean_scale, Path("pythagorean.cfg"))

    output = Path("html")
    output.mkdir(exist_ok=True)

    index = output / "index.html"
    index.write_text(
        r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Musical temperaments</title>
  <style>
    body {
      font-family: sans-serif;
      margin: 1.5rem;
    }
    aside {
      margin-bottom: 1.5rem;
    }
    main {
      display: flex;
      flex-wrap: wrap;
      gap: 1rem;
    }
    figure {
      flex: 1 1 300px;
      min-width: 0;
      margin: 0;
    }
    object {
      display: block;
      width: 100%;
      height: auto;
      aspect-ratio: 1;
    }
    figcaption {
      font-weight: bold;
      margin: 0.5rem 0;
    }
    audio {
      width: 100%;
    }
  </style>
</head>
<body>
  <aside>
    <img
      alt="Music score showing a sequence of chords"
      src="chords.preview.svg">
  </aside>

  <main>
    <figure class="temperament">
      <figcaption>Equal temperament</figcaption>
      <object class="circle" type="image/svg+xml"
              data="equal-temperament.svg"></object>
      <audio controls preload="none">
        <source src="equal-temperament.flac" type="audio/flac">
      </audio>
    </figure>

    <figure class="temperament">
      <figcaption>Quarter-comma meantone</figcaption>
      <object class="circle" type="image/svg+xml"
              data="quarter-comma-meantone.svg"></object>
      <audio controls preload="none">
        <source src="quarter-comma-meantone.flac" type="audio/flac">
      </audio>
    </figure>

    <figure class="temperament">
      <figcaption>Pythagorean tuning</figcaption>
      <object class="circle" type="image/svg+xml"
              data="pythagorean-tuning.svg"></object>
      <audio controls preload="none">
        <source src="pythagorean-tuning.flac" type="audio/flac">
      </audio>
    </figure>
  </main>

  <script>
    // Each chord occupies one quarter note followed by one quarter rest.
    // The MIDI tempo is quarter note = 90.
    const secondsPerChord = 60 / 90;

    document.querySelectorAll(".temperament").forEach(figure => {
      const audio = figure.querySelector("audio");
      const svgObject = figure.querySelector("object");

      let polygons = [];

      function hidePolygons() {
        polygons.forEach(p => p.style.opacity = 0);
      }

      function updatePolygon() {
        if (!polygons.length) return;

        const index = Math.floor(audio.currentTime / secondsPerChord);

        polygons.forEach((polygon, i) => {
          polygon.style.opacity =
            i === index && index < 12 ? 1 : 0;
        });
      }

      function connectSvg() {
        const doc = svgObject.contentDocument;
        if (!doc) return;

        polygons = Array.from(doc.getElementsByClassName("chord"));
        hidePolygons();
        updatePolygon();
      }

      if (svgObject.contentDocument?.documentElement) {
        connectSvg();
      } else {
        svgObject.addEventListener("load", connectSvg, { once: true });
      }

      audio.addEventListener("timeupdate", updatePolygon);
      audio.addEventListener("seeked", updatePolygon);
      audio.addEventListener("play", updatePolygon);
      audio.addEventListener("ended", hidePolygons);
    });
  </script>
</body>
</html>""",
        encoding="utf-8",
    )
    print("Created", str(index))

    chords = Path("chords.ly")
    chords.write_text(r"""\version "2.26.0"
\language "nederlands"
\paper { tagline = ##f }

midiArpeggio =
#(define-music-function (music) (ly:music?)
   (music-map
    (lambda (m)
      (if (music-is-of-type? m 'event-chord)
          (let* ((elements (ly:music-property m 'elements))
                 (notes (filter (lambda (e) (music-is-of-type? e 'note-event)) elements))
                 (sorted (sort notes
                               (lambda (a b)
                                 (ly:pitch<? (ly:music-property a 'pitch)
                                             (ly:music-property b 'pitch)))))
                 (n (length sorted)))
            (if (> n 1)
                (let* ((chord-dur (ly:music-property (car sorted) 'duration))
                       (chord-len (ly:duration->moment chord-dur))
                       (step-dur (ly:make-duration 5 0 1))
                       (step-len (ly:duration->moment step-dur))
                       (total-offset (ly:moment-mul step-len (ly:make-moment (1- n))))
                       (rem-len (ly:moment-sub chord-len total-offset))
                       (rem-dur (make-duration-of-length rem-len))
                       ;; All notes except the highest are rolled individually and tied
                       (lead-notes (list-head sorted (1- n)))
                       (rolled-steps
                        (map (lambda (note)
                               (make-music 'NoteEvent
                                           'pitch (ly:music-property note 'pitch)
                                           'duration step-dur
                                           'articulations (list (make-music 'TieEvent))))
                             lead-notes))
                       ;; Final event holds ALL pitches together so every tie resolves
                       (final-chord
                        (make-music 'EventChord
                                    'elements
                                    (map (lambda (note)
                                           (make-music 'NoteEvent
                                                       'pitch (ly:music-property note 'pitch)
                                                       'duration rem-dur))
                                         sorted))))
                  (make-music 'SequentialMusic
                              'elements
                              (list
                               (make-music 'PropertySet
                                           'symbol 'tieWaitForNote
                                           'value #t)
                               (make-music 'SequentialMusic
                                           'elements (append rolled-steps (list final-chord))))))
                m))
          m))
    (ly:music-deep-copy music)))

% music = { <as es>4 <es bes> <bes f> <f c> <c g> <g d> <d a> <a e> <e b> <b fis> <fis cis> <cis as> }
music = \chordmode { as4 es bes f c g d a e b fis cis }

\score {
  \new Staff {
    \music
  }
  \layout { }
}

\score {
  \new Staff {
    \set Staff.midiInstrument = "harpsichord"
    r16 \midiArpeggio \music
  }
  \midi { \tempo 4 = 90 }
}""")
    print("Created", str(chords))

    exe = shutil.which("lilypond")
    if exe is None:
        raise RuntimeError("lilypond was not found on PATH")
    else:
        print("Running", str(exe))

    done = subprocess.run(
        [
            exe,
            "-dno-print-pages",
            "-dpreview",
            "-dno-point-and-click",
            "-dbackend=svg",
            "-o",
            str(output / "chords"),
            str(chords),
        ],
        capture_output=True,
        text=True,
    )
    if done.returncode:
        raise RuntimeError(f"lilypond failed:\n{done.stderr}")
    else:
        print("Created", str(output / "chords.svg"))
        midi = output / "chords.midi"
        render_audio(midi, None, output / "equal-temperament.flac")
        render_audio(midi, Path("meantone.cfg"), output / "quarter-comma-meantone.flac")
        render_audio(midi, Path("pythagorean.cfg"), output / "pythagorean-tuning.flac")

    for temperament, name in TEMPERAMENTS:
        filename = name.lower().replace(" ", "-") + ".svg"
        circle_svg(temperament, name, output / filename)
        print("Created", str(output / filename))

    with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(output)) as httpd:
        url = f"http://127.0.0.1:{httpd.server_address[1]}"
        print(f"Serving on {url}  (Ctrl+C to stop)")
        webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print()
