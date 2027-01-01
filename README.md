# Pulsar

Speak another language live with an AI voice. Pulsar listens to your microphone, translates what you say with Google's Gemini and plays the translation instead of your voice, in every program that uses [Equinox](https://github.com/newtox/equinox) as a microphone: Discord, TeamSpeak, games and your stream. The other way round, it translates what others say for you.

> **Linux only.** Needs Equinox and a free Gemini key.
>
> Unofficial project, not affiliated with Google.

![The window](docs/window.png) ![Listening to others](docs/listen.png)

## Features

- **70 languages**, found while you type
- **Nothing to set up in other programs**: during a translation, Pulsar switches your microphone in Equinox to the AI voice, and back afterwards. Without a translation, everything works as before
- **Your own voice is gone while the AI speaks**, and the translation is as loud as you normally are
- **Stop works at once**, even in the middle of a sentence. When the time runs out, the last sentence is finished first
- **On all outputs or only one**: if your microphone goes to several outputs in Equinox, e.g. B1 for Discord and B2 for the stream, you can translate on just one of them and keep your own voice on the others
- **Test**: only you hear the translation, on your headphones
- **Listen**: others speak their language, you hear yours on your headphones and read it in subtitles that stay above every window, even above a game in fullscreen. Both directions work at the same time
- **Subtitles** of what you really say, as a browser source for Orbit or OBS
- **Buttons for stream decks** in [Rover](https://github.com/newtox/rover), and simple web addresses for any other one
- Start at login, tray icon that shows a running translation, dark, light and system theme with five accent colors
- **Updates itself**: the AppImage finds new releases and installs them with one click
- English and German interface

## Related programs

Pulsar is part of a set of programs for streaming on Linux:

- [Orbit](https://github.com/newtox/orbit): recording and streaming with scenes, like OBS
- [Meteor](https://github.com/newtox/meteor): a soundboard that plays into your microphone
- [Equinox](https://github.com/newtox/equinox): an audio mixer with virtual inputs and outputs, like Voicemeeter
- [Rover](https://github.com/newtox/rover): your phone as a stream deck

## Requirements

- Linux with PipeWire or PulseAudio, and `parec` and `pacat` (package `pulseaudio-utils`)
- [Equinox](https://github.com/newtox/equinox) 0.10.0 or newer
- A [Gemini key](https://aistudio.google.com/apikey)
- Python ≥ 3.11 – only when not using the AppImage

## Installation

### AppImage (recommended)

1. Download `Pulsar-<version>-x86_64.AppImage` from the [latest release](https://github.com/newtox/pulsar/releases/latest)
2. Make it executable and start it:

```bash
chmod +x Pulsar-*-x86_64.AppImage
./Pulsar-*-x86_64.AppImage
```

On first start the app offers to add itself to your application menu.

### From the repository

```bash
git clone https://github.com/newtox/pulsar.git
cd pulsar
./install.sh
```

The script installs missing packages with `dnf`, installs the program to `~/.local/share/pulsar-translator`, creates the `pulsar-translator` command in `~/.local/bin` and adds an entry to your application menu. To update, run it again after `git pull`. Uninstall with `./install.sh --uninstall`.

### Run without installing

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/pulsar-translator
```

## Setup

1. Create a key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey) and paste it under *Setup → Gemini key …*
2. In Equinox, your microphone has to be routed to at least one of B1, B2 and B3, and one virtual input has to be free. Pulsar uses HW1 as the microphone and V1 for the AI voice. Choose others under *Setup → Equinox channels …*
3. Pick a language and press **Test** to hear yourself
4. If your microphone goes to more than one output, choose under **AI voice on** which of them get the translation. The window says who keeps hearing your own voice. With a single output, there is nothing to choose
5. For subtitles, use *Setup → Copy address of the subtitles for speaking* and add a browser source with it, e.g. 1920 × 300

### Listening to others

1. In Equinox, put the app you want to understand on a virtual input of its own, e.g. Discord on V2. It can't be the one Pulsar uses for your AI voice
2. Choose this channel in the *Listen* tab, and whether you want a voice, subtitles or both
3. Press **Listen**. It runs until you stop it. Drag the subtitles wherever you like

- Pulsar recognizes the language by itself and stays silent when somebody already speaks yours
- The voice is played directly on the headphones of that channel, so neither your stream nor your friends hear it
- While it speaks, Pulsar turns the channel down in Equinox and back up afterwards. This is the channel's fader, so the original also gets quieter in your stream if it's routed there. *Original meanwhile → As loud as before* leaves it alone
- It works best with a channel that only carries voices. Music and game sounds count as something to translate
- Your viewers can read the translation too: *Setup → Copy address of the subtitles for listening* gives you a browser source for it
- The subtitles over other windows need X11, or XWayland under Wayland, which KDE and GNOME bring along, and the package `xcb-util-cursor` (`libxcb-cursor0` on Debian and Ubuntu)

The fader of the virtual input in Equinox changes how loud the AI voice is.

### What it costs

Without a payment method at Google, nothing. There is a daily limit then, and Google may use what you say to improve its products. Pulsar only connects to Gemini while a translation runs, and when listening only while somebody speaks. Listening sends the voices of others to Google too, so tell them before.

## Stream decks and scripts

Pulsar answers web addresses on this computer, so any button that can open one works:

| Address | What it does |
|---|---|
| `http://127.0.0.1:8765/api/toggle?lang=ja` | Starts a translation into Japanese, or stops the running one |
| `…/api/start?lang=ja&seconds=120` | Starts for 10 to 600 seconds |
| `…/api/stop` | Stops at once |
| `…/api/test?lang=ja` | Only you hear it |
| `…/api/output?only=B2` | Translates only on B2, or on all outputs without `only=` |
| `…/api/listen` | Starts or stops listening to others. `?to=on` and `?to=off` don't switch it over |
| `…/api/speaks?lang=de` | The language you speak. It can't be translated into |
| `…/api/status` | What is going on, as JSON |
| `…/api/languages` | All languages with their codes |
| `http://127.0.0.1:8765/control` | A page to control Pulsar, e.g. as a browser dock |
| `http://127.0.0.1:8765/` | The subtitles of what you say |
| `http://127.0.0.1:8765/others` | The translated subtitles of what others say |

Only programs on this computer can use them. Websites are refused, so an open page can't start a translation.

## Updates

The AppImage checks GitHub for a new release a few seconds after it starts. If there is one, it asks whether to install it: Pulsar downloads the new AppImage, checks it against the release checksum, replaces the old file and restarts. If the file name contains the version, the new file gets the new version in its name, and the menu entry and the autostart entry are moved to it.

- *Help → Check for updates …* checks right away
- *Help → Check for updates at start* turns the automatic check off
- *Help → Show AppImage in file manager* opens the folder the AppImage is in (with `install.sh`: *Show installation folder*)
- *Skip this version* hides an update until the next one comes out
- When Pulsar starts hidden in the tray, the update shows up as a tray notification and the dialog opens when you open the window
- Installed with `install.sh`, Pulsar only tells you about the new version; update it the same way you installed it

## Files

- Settings and the Gemini key: `~/.config/pulsar/config.json`, only readable by you
- If that file can't be read, it's kept as `config.json.broken` and Pulsar starts fresh
- When connections came and went: `~/.local/state/pulsar/pulsar.log`. What was said isn't in it

## Development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ruff check .
pytest
```

### Releasing a new version

1. Bump `__version__` in `src/pulsar/__init__.py` and commit
2. Tag and push:

```bash
git tag v0.1.0
git push origin v0.1.0
```

GitHub Actions runs the tests, builds the AppImage and the source archive, and publishes the release with generated notes.

To try a build without releasing, start the *Release* workflow manually under *Actions → Release → Run workflow*. The AppImage is then attached to the workflow run as an artifact.

### Project structure

```
src/pulsar/
├── __main__.py     entry point
├── app.py          startup, single instance and cleanup
├── constants.py    names and paths
├── config.py       loading and saving the settings
├── engine.py       connects everything below in its own thread
├── translator.py   one translation with Gemini
├── listener.py     translating what others say
├── equinox.py      switching the routes and faders in Equinox
├── devices.py      recording and playing sound
├── log.py          the log file
├── audio.py        sample rates and loudness
├── server.py       subtitles, control page and commands
├── web/            the two pages
├── languages.py    the languages and searching them
├── i18n.py         translations of the interface
├── locales/        translation files (de.json, …)
├── desktop_entry.py  application menu and autostart entry
├── updater.py      update check and AppImage self-update
├── resources/      app icon
└── ui/
    ├── window.py     main window
    ├── listen.py     the tab for listening
    ├── overlay.py    starting the subtitles over other windows
    ├── subtitles.py  the subtitles, a program of their own
    ├── key_dialog.py entering the Gemini key
    ├── channels.py   choosing the Equinox channels
    ├── dialogs.py    what the dialogs share
    ├── tray.py       tray icon
    ├── update.py     update dialog
    ├── locate.py     show the AppImage or install folder in the file manager
    ├── icons.py      SVG icons
    └── style.py      stylesheet and themes
```

### Adding a translation

1. Copy `src/pulsar/locales/de.json` to `<code>.json` (e.g. `fr.json`)
2. Set `_language_name` and translate the values, also the names under `_languages`. Keep `{placeholders}` unchanged
3. Run `pytest`. It checks that every string is translated and the placeholders match

The new language shows up under *View → Language* automatically.

## Contributing

Bug reports and ideas are welcome as issues. If you want to change something yourself:

1. Fork the repository
2. Create a branch: `git checkout -b feature/your-feature`
3. Commit your changes: `git commit -m 'Add your feature'`
4. Push the branch: `git push origin feature/your-feature`
5. Open a pull request

How to run it locally is described under [Development](#development). For bigger changes, please open an issue first so we can talk about it.

## License

This project is licensed under the **Creative Commons Attribution-NonCommercial-ShareAlike (CC BY-NC-SA)** License.

- **License**: [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

By contributing, you agree that your contributions will be licensed under the same license.

## Contact

Have questions or found a bug?
- Open an issue on GitHub
- Or reach out to me at [justin.lys26@gmail.com](mailto:justin.lys26@gmail.com)
