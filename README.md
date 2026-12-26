<p align="center"><img src="docs/icon.png" width="128" alt="Task Manager icon"></p>

<h1 align="center">Task Manager for Termux</h1>

<p align="center">
<b>Which app is eating my battery, and why?</b><br>
A native-looking Android task manager in plain Python. It sees every process down to root, shows who holds a wake lock,<br>
and tells you what drained the battery since you last looked.
</p>

<p align="center">
<img src="https://img.shields.io/badge/tested%20on-Android%2015-34D399" alt="Tested on Android 15">
<img src="https://img.shields.io/badge/Python-Termux%3AGUI-5B9DFF" alt="Python and Termux:GUI">
<img src="https://img.shields.io/badge/root-optional-A78BFA" alt="Root is optional">
<img src="https://img.shields.io/badge/background%20service-none-2DD4BF" alt="No background service">
</p>

![Apps, drain report and details](docs/hero.png)

<p align="center"><sub>Real screens from a phone, filled with invented apps and numbers from the built-in demo.</sub></p>

## The question other task managers do not answer

A CPU percentage does not tell you what an app costs. One second on a big core at 2.8 GHz uses many times the energy of one second on a
small core at 300 MHz. An app that uses no CPU at all can still empty the battery by keeping the phone awake all night.

This one works in **mA and mAh**. It takes the CPU time of each app *per frequency*, multiplies it by the power profile the vendor shipped
with the phone, and matches the result with the current that really leaves the battery.

## What you get

| Page | What it shows |
|---|---|
| **Apps** | One row per app: battery share, CPU, RAM, a load level, and a wake lock badge. Sort by battery, CPU, RAM, wake lock or name |
| **Processes** | Every single process with PID, threads and memory |
| **Battery** | Average use per app, split into CPU, screen, wake locks, sensors and camera |
| **Log** | The drain report since your last visit, and an event log |
| **Details** | Score, reasons in plain words, advice, Force stop, App info, and a stop button per process |

## Wake locks you can trust

Every app carries one of four badges:

| Badge | Meaning |
|---|---|
| `WAKE LOCK` | Holds the CPU awake right now |
| `SCREEN LOCK` | Keeps the screen on right now |
| `RECENT LOCK` | Let go of a wake lock within the last two minutes |
| `NO WAKE LOCK` | Checked, and there is none |

No single place in Android knows all of them, so four sources are combined: the power manager, its acquire and release log, native locks of
system daemons, and kernel locks taken by root scripts. Jobs and syncs run in the name of Android; here they count for the app that asked
for them. Without root nobody can know, so no badge is shown instead of a wrong one.

## The drain analyzer

<img align="right" src="docs/drain.png" width="300" alt="Drain report">

Open the **Log** page and you see what happened since you last opened the app: the battery curve, screen on and off time, how long the phone
was awake with the screen dark, and a list with the suspects on top.

**Nothing runs in the background for this.** Android keeps its own battery diary. The app stores a snapshot of the counters when you open it
and compares it with the next one.

How an app is judged:

1. **Energy.** CPU time per frequency, time kept awake, mobile radio and GPS, all in mAh.
2. **Only what happens behind your back.** Energy used with the screen off counts, and all of it if you never opened the app. An hour of
   gaming is marked `YOUR USE`, not a drain.
3. **Per hour.** The result is turned into percent of the battery per hour, so a short and a long period can be compared.
4. **Extra points** for keeping the phone awake, for waking it often, and for using at least twice as much as the same app usually does.
5. **Verdict.** A score from 0 to 100: `FINE`, `WATCH` from 25, `DRAINER` from 50, with the causes and one sentence of advice.

The **event log** keeps earlier reports, the longest stretches in which the phone stayed awake (and who was behind them), wake locks that
would not go away, and the apps you stopped.

<br clear="right">

| Event log | Battery | Light theme |
|---|---|---|
| ![Event log](docs/events.png) | ![Battery page](docs/battery.png) | ![Light theme](docs/light.png) |

## Install

You need [Termux](https://f-droid.org/packages/com.termux/) and [Termux:GUI](https://f-droid.org/packages/com.termux.gui/).
[Termux:Widget](https://f-droid.org/packages/com.termux.widget/) puts the icon on your home screen. Take all of them from the same source,
because Android only lets them talk to each other when their signatures match.

```sh
pkg install git python python-pillow && pip install termuxgui
git clone https://github.com/richardyusan/cc-toolbox-taskmanager
cd cc-toolbox-taskmanager && bash install.sh
```

Then add a Termux:Widget and choose **Task Manager**, or start it from the shell:

```sh
bash ~/.shortcuts/tasks/"Task Manager.sh"
```

Just want to look around? The demo needs no root and leaves your settings alone:

```sh
bash demo/run.sh            # or: bash demo/run.sh light
```

`bash install.sh --uninstall` removes everything again.

### As an APK, without Termux

[`android/`](android) turns the same Python code into a normal app for arm64 phones with Android 8 or newer. It brings its own Python, so neither
Termux nor Termux:GUI is needed. For root mode, allow **Task Manager** in KernelSU or Magisk and open the app again.

**[Download the signed APK](https://github.com/richardyusan/cc-toolbox-taskmanager/releases/latest)** and open it on the phone.

GitHub Actions builds every change (workflow **APK**) and tries it on an emulator. Those builds are *not signed*, so to install one of them, sign it
with your own key first: `apksigner sign --ks my-key.p12 app-release-unsigned.apk`.

## With and without root

| | Root (KernelSU, Magisk) | No root |
|---|---|---|
| Processes | All of them, kernel threads included | Only those of Termux (a limit set by Android) |
| Battery share per app | Yes | Termux only |
| Wake lock badges | Yes | – |
| Drain report and event log | Yes | – |
| Force stop, stop a process | Yes | Termux processes |
| Battery level and current | From the kernel | Through [Termux:API](https://f-droid.org/packages/com.termux.api/), if installed |

Root mode, system processes and kernel threads are switches in the settings.

## Safe and light

- It only reads. The exceptions are the buttons you press: Force stop and × need **two taps**.
- The core of Android, SystemUI and Termux itself cannot be stopped from here.
- No network access, no analytics. Everything stays on the phone, in `~/.config` and `~/.cache/cc-taskmanager`.
- **Minimized means zero.** It reads only while you look at it. Minimize it or turn the screen off and reading stops at once, the root process
  ends after 10 seconds, and after 1 minute the app closes itself. That last step matters: as long as any window exists, the Termux:GUI plugin
  itself wakes up 700 to 1000 times per second. Open it again within an hour and you are back on the same tab. In Settings, *When minimized*
  changes the minute to 5 or 30 minutes, or to only pause.
- Measured on a Poco F1 with a refresh every 3 seconds: about 17% of one core for the app, 2% of the whole CPU, plus about 7% of one core in
  Android and Termux:GUI. Choose 5 or 10 seconds to use less.

## How exact is it?

Only the total current is measured. Numbers per app are estimates from a model that is never allowed to exceed the measured total. Mobile
radio cannot be split exactly, so it only receives what CPU, screen, GPS and standby leave unexplained. While the phone is charging, the live
numbers come from the model alone. The drain report needs a kernel that records CPU time per frequency, which most recent phones do;
without it a simpler estimate is used.

Developed and tested on a Poco F1 with Android 15. Other phones should work; reports are welcome.

## Inside

| File | Job |
|---|---|
| `taskmanager.py` | Window, touches, refresh |
| `tm_lukis.py` | Draws every card and row with Pillow |
| `tm_data.py` | Collector: processes, battery, wake locks. Runs as root in root mode |
| `tm_daya.py` | Live power model and load score |
| `tm_wakelock.py` | Reads wake locks from four sources |
| `tm_drain.py` | Battery history, drain report and verdicts |
| `tm_apk.py`, `tm_vektor.py` | App names and icons straight from the APK, vector icons included |

```sh
python3 tests/test.py       # power model, wake locks, drain analyzer, icons and every drawing; no phone needed
```
