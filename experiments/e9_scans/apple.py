"""Reads each picture of a folder with the text recognition of macOS. Writes one JSON.

Usage: python apple.py FOLDER OUT.json [LANGUAGE ...]
Run in an environment of its own with `ocrmac` (MIT), which brings the bindings used here. Its own
call waits for the neural chip and never came back on this Mac, so this asks for the processor only.
"""

import json
import sys
import time
from pathlib import Path

import Quartz
import Vision
from Foundation import NSURL


def read(file, languages):
    source = Quartz.CGImageSourceCreateWithURL(NSURL.fileURLWithPath_(str(file)), None)
    image = Quartz.CGImageSourceCreateImageAtIndex(source, 0, None)
    asked = Vision.VNRecognizeTextRequest.alloc().init()
    asked.setRecognitionLevel_(0)  # Accurate.
    asked.setRecognitionLanguages_(languages)
    asked.setUsesLanguageCorrection_(False)
    asked.setUsesCPUOnly_(True)
    made = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(image, None)
    done, problem = made.performRequests_error_([asked], None)
    if not done:
        raise SystemExit(str(problem))
    for one in asked.results() or []:
        best, box = one.topCandidates_(1)[0], one.boundingBox()
        yield [best.string(), float(best.confidence()),
               [box.origin.x, box.origin.y, box.size.width, box.size.height]]


made = {}
for file in sorted(Path(sys.argv[1]).glob("*.png")):
    start = time.time()
    found = list(read(file, sys.argv[3:] or ["en-US"]))
    made[file.name] = {"s": time.time() - start, "found": found}
Path(sys.argv[2]).write_text(json.dumps(made, ensure_ascii=False))
