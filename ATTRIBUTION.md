# Source attribution

The expanded reference corpus contains 86 public catalog boards and a larger
local-only validation set. Each board's exact revision, URL, license and
content hash is recorded in `src/kicad_scene_reference/data/sources.json` and
in its `summary.json`. The table below lists the initial public families; the
registry is authoritative for the complete set.

| Source | License | Attribution |
|---|---|---|
| Arduino Uno Rev3e CAD files | CC BY-SA 4.0 | Arduino Uno Rev3e CAD files, Arduino |
| Antmicro Qomu development board | CC BY-SA 4.0 | Antmicro Qomu development board |
| Antmicro Jetson Nano baseboard | Apache-2.0 | Antmicro Jetson Nano/TX2 NX/Xavier NX baseboard |
| Antmicro ICT baseboard | Apache-2.0 | Antmicro ICT baseboard |
| Antmicro environment sensor | Apache-2.0 | Antmicro environment sensor |
| Antmicro Jetson Orin storage expansion | Apache-2.0 | Antmicro Jetson Orin storage expansion |
| Antmicro HDMI/MIPI bridge | Apache-2.0 | Antmicro HDMI/MIPI bridge |
| Olimex iCE40HX1K-EVB | Apache-2.0 | Olimex iCE40HX1K-EVB Rev B |
| Olimex BB-PWR-8009 | Apache-2.0 | Olimex BB-PWR-8009 Rev A |
| Additional Antmicro boards | Apache-2.0 / CC-BY-SA-4.0 | Antmicro open hardware projects |
| Additional Olimex boards | Apache-2.0 / MIT / GPL-3.0 | Olimex open hardware projects |

CC BY-SA 4.0: https://creativecommons.org/licenses/by-sa/4.0/

Apache-2.0: https://www.apache.org/licenses/LICENSE-2.0

ST MB1381B is recorded as a restricted local validation target. Its vendor
files and derived geometry are not included in this repository or in any
public catalog build.

The repository source code is MIT. Generated board artifacts inherit the
upstream board license and must retain this attribution.
