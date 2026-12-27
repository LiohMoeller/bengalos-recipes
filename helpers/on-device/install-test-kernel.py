#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Copyright (C) 2026 Phosh.mobi e.V.
#
"""
Test a kernel package on BengalOS

Creates

- a UKI based on the unning image with the kernel, device tree and
  initrd modules replaced
- a system extension with all kernel modules

The created UKI only has a single boot attempt. If it fails the next boot
uses the image's kernel again.
"""

import argparse
import os
import pathlib
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator

import pefile  # type: ignore
import zstandard

NAME = "test-kernel"
EXTENSION = pathlib.Path("/var/lib/extensions") / NAME
COMPATIBLE = pathlib.Path("/proc/device-tree/compatible")
SECURE_BOOT = pathlib.Path(
    "/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
)
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"

Sections = dict[str, bytes]


def run(command: list, **kwargs) -> subprocess.CompletedProcess:
    print("+", " ".join(str(arg) for arg in command), flush=True)
    return subprocess.run(command, check=True, **kwargs)


def find_image_uki(uki_dir: pathlib.Path, os_release: dict[str, str]) -> pathlib.Path:
    """Find UKI that belongs to the running image"""
    name = re.escape(f"{os_release['IMAGE_ID']}_{os_release['IMAGE_VERSION']}")
    pattern = re.compile(name + r"(_[^+]+)?(\+[0-9-]+)?\.efi")
    ukis = [path for path in uki_dir.iterdir() if pattern.fullmatch(path.name)]
    if len(ukis) != 1:
        raise RuntimeError(f"Expected one UKI for the running image in {uki_dir}, got {ukis}")
    return ukis[0]


def read_uki(path: pathlib.Path) -> list[Sections]:
    """Get UKI's sections: base ones first, then those of each extra profile"""
    profiles: list[Sections] = [{}]
    with pefile.PE(str(path), fast_load=True) as pe:
        for section in pe.sections:
            name = section.Name.rstrip(b"\0").decode()
            data = section.get_data(length=section.Misc_VirtualSize)
            # The first profile is the main one, it uses the base sections
            if name == ".profile" and ".profile" in profiles[0]:
                profiles.append({})
            profiles[-1].setdefault(name, data)
    return profiles


def initrd_files(initrd: bytes) -> Iterator[str]:
    """List the files in an initrd made of multiple, maybe compressed, cpio archives"""
    # cpio only reads the first archive so feed them one by one
    while initrd := initrd.lstrip(b"\0"):
        if initrd.startswith(ZSTD_MAGIC):
            decompressor = zstandard.ZstdDecompressor().decompressobj()
            archive = decompressor.decompress(initrd)
            initrd = decompressor.unused_data
        else:
            # Only mkosi's last archive can be uncompressed
            archive, initrd = initrd, b""
        listing = run(["busybox", "cpio", "-t"], input=archive, stdout=subprocess.PIPE)
        yield from listing.stdout.decode().splitlines()


def depmod(root: pathlib.Path, kver: str) -> None:
    run(["depmod", "-b", root, "-m", "/usr/lib/modules", kver])


def module_name(path: str) -> str:
    return path.rsplit("/", 1)[-1].split(".ko", 1)[0].replace("-", "_")


def select_modules(modules_dir: pathlib.Path, names: set[str]) -> set[str]:
    """Get paths of the given modules and their dependencies"""
    deps = {}
    for line in (modules_dir / "modules.dep").read_text().splitlines():
        path, _, needs = line.partition(":")
        deps[path] = needs.split()
    selected = {path for path in deps if module_name(path) in names}
    # modules.dep has indirect dependencies too
    return selected.union(*(deps[path] for path in selected))


def find_devicetree(unpacked: pathlib.Path) -> pathlib.Path:
    """Find the device tree for this device. Like systemd-stub use the first compatible"""
    compatible = COMPATIBLE.read_bytes().split(b"\0")[0]
    # FDT_PROP, length and name offset followed by the value
    pattern = re.compile(rb"\0\0\0\x03.{8}" + re.escape(compatible) + rb"\0", re.DOTALL)
    dtbs = [dtb for dtb in unpacked.glob("usr/lib/linux-image-*/**/*.dtb")
            if pattern.search(dtb.read_bytes())]
    if len(dtbs) != 1:
        raise RuntimeError(f"Expected one device tree for {compatible.decode()}, got {dtbs}")
    return dtbs[0]


def build_modules_initrd(modules_dir: pathlib.Path, image: Sections,
                         work: pathlib.Path) -> pathlib.Path:
    """Build an initrd with the same modules the image's initrd has"""
    names = {module_name(path) for path in initrd_files(image[".initrd"])
             if re.search(r"\.ko(\.\w+)?$", path)}
    if not names:
        raise RuntimeError("Found no modules in the image's initrd")
    # What's built into the image's kernel can be a module in the test kernel
    builtin = pathlib.Path("/usr/lib/modules") / image[".uname"].decode() / "modules.builtin"
    names |= {module_name(path) for path in builtin.read_text().splitlines()}
    kver = modules_dir.name
    root = work / "initrd"
    target = root / "usr/lib/modules" / kver
    target.mkdir(parents=True)
    modules = select_modules(modules_dir, names)
    print(f"Adding {len(modules)} modules to the initrd")
    for module in modules:
        (target / module).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(modules_dir / module, target / module)
    for path in modules_dir.glob("modules.builtin*"):
        shutil.copy2(path, target)
    shutil.copy2(modules_dir / "modules.order", target)
    depmod(root, kver)

    files = "\n".join(str(path.relative_to(root)) for path in sorted(root.rglob("*")))
    output = work / "modules.cpio"
    with output.open("wb") as archive:
        run(["busybox", "cpio", "-o", "-H", "newc"], cwd=root,
            input=files.encode(), stdout=archive)
    return output


def build_uki(profiles: list[Sections], kver: str, unpacked: pathlib.Path,
              modules_initrd: pathlib.Path, extra_cmdline: str,
              work: pathlib.Path) -> pathlib.Path:
    """Build a UKI reusing everything but the kernel bits"""
    base = profiles[0]

    def section(name: str, data: bytes) -> pathlib.Path:
        path = work / name
        path.write_bytes(data)
        return path

    def cmdline(sections: Sections) -> bytes:
        # The section is NUL terminated, anything after that would be ignored
        return sections[".cmdline"].rstrip(b"\0") + f" {extra_cmdline}".rstrip().encode()

    os_release = re.sub(rb'^PRETTY_NAME="?(.*?)"?$',
                        rb'PRETTY_NAME="\1 (%s)"' % kver.encode(),
                        base[".osrel"], flags=re.MULTILINE)
    output = work / f"{NAME}.efi"
    command = ["ukify", "build", "--output", output,
               "--linux", unpacked / "boot" / f"vmlinuz-{kver}",
               "--uname", kver,
               "--os-release", f"@{section('osrel', os_release)}",
               "--cmdline", f"@{section('cmdline', cmdline(base))}",
               "--initrd", section("image.initrd", base[".initrd"]),
               "--initrd", modules_initrd]
    if ".splash" in base:
        command += ["--splash", section("splash", base[".splash"])]
    if ".ucode" in base:
        command += ["--microcode", section("ucode", base[".ucode"])]
    if ".dtb" in base or ".dtbauto" in base:
        command += ["--devicetree", find_devicetree(unpacked)]
    for index, profile in enumerate(profiles[1:]):
        path = work / f"profile{index}.efi"
        run(["ukify", "build", "--output", path,
             "--profile", f"@{section('profile', profile['.profile'])}",
             "--cmdline", f"@{section('profile-cmdline', cmdline(profile))}"])
        command += ["--join-profile", path]
    run(command)
    return output


def remove(uki_dir: pathlib.Path) -> None:
    # Remove the UKI first so it can't be booted without its modules
    for uki in uki_dir.glob(f"{NAME}*"):
        uki.unlink()
    os.sync()
    if EXTENSION.exists():
        shutil.rmtree(EXTENSION)


def install(debs: list[pathlib.Path], extra_cmdline: str, uki_dir: pathlib.Path) -> None:
    if SECURE_BOOT.exists() and SECURE_BOOT.read_bytes()[-1] == 1:
        raise RuntimeError("Secure boot is enabled, can't boot unsigned kernels")

    packages = [subprocess.run(["dpkg-deb", "--field", deb, "Package"], check=True, text=True,
                               stdout=subprocess.PIPE).stdout.strip() for deb in debs]
    if len(packages) != len(set(packages)):
        raise RuntimeError(f"Got multiple versions of the same package: {packages}")

    os_release = platform.freedesktop_os_release()
    image_uki = find_image_uki(uki_dir, os_release)
    print(f"Using {image_uki} as base")
    profiles = read_uki(image_uki)

    # Same file system as the extension so we can move things in place
    with tempfile.TemporaryDirectory(prefix=f"{NAME}-", dir="/var/lib") as tmpdir:
        work = pathlib.Path(tmpdir)
        unpacked = work / "unpacked"
        for deb in debs:
            run(["dpkg-deb", "--extract", deb, unpacked])

        modules_dirs = [*unpacked.glob("lib/modules/*"), *unpacked.glob("usr/lib/modules/*")]
        if len(modules_dirs) != 1:
            raise RuntimeError(f"Expected modules for one kernel, got {modules_dirs}")
        kver = modules_dirs[0].name
        if kver == profiles[0][".uname"].decode():
            # The extension's modules would replace those of the image's kernel
            raise RuntimeError(f"The image uses {kver} too, build with e.g. LOCALVERSION=-test")

        extension = work / "extension"
        modules_dir = extension / "usr/lib/modules" / kver
        modules_dir.parent.mkdir(parents=True)
        modules_dirs[0].rename(modules_dir)
        depmod(extension, kver)
        release = extension / "usr/lib/extension-release.d" / f"extension-release.{NAME}"
        release.parent.mkdir()
        release.write_text(f"ID={os_release['ID']}\nVERSION_ID={os_release['VERSION_ID']}\n")

        modules_initrd = build_modules_initrd(modules_dir, profiles[0], work)
        uki = build_uki(profiles, kver, unpacked, modules_initrd, extra_cmdline, work)

        remove(uki_dir)
        # Not merged until the next boot, so a running test kernel can't load
        # modules of the new one.
        EXTENSION.parent.mkdir(exist_ok=True)
        extension.rename(EXTENSION)
        # systemd-boot ignores this until it ends in .efi
        partial = uki_dir / f"{NAME}.partial"
        shutil.copyfile(uki, partial)
        os.sync()
        partial.rename(uki_dir / f"{NAME}+1.efi")
        os.sync()

    print(f"\nInstalled {kver}, reboot to test it. To get rid of it run: {sys.argv[0]} --remove")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--remove", action="store_true", help="Remove the test kernel")
    parser.add_argument("--cmdline", metavar="OPTIONS", default="",
                        help="Options to append to the image's kernel command line")
    parser.add_argument("debs", metavar="DEB", nargs="*", type=pathlib.Path,
                        help="Kernel package(s)")
    args = parser.parse_args()
    if args.remove == bool(args.debs):
        parser.error("Need either kernel packages or --remove")
    if os.geteuid() != 0:
        parser.error("Must be run as root")

    # sudo and run0 keep the user's umask
    os.umask(0o022)
    boot = subprocess.run(["bootctl", "--print-boot-path"], check=True, text=True,
                          stdout=subprocess.PIPE).stdout.strip()
    uki_dir = pathlib.Path(boot) / "EFI/Linux"
    if args.remove:
        remove(uki_dir)
        print("Removed the test kernel, reboot to use the image's kernel")
    else:
        install(args.debs, args.cmdline, uki_dir)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
