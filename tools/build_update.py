#!/usr/bin/env python3
"""Builds the PixInsight update repository in updates/.

Creates the package zip (the script placed at src/scripts/SubExposureCalculator/,
which PixInsight extracts into its installation folder) and writes updates.xri
with the matching SHA-1 checksum.

A release signed with a Certified PixInsight Developer identity takes two
signatures, both made in PixInsight with the CodeSign script on the
developer's own computer. The private key never comes near this repository.

  1. python3 tools/build_update.py --stage
       copies the script to release/SubExposureCalculator/. Run CodeSign on
       that copy (no entitlements). It writes SubExposureCalculator.xsgn next
       to it. The copy is signed rather than src/ so that editing the script
       later can never leave an invalid signature next to the working copy.
  2. python3 tools/build_update.py
       builds the package. The signature is added to it when it belongs to the
       current script: the staged copy must be byte for byte the script in
       src/, because a signature is only valid for exactly the files it was
       made from. Without a signature the package is built unsigned.
  3. Run CodeSign on updates/updates.xri. It holds the package checksum, so it
       must be signed last and again after every build.

Usage:  python3 tools/build_update.py --stage    (prepare the script for signing)
        python3 tools/build_update.py            (build, release date = today)
        python3 tools/build_update.py 20261111   (build, explicit release date)
"""
import datetime
import glob
import hashlib
import os
import re
import shutil
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "src", "SubExposureCalculator.js")
OUT = os.path.join(ROOT, "updates")
STAGE = os.path.join(ROOT, "release", "SubExposureCalculator")
STAGED_SCRIPT = os.path.join(STAGE, "SubExposureCalculator.js")
STAGED_SIGNATURE = os.path.join(STAGE, "SubExposureCalculator.xsgn")
INSTALL_DIR = "src/scripts/SubExposureCalculator/"
INSTALL_PATH = INSTALL_DIR + "SubExposureCalculator.js"
INSTALL_SIGNATURE = INSTALL_DIR + "SubExposureCalculator.xsgn"


def fail(message):
    print("ERROR: " + message)
    sys.exit(1)


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


if sys.argv[1:] == ["--stage"]:
    os.makedirs(STAGE, exist_ok=True)
    for old in glob.glob(os.path.join(STAGE, "*")):
        os.remove(old)   # a signature from an earlier script must not survive
    shutil.copyfile(SCRIPT, STAGED_SCRIPT)
    print("Staged the script for signing:")
    print("   " + STAGED_SCRIPT)
    print("In PixInsight run the CodeSign script on that file, with your keys file and password and")
    print("no entitlements. It writes SubExposureCalculator.xsgn next to it. Then run")
    print("   python3 tools/build_update.py")
    sys.exit(0)

source = read_bytes(SCRIPT)
version = re.search(r'var SEC_VERSION = "([^"]+)"', source.decode("utf-8")).group(1)
date = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().strftime("%Y%m%d")
if not re.fullmatch(r"\d{8}", date):
    fail("the release date must be eight digits, for example 20261111")
package = "SubExposureCalculator-%s-%s.zip" % (version, date)

# ---- the script signature, if there is one for this script -------------------
signature = None
signer = None
if os.path.exists(STAGED_SIGNATURE):
    if not os.path.exists(STAGED_SCRIPT):
        fail("release/ holds a signature but not the script it was made for. Run --stage again.")
    if read_bytes(STAGED_SCRIPT) != source:
        fail("src/SubExposureCalculator.js has changed since release/ was staged, so the signature "
             "there no longer fits it. Run --stage, sign the new copy with CodeSign, then build again.")
    signature = read_bytes(STAGED_SIGNATURE)
    try:
        element = ET.fromstring(signature).find(".//{*}Signature")
        signer = element.get("developerId")
        stamp = element.findtext("{*}Timestamp")
    except (ET.ParseError, AttributeError):
        fail("release/SubExposureCalculator/SubExposureCalculator.xsgn is not a PixInsight signature file.")
    if not signer:
        fail("the signature file names no developer.")

os.makedirs(OUT, exist_ok=True)
for old in glob.glob(os.path.join(OUT, "SubExposureCalculator-*.zip")):
    os.remove(old)

# Fixed timestamp so the same input always gives the same checksum.
stamp_tuple = (int(date[:4]), int(date[4:6]), int(date[6:8]), 0, 0, 0)


def entry(name):
    info = zipfile.ZipInfo(name, date_time=stamp_tuple)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    return info


with zipfile.ZipFile(os.path.join(OUT, package), "w") as z:
    z.writestr(entry(INSTALL_PATH), source)
    if signature is not None:
        z.writestr(entry(INSTALL_SIGNATURE), signature)

sha1 = hashlib.sha1(read_bytes(os.path.join(OUT, package))).hexdigest()

xri = """<?xml version="1.0" encoding="UTF-8"?>
<xri version="1.0">
   <description>
      <p>
         SubExposureCalculator by Bastiaan Meelberg: sky-limited sub-exposure times
         from your own raw frames. https://github.com/grebleem/SubExposureCalculator
      </p>
   </description>
   <platform os="all" arch="noarch" version="1.8.8:9.9.9">
      <package fileName="%(package)s" sha1="%(sha1)s" type="script" releaseDate="%(date)s">
         <title>
            SubExposureCalculator script version %(version)s
         </title>
         <remove>
            %(install)s
         </remove>
         <description>
            <p>
               Measures read noise, conversion gain and sky background from raw bias,
               flat and light frames, and calculates the sub-exposure time needed to
               make read noise insignificant. Works for mono and one-shot-colour cameras.
            </p>
            <p>
               After installation the script is available at
               SCRIPT &gt; Utilities &gt; SubExposureCalculator.
            </p>
            <p>
               Copyright (c) 2026 Bastiaan Meelberg. Released under the MIT License.
            </p>
         </description>
      </package>
   </platform>
</xri>
""" % {"package": package, "sha1": sha1, "date": date, "version": version, "install": INSTALL_PATH}
with open(os.path.join(OUT, "updates.xri"), "w", encoding="utf-8") as f:
    f.write(xri)

print("Built", package, "sha1", sha1)
if signature is not None:
    print("The package contains the script signature (signed by %s, %s)." % (signer, stamp))
else:
    print("The package has NO script signature (it is built unsigned).")
print("updates.xri is NOT signed. For a signed release, run CodeSign on updates/updates.xri now,")
print("then python3 tools/check_update.py, then commit.")
