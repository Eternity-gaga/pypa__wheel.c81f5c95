from __future__ import annotations

import email.policy
import os.path
import re
from email.generator import BytesGenerator
from email.parser import BytesParser

from wheel.cli import WheelError
from wheel.wheelfile import WheelFile

DIST_INFO_RE = re.compile(r"^(?P<namever>(?P<name>.+?)-(?P<ver>\d.*?))\.dist-info$")


def pack(directory: str, dest_dir: str, build_number: (str | None)) ->None:
    """Repack a previously unpacked wheel directory into a new wheel file.

    The .dist-info/WHEEL file must contain one or more tags so that the target
    wheel file name can be determined.

    :param directory: The unpacked wheel directory
    :param dest_dir: Destination directory (defaults to the current directory)
    """
    # Find the .dist-info directory
    dist_info_dirs = [
        d for d in os.listdir(directory)
        if os.path.isdir(os.path.join(directory, d)) and DIST_INFO_RE.match(d)
    ]
    if not dist_info_dirs:
        raise WheelError(f"No .dist-info directory found in {directory}")
    if len(dist_info_dirs) > 1:
        raise WheelError(f"Multiple .dist-info directories found in {directory}")
    
    dist_info_dir = dist_info_dirs[0]
    match = DIST_INFO_RE.match(dist_info_dir)
    if not match:
        raise WheelError(f"Invalid .dist-info directory name: {dist_info_dir}")
    
    namever = match.group("namever")
    wheel_path = os.path.join(directory, dist_info_dir, "WHEEL")
    
    if not os.path.exists(wheel_path):
        raise WheelError(f"No WHEEL file found in {dist_info_dir}")
    
    # Parse the WHEEL file to get tags
    with open(wheel_path, "rb") as f:
        policy = email.policy.compat32
        wheel_data = BytesParser(policy=policy).parse(f)
    
    tags = []
    for tag in wheel_data.get_all("Tag", []):
        tags.extend(t.strip() for t in tag.split(",") if t.strip())
    
    if not tags:
        raise WheelError(f"No tags found in {wheel_path}")
    
    # Compute the tagline and create the wheel filename
    tagline = compute_tagline(tags)
    if build_number:
        filename = f"{namever}-{build_number}-{tagline}.whl"
    else:
        filename = f"{namever}-{tagline}.whl"
    
    # Create the wheel file and add all files from the directory
    os.makedirs(dest_dir, exist_ok=True)
    wheel_path = os.path.join(dest_dir, filename)
    
    with WheelFile(wheel_path, "w") as wf:
        for root, dirs, files in os.walk(directory):
            for file in files:
                path = os.path.join(root, file)
                relpath = os.path.relpath(path, directory)
                wf.write(path, relpath)


def compute_tagline(tags: list[str]) -> str:
    """Compute a tagline from a list of tags.

    :param tags: A list of tags
    :return: A tagline
    """
    impls = sorted({tag.split("-")[0] for tag in tags})
    abivers = sorted({tag.split("-")[1] for tag in tags})
    platforms = sorted({tag.split("-")[2] for tag in tags})
    return "-".join([".".join(impls), ".".join(abivers), ".".join(platforms)])
