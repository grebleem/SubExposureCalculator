#!/usr/bin/env python3
"""Checks that updates/updates.xri and the package zips agree.

For every <package> in updates.xri it verifies that the file named by fileName
exists next to updates.xri and that its SHA-1 matches the sha1 attribute. A
mismatch breaks installation for every user, so run this after building and
before committing. The GitHub Pages workflow runs it before publishing.

It also looks inside each package:
  - the script in the package must be the script in src/ (only when checking
    the default updates/ folder), so a package that was not rebuilt after the
    script changed is caught;
  - a script signature in the package must be a well formed PixInsight
    signature file, and when updates.xri is signed too, both must name the
    same developer.

It cannot check that a signature is valid: that needs the developer's public
key and PixInsight itself. PixInsight shows the result in the update dialog as
"Verified. Certified developer: ..." when the repository is added.

Usage:  python3 tools/check_update.py            (checks updates/)
        python3 tools/check_update.py some/dir   (checks another folder)

Exit status 0 when everything matches, 1 otherwise.
"""
import hashlib
import os
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
default = len(sys.argv) <= 1
folder = sys.argv[1] if not default else os.path.join(ROOT, "updates")
xri_path = os.path.join(folder, "updates.xri")
SCRIPT_IN_PACKAGE = "src/scripts/SubExposureCalculator/SubExposureCalculator.js"
SIGNATURE_IN_PACKAGE = "src/scripts/SubExposureCalculator/SubExposureCalculator.xsgn"

problems = []

# A signed repository is the xri document followed by a <Signature> element
# that PixInsight appends after the closing </xri>. That is not one XML
# document, so the two parts are read separately.
try:
    with open(xri_path, encoding="utf-8") as f:
        text = f.read()
    end = text.rfind("</xri>")
    if end < 0:
        raise ValueError("there is no closing </xri>")
    end += len("</xri>")
    root = ET.fromstring(text[:end])
    tail = text[end:].strip()
    appended = ET.fromstring("<appended>" + tail + "</appended>") if tail else None
except (OSError, ValueError, ET.ParseError) as error:
    print("Cannot read %s: %s" % (xri_path, error))
    sys.exit(1)

repository_signer = None
repository_stamp = None
if appended is not None:
    signature = appended.find("Signature")
    if signature is None or len(appended) != 1:
        problems.append("updates.xri has content after </xri> that is not a single Signature element")
    else:
        repository_signer = signature.get("developerId")
        repository_stamp = signature.get("timestamp")
        if not repository_signer or not (signature.text or "").strip():
            problems.append("the Signature element of updates.xri is incomplete")
            repository_signer = None

referenced = set()
packages = root.findall(".//package")
if not packages:
    problems.append("updates.xri declares no packages")

for package in packages:
    name = package.get("fileName", "")
    expected = (package.get("sha1") or "").lower()
    if not name or os.path.basename(name) != name:
        problems.append("fileName %r must be a plain file name" % name)
        continue
    referenced.add(name)
    path = os.path.join(folder, name)
    if not os.path.isfile(path):
        problems.append("%s is declared but missing" % name)
        continue
    with open(path, "rb") as f:
        actual = hashlib.sha1(f.read()).hexdigest()
    if actual != expected:
        problems.append("%s sha1 is %s but updates.xri says %s" % (name, actual, expected))
        continue
    print("OK  %s  sha1 %s" % (name, actual))

    # ---- inside the package -------------------------------------------------
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if SCRIPT_IN_PACKAGE not in names:
                problems.append("%s does not contain %s" % (name, SCRIPT_IN_PACKAGE))
                continue
            script = z.read(SCRIPT_IN_PACKAGE)
            signed_by = None
            if SIGNATURE_IN_PACKAGE in names:
                try:
                    element = ET.fromstring(z.read(SIGNATURE_IN_PACKAGE)).find(".//{*}Signature")
                    signed_by = element.get("developerId")
                    stamp = element.findtext("{*}Timestamp")
                    if not signed_by or not element.findtext("{*}CodeSignature"):
                        raise AttributeError
                except (ET.ParseError, AttributeError):
                    problems.append("%s: %s is not a PixInsight signature file" % (name, SIGNATURE_IN_PACKAGE))
                    signed_by = None
    except zipfile.BadZipFile:
        problems.append("%s is not a zip archive" % name)
        continue

    if default:
        src = os.path.join(ROOT, "src", "SubExposureCalculator.js")
        with open(src, "rb") as f:
            if f.read() != script:
                problems.append("the script in %s is not the script in src/. Run tools/build_update.py "
                                "again (and sign again if you sign releases)." % name)
            else:
                print("OK  the script in the package is src/SubExposureCalculator.js")

    if signed_by:
        print("Note: the package carries a script signature by %s (%s)" % (signed_by, stamp))
        if repository_signer and repository_signer != signed_by:
            problems.append("the script is signed by %s but updates.xri by %s" % (signed_by, repository_signer))
    else:
        print("Note: the package has no script signature")
        if repository_signer:
            print("Note: updates.xri is signed but the script is not. That works, but it is probably not intended.")

for name in sorted(os.listdir(folder)):
    if name.endswith(".zip") and name not in referenced:
        print("Note: %s is not referenced by updates.xri" % name)

if repository_signer is None:
    print("Note: updates.xri is unsigned")
else:
    print("Note: updates.xri is signed by %s (%s)" % (repository_signer, repository_stamp))

if problems:
    for problem in problems:
        print("ERROR: " + problem)
    sys.exit(1)
