# Device Maintainers

Each supported BengalOS device has at least two (ideally more) maintainers that care about the
functionality. When still fresh, we might run with a single maintainer temporarily. We only
publish images for supported devices on <https://bengalos.phosh.mobi>.

## Phones

We consider a phone supported when it has

- [ ] Display panel / touch
- [ ] Suspend/Resume
- [ ] GPU acceleration
- [ ] Earpiece and speaker Audio
- [ ] Call audio
- [ ] Bluetooth A2DP profile support
- [ ] Front- and back cameras
- [ ] Haptic
- [ ] Camera flash (if present)
- [ ] Status LED (if present)
- [ ] SD Card (if present)

only then should we mention it in the device's docs as supported and
mention it in the image downloads.

## Supported Devices

These devices support the above features and have maintainers:

### Google Pixel 3

  - David Heidelberg (@dh)
  - [<NEEDS_MAINTAINER>](https://salsa.debian.org/BengalOS-team/bengalos-recipes/-/work_items/47)

### Google Pixel 3a

  - Chris Vogel (@ChriChri)
  - Guido Günther (@agx)

### OnePlus 6

  - Manuel Traut (@manut)
  - [<NEEDS_MAINTAINER>](https://salsa.debian.org/BengalOS-team/bengalos-recipes/-/work_items/41)

### SHIFT6mq

  - David Heidelberg (@dh)
  - Guido Günther (@agx)

## Unsupported Devices

For devices that need a bit more work or a maintainer to become supported, see
[here](https://salsa.debian.org/BengalOS-team/bengalos-recipes/-/work_items/66).
We appreciate any help to make those officially supported.
