`yolo_uno.json` is the PlatformIO board definition of the OhStem YoloUNO (ESP32-S3-N16R8) taken from
the lecturer's starter project https://github.com/nhanksd85/YoloUNO_PlatformIO (folder `boards/`),
unchanged, as used in the course labs. It is committed so that `pio run -e yolo_uno` (and CI) works
without a copy step. If you prefer the generic board: `pio run -e esp32s3`.

Credit: the board file and the course starter code belong to the course lecturer; keep this note
in the report's "reused material" list.
