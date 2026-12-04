# Boot splash

The picture the CardputerZero's firmware shows from power-on until Linux's LCD
driver loads (about 14 s), drawn with flipkit.

```
scp user@cardputer:/boot/firmware/CardputerZero_splash_custom.bin m5-original.bin   # M5's, once
python3 make.py                      # -> splash.bin + preview.png
scp splash.bin user@cardputer:/tmp/ && ssh user@cardputer \
  'sudo cp /tmp/splash.bin /boot/firmware/CardputerZero_splash_custom.bin'
```

Only the pixel bytes of M5's file are replaced; its panel setup commands stay.
`m5-original.bin` is M5Stack's file and isn't in this repo: copy it from your
device first (keep a backup there too). `styles.py` has the other designs
that were tried; `styles-sheet.png` shows them.
