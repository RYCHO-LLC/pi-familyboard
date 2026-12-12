# Family Board: project summary

The Family Board took 2 days and 5 hours to build over one weekend, through 7 phases and 41 steps, with about 8,100 lines of code and 92 passing tests. It took about 300 messages and roughly 353 million tokens. It cost about $285: $175 for the Raspberry Pi 5 (8 GB), $5 for the fan, $100 for the monitor kit and $5 for Google's Nest access, while Google Maps, TomTom, the weather and the maps are free, and the Signal bot runs on the Claude API for about 10 cents a month. Its environmental cost is roughly 30–50 kg of CO₂ a year (about the same as burning 3–6 gallons of gasoline), mostly the screen's electricity, plus a one-time 2–8 kg (under 1 gallon) for building it with Claude.

**Wi-Fi fix (2026-12-09):** the board kept losing its Wi-Fi because the mesh router moved it every few minutes to a router radio that never let it in, which knocked out the Signal bot, the Nest and the cameras until the Pi was unplugged. The Pi is now pinned to the strong radio next to it, a self-heal resets the Wi-Fi or restarts the Pi by itself if the connection ever dies again, and the Pi keeps its logs so any future problem can be traced.

**Always-on fix (2026-12-11):** the board started turning itself off and on about every 20 minutes. The pinned router radio had started refusing the Pi, and the self-heal answered every outage with a reboot that never helped. Network trouble now only resets the Wi-Fi, the Pi uses the router's sturdier 2.4 GHz radio, and the screen stays on day and night with no power saver.

_Written 2026-12-06, updated 2026-12-11. Energy and CO₂ figures are estimates (about 8–12 W average draw, US grid average, about 8.9 kg CO₂ per gallon of gasoline burned)._
