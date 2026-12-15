# forceclick

macOS-style **force click** (deep press) for haptic pressure-pad trackpads on
Linux. Press, then push harder: forceclick feels a second haptic bump and
runs a command.

It ships two programs:

- `forceclick`: a small C daemon. It watches the trackpad's evdev node and
  runs a command when the pressure goes past a threshold while the button is
  held. Normal clicks stay with the trackpad firmware.
- `forceclick-menu`: an optional GTK4 layer-shell popup to run from
  `forceclick -e`. It works on the primary selection and the focused window,
  much like macOS Look Up: dictionary, translation, Wikipedia, web search,
  Firefox containers, kitty helpers, screenshots.

Built and tested on an Apple Silicon MacBook under
[Asahi Linux](https://asahilinux.org/) (NixOS), with Sway and niri.

## Requirements

- A pressure-pad touchpad (`INPUT_PROP_PRESSUREPAD`) whose kernel driver
  exposes `FF_HAPTIC`. On Apple Silicon that is the `hid-apple-actuator`
  driver (`CONFIG_HID_APPLE_ACTUATOR`); it is in the Asahi kernel but off by
  default.
- Kernel headers 6.18 or newer to build (`FF_HAPTIC`).

### Known working setup

- MacBook (Apple Silicon) trackpad, Asahi kernel **`asahi-7.3.7-1`** from
  [AsahiLinux/linux](https://github.com/AsahiLinux/linux), packaged by
  [nixos-apple-silicon](https://github.com/nix-community/nixos-apple-silicon)
  at commit `63771ad9cbd476931681191c1b93cd9a8a497dc0`.
- No source patch for haptics, only a config switch. On NixOS:

  ```nix
  boot.kernelPatches = [{
    name = "asahi-mtp-haptics-config";
    patch = null;
    structuredExtraConfig = with lib.kernel; {
      HID_APPLE_ACTUATOR = module;
    };
  }];
  ```

  Elsewhere, build with `CONFIG_HID_APPLE_ACTUATOR=m`. The driver turns the
  MTP actuator into an `FF_HAPTIC` device on the trackpad's evdev node. Check
  that it loaded with `ls /sys/module/hid_apple_actuator`.
- Read and write access to the trackpad's `/dev/input/event*` node, for
  example through the `input` group.

## Daemon

```
usage: forceclick [options]
  -d DEV   event device (default: auto-detect pressure pad)
  -t N     deep-press pressure threshold (default 480, max 6000)
  -H N     hysteresis before re-arming (default 100, max 6000)
  -b       play a second haptic bump on deep press (experimental)
  -P PCT   deep press bump intensity 0-100 (default 100)
  -e CMD   shell command to run on deep press
  -c       calibrate: only print peak pressure per click
  -v       verbose
```

Start with `forceclick -c` and click a few times, normally and hard, to pick
a threshold. Then for example:

```sh
forceclick -t 480 -H 100 -b -P 90 -e forceclick-menu
```

Uploading any haptic effect makes the firmware stop clicking on its own, so
the `-b` bump takes over only for the few milliseconds it needs, then
removes the effect again.

## Menu

`forceclick-menu` is opinionated and fits the author's desktop. It expects
these on `PATH`, depending on the entry: `wl-copy`/`wl-paste`, `wtype`,
`firefox`, `kitty` (remote control on `unix:@kitty-<pid>`), and helper
scripts `browser`, `screenshot-area`, `screenshot-ocr`. On niri it moves the
pointer through `ydotool`. Fork it or point `-e` at your own command.

Translation uses Google Translate's public endpoint; definitions and
summaries come from Wiktionary and Wikipedia.

### Summary (local model)

When the selection is long (600 characters or more), the card opens on a
**Summary** tab (key `m`). It shows 3 to 5 bullet points, streamed from a
small model running locally in [Ollama](https://ollama.com). Nothing leaves
the machine for this tab.

```sh
ollama pull qwen2.5:1.5b    # default model, ~1 GB, fine on CPU
```

| Variable | Default |
|----------|---------|
| `FORCECLICK_OLLAMA_URL` | `http://127.0.0.1:11434` |
| `FORCECLICK_SUMMARY_MODEL` | `qwen2.5:1.5b` |

Up to 16,000 characters are summarized. The model stays loaded for 5
minutes after the last request. If Ollama is down or the model is missing,
the tab says so.

On NixOS:

```nix
services.ollama = {
  enable = true;
  loadModels = [ "qwen2.5:1.5b" ];
};
```

## Build

With Nix:

```sh
nix build github:cyrinux/forceclick
nix run github:cyrinux/forceclick -- -c
```

As a flake input, use the overlay:

```nix
inputs.forceclick = {
  url = "github:cyrinux/forceclick";
  inputs.nixpkgs.follows = "nixpkgs";
};
# ...
nixpkgs.overlays = [ inputs.forceclick.overlays.default ];
environment.systemPackages = [ pkgs.forceclick ];
```

Without Nix, the daemon only needs a C compiler:

```sh
make && make check
sudo make install
```

The menu needs Python 3 with PyGObject, GTK 4, libadwaita,
gtk4-layer-shell (preloaded through `LD_PRELOAD`) and libsoup 3; see
`package.nix` for the exact wrapping.

## Tests

`make check` runs the C state machine tests and the menu's pure-logic
Python tests (`PYTHONPATH=menu python3 -m unittest discover -s menu/tests`;
in Nix, set `PYTHON=` to the interpreter that has PyGObject). `nix flake
check` runs both.

## License

ISC, see [LICENSE](LICENSE).
