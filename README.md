# Pulsar

Speak another language live with an AI voice. Pulsar listens to your microphone, translates what you say with Google's Gemini and plays the translation instead of your voice, through a microphone of its own that you can choose in Discord, TeamSpeak, games and for your stream. The other way round, it translates what others say for you.

> **Linux only.** Needs a free Gemini key.
>
> Unofficial project, not affiliated with Google.

![The window](docs/window.png) ![Listening to others](docs/listen.png)

## Features

- **70 languages**, found while you type
- **A microphone for everything**: *Pulsar-Mic* carries your own voice, and the AI voice during a translation. You choose it once in your programs and never change it again
- **Your own voice is gone while the AI speaks**, and the translation is as loud as you normally are
- **Stop works at once**, even in the middle of a sentence. When the time runs out, the last sentence is finished first
- **Test**: only you hear the translation, on your headphones
- **Hear yourself**: if you like, you hear the live translation too. It can be switched on and off while the AI speaks
- **Listen**: others speak their language, you hear yours on your headphones and read it in subtitles, in the window or as a browser source. Both directions work at the same time
- **Subtitles** of what you really say, as a browser source for your stream. They disappear when you pause
- **Twitch reward**: viewers choose with channel points which language you speak next. If something doesn't work, they get their points back
- **Ready for stream decks**: simple web addresses start and stop everything
- Start at login, tray icon that shows a running translation, dark, light and system theme with five accent colors
- **Updates itself**: the AppImage finds new releases and installs them with one click
- English and German interface

## Requirements

- Linux with PipeWire or PulseAudio, and `pactl`, `parec` and `pacat` (package `pulseaudio-utils`)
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

1. Create a key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey) and paste it under *Settings → Gemini key …*
2. Choose **Pulsar-Mic** as the microphone in Discord, in your games and for your stream. It's there while Pulsar runs, so let it start at login if you use it every day
3. Pulsar listens to the default microphone of your system. Choose another one under *Settings → Microphone …*
4. Pick a language and press **Test** to hear yourself
5. For subtitles, use *File → Copy address of the subtitles for speaking* and add a browser source with it, e.g. 1920 × 300

### Listening to others

1. Start the program you want to understand, e.g. Discord or a video in the browser. It's in the list as soon as it plays sound
2. Choose it in the *Listen* tab, and whether you want a voice, subtitles or both
3. Press **Listen**. It runs until you stop it

- Pulsar recognizes the language by itself and stays silent when somebody already speaks yours
- While the translation speaks, only this program gets quieter. *Original meanwhile → As loud as before* leaves it alone
- You hear the translation on your default output. A stream that captures your whole desktop sound carries it too, one that captures single programs doesn't
- It works best with voices only. Music and game sounds count as something to translate
- Your viewers can read the translation too: *File → Copy address of the subtitles for listening* gives you a browser source for it

### Twitch reward

Viewers redeem channel points, write a language into the text field and you speak it for a while. Your channel has to be affiliate or partner, because only those have channel points.

1. Open the *Twitch* tab and press **Sign in to Twitch**. Your browser opens Twitch: check that it shows the same code and that you are signed in with your streaming channel, then confirm
2. Choose how long a translation lasts
3. Press **Show the reward** when your stream starts. The first time, Pulsar creates it for 1000 points with a cooldown of 10 minutes
4. *Price and name …* opens the reward on Twitch. Pulsar keeps everything you change there

- Viewers can write names and codes: *Japanese*, *Japanisch*, *日本語* or *ja*. Small typos and sentences work too
- They get their points back if Pulsar doesn't know the language, if you speak it yourself, if another translation is running, or if something goes wrong. For that, leave *Skip reward requests queue* turned off on Twitch
- If you turn off the text field on Twitch, the reward always uses the language chosen in the *Speak* tab
- The reward is only visible while it's switched on. Pulsar hides it when it quits, and it's off after every start
- Only rewards that Pulsar created work. Twitch doesn't let a program manage any others
- Pulsar may only manage channel point rewards. *Sign out* deletes the login from your computer, and under [Connections](https://www.twitch.tv/settings/connections) on Twitch you can take the access away

### With Equinox

If the audio mixer [Equinox](https://github.com/newtox/equinox) (0.10.0 or newer) is installed, Pulsar uses its channels instead of Pulsar-Mic. Then you don't have to choose another microphone anywhere. *Settings → Work with Equinox* turns this on and off.

- **Speaking**: route your microphone to at least one of B1, B2 and B3, and keep one virtual input free for the AI voice. Pulsar uses HW1 and V1, others can be chosen under *Settings → Equinox channels …*. During a translation, it takes the microphone off its outputs and puts the AI voice there. The fader of the virtual input changes how loud it is
- **Only one output**: if the microphone goes to several outputs, e.g. B1 for Discord and B2 for the stream, choose under **AI voice on** which of them get the translation. The window says who keeps hearing your own voice
- **Listening**: instead of a program, you choose a virtual input, e.g. V2 with Discord on it. It can't be the one of the AI voice. The translation is played directly on the headphones of that channel, so nobody else hears it. To turn the original down, Pulsar moves the channel's fader, so it also gets quieter in your stream if the channel is routed there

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
| `…/api/monitor` | You hear the live translation yourself, or not anymore. `?to=on` and `?to=off` don't switch it over |
| `…/api/output?only=B2` | With Equinox: translates only on B2, or on all outputs without `only=` |
| `…/api/listen` | Starts or stops listening to others. `?to=on` and `?to=off` don't switch it over |
| `…/api/reward` | Shows or hides the Twitch reward. `?to=on` and `?to=off` don't switch it over |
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
- *Settings → Check for updates at start* turns the automatic check off
- *Help → Show AppImage in file manager* opens the folder the AppImage is in (with `install.sh`: *Show installation folder*)
- *Skip this version* hides an update until the next one comes out
- When Pulsar starts hidden in the tray, the update shows up as a tray notification and the dialog opens when you open the window
- Installed with `install.sh`, Pulsar only tells you about the new version; update it the same way you installed it

## Files

- Settings and the Gemini key: `~/.config/pulsar/config.json`, only readable by you
- The Twitch login: `~/.config/pulsar/twitch.json`, only readable by you. Never share it
- If the settings can't be read, they're kept as `config.json.broken` and Pulsar starts fresh
- When connections came and went: `~/.local/state/pulsar/pulsar.log`. What was said isn't in it

## Development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ruff check .
pytest
```

### Environment variables

| Variable | Default | Description |
|---|---|---|
| `PULSAR_TWITCH_CLIENT_ID` | the ID in `constants.py` | The Twitch app that streamers sign in to. For a fork, register your own at [dev.twitch.tv](https://dev.twitch.tv/console/apps) with the client type *Public* |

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
├── solo.py         Pulsar-Mic, and listening to a single program
├── equinox.py      the same with the channels of Equinox
├── reward.py       the Twitch reward and its redemptions
├── twitch.py       signing in to Twitch
├── wishes.py       which language a viewer wrote
├── subtitles.py    the latest words, until nobody has spoken for a while
├── outputs.py      playing the translation, and turning the original down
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
    ├── twitch.py     the tab for the Twitch reward
    ├── key_dialog.py entering the Gemini key
    ├── channels.py   choosing the microphone or the Equinox channels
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

The new language shows up under *Settings → Language* automatically.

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
