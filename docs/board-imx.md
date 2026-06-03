# IMX based devices

Supported devices

- Librem 5 devkit

## Librem 5 devkit

The Librem 5 devkit uses the generic arm64 image.

### Flashing U-Boot

First we need to flash U-Boot to the boot 0 hardware partition:
Flash image via `uuu`.

```sh
sudo apt install uuu
cd helpers/imx
# TODO: Add u-boot to files/
uuu librem5-devkit-flash-u-boot.lst
```

### Flash the BengalOS Image

After flashing U-boot to the board we can flash the image:

```sh
cd helpers/imx
mkdir files/
ln -s path/to/BengalOS_0.0.20260602.1.raw files/image.raw
ln -s path/to/BengalOS_0.0.20260602.1.raw.bmap files/image.raw.bmap
uuu librem5-devkit-flash-image.lst
```
