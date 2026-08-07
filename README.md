# SAP: Segment Any Plant

**By Alex Abbey, as part of a master's thesis in the [Meroz Lab](https://www.merozlab.com/). Based on work by [AI at Meta, FAIR](https://ai.meta.com/research/).**

SAP turns the Segment Anything Model 2 (SAM2) into a point-and-click tool for plant
time-series imaging. You upload a video or image sequence, click on the plant in one
frame, and SAP tracks it through the whole sequence, then extracts masks and centerlines
you can export for measurement. No coding or machine-learning experience is needed to use
the interface.

This guide is written for plant scientists, including those who have never used the
terminal or GitHub. If you get stuck, please open an issue on the repository.

**This file is the only installation guide you need.** The repository also contains
[`INSTALL.md`](./INSTALL.md) and [`demo/README.md`](./demo/README.md), which are inherited
from Meta's original SAM 2 release. They describe building the model natively, without
Docker, and are meant for developers; you do not need them to install or use SAP.

---

## Before you start: can your computer run SAP?

Please read this section first. SAP runs the SAM2 neural network on your own machine, and
that needs specific hardware. Checking now takes two minutes and saves you from installing
everything only to find your computer cannot run it.

### You need an NVIDIA GPU

The single most important requirement is an **NVIDIA graphics card (GPU)**. SAP can
technically run on the processor (CPU) alone, but segmenting a time-series is then so slow
that it is not practical for real work. Apple Silicon (M1/M2/M3) Macs and computers with
only Intel or AMD integrated graphics are **not** suitable for the standard installation
(see the macOS note below).

If you do not have a machine with an NVIDIA GPU, you can still install SAP in CPU mode to
try it out and work with short clips (see the macOS / no-GPU section under
[Installation](#installation)). For real time-series work, though, the realistic options
are a lab workstation with an NVIDIA GPU or a rented cloud GPU machine.

### How much GPU memory (VRAM) do you have?

VRAM is the memory on the graphics card itself, separate from your computer's normal RAM.
It decides which quality setting you can use. On Linux or Windows you can check it by
running `nvidia-smi` in a terminal and reading the total memory figure, or by looking up
your card's model online.

| Your GPU memory (VRAM) | Preset SAP starts on | What it runs |
| --- | --- | --- |
| Less than 6 GB | Minimal (Low VRAM) | Tiny model at 1024 px |
| 6 to 8 GB | Fast | Small model at 1024 px |
| More than 8 GB | Balanced | Base Plus model at 1536 px |
| 16 GB or more | Balanced (switch to High Quality by hand for the Large model at 2048 px) | Base Plus model at 1536 px |

**You do not have to set this yourself.** SAP measures the available GPU memory when it
starts and picks a model that fits, following the table above. The reason it matters is
that the Base Plus model loads on an 8 GB card and the interface opens normally, but it
then runs out of memory partway through tracking a full sequence, which looks like a crash
rather than a memory problem.

You can still override the automatic choice at any time from the interface, and on a 16 GB
card it is worth moving up to High Quality by hand, since SAP will not select it for you
(see [Choosing the right model for your GPU](#choosing-the-right-model-for-your-gpu)).

### The rest of the checklist

- An **NVIDIA GPU** with up-to-date drivers, as above.
- **Operating system**: Linux (Ubuntu recommended) or Windows 10/11. macOS is experimental,
  see the note below.
- **Disk space**: about 15 GB free. The first install downloads roughly 4 GB for the CUDA
  image plus about 1.5 GB of model files, and uses around 12 to 15 GB on disk once
  everything is built. This is a one-time cost; later runs reuse what is already there.
- **Internet**: needed for the first install only. After that SAP runs offline.

---

## Why SAP uses Docker

SAP ships as a Docker container. Docker packages SAP together with the exact versions of
Python, PyTorch, and CUDA it needs, so the same setup runs identically on Linux and
Windows without you installing or matching any of those pieces yourself. Mismatched Python
and CUDA versions are the usual reason scientific software fails to install, and Docker
removes that whole class of problem. The trade-off is that you install Docker once, which
the steps below walk through.

---

## Installation

The process is: install Docker Desktop (a normal application with a window you click
through), get the SAP code, then start SAP once. After that first launch you start, stop,
and open SAP entirely from the Docker Desktop window, without typing commands again. Pick
your operating system below.

![The SAP interface running in the browser, with a plant loaded and ready to segment](docs/img/sap-start-screen.png)

<details>
<summary><b>Getting the code if you have never used GitHub</b> (click to expand)</summary>

<br/>

You do not need a GitHub account or any Git knowledge. The simplest way to get the code is
to download it as a ZIP file:

1. Open the project page: <https://github.com/merozlab/plant-segmentation-app>
2. Click the green **Code** button near the top right.
3. Click **Download ZIP**.
4. Find the downloaded file (usually in your Downloads folder) and unzip it. You will get a
   folder named `plant-segmentation-app-main`.
5. Move that folder somewhere easy to find, for example your home folder or Desktop.

Whenever the instructions below say "open a terminal in the project folder", they mean the
folder you just unzipped.

![The green Code button on GitHub with the Download ZIP option](docs/img/github-download-zip.png)

If you are comfortable with Git instead, you can clone the repository:

```bash
git clone https://github.com/merozlab/plant-segmentation-app.git
cd plant-segmentation-app
```

</details>

<details>
<summary><b>Linux (Ubuntu)</b> (click to expand)</summary>

<br/>

1. **Install the NVIDIA driver** if your machine does not already have it, then confirm it
   works by running:

   ```bash
   nvidia-smi
   ```

   You should see a table listing your GPU and its memory. If the command is not found, the
   driver is not installed.

2. **Install Docker Engine and the NVIDIA Container Toolkit**, which lets Docker use your
   GPU. Follow the official guides:
   - Docker Engine: <https://docs.docker.com/engine/install/ubuntu/>
   - NVIDIA Container Toolkit: <https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html>

   Confirm Docker can see the GPU:

   ```bash
   docker run --rm --gpus all nvidia/cuda:12.4.0-base-ubuntu22.04 nvidia-smi
   ```

   If this prints the same GPU table as step 1, you are ready.

3. **Get the code** (see the expandable section above) and open a terminal in the project
   folder.

4. **Start SAP**:

   ```bash
   docker compose up --build
   ```

   The first run downloads a large CUDA image and the model files, so it can take a while.
   Later runs start in seconds.

5. **Open SAP** in your browser at <http://localhost:7262>.

To stop SAP, press `Ctrl+C` in the terminal. If you installed Docker Desktop for Linux
rather than Docker Engine, you can instead start, stop, and open SAP from its window, as
described in [Starting, stopping, and opening SAP from Docker Desktop](#starting-stopping-and-opening-sap-from-docker-desktop).

</details>

<details>
<summary><b>Windows 10/11</b> (click to expand)</summary>

<br/>

On Windows, SAP runs inside the Windows Subsystem for Linux (WSL), which Docker uses
automatically. You do not need to use WSL directly.

1. **Install WSL** by opening PowerShell as administrator and running:

   ```powershell
   wsl --install
   ```

   Restart your computer when prompted. See
   <https://learn.microsoft.com/en-us/windows/wsl/install> for details.

2. **Install Docker Desktop** from <https://www.docker.com/products/docker-desktop/>, and
   during setup keep the WSL 2 backend option enabled. After it starts, open its settings
   and make sure GPU support is on (Docker Desktop enables NVIDIA GPU access through WSL
   automatically on supported drivers).

3. **Update your NVIDIA driver** to the latest version from
   <https://www.nvidia.com/Download/index.aspx>. The driver must be installed on Windows
   itself, not inside WSL.

4. **Get the code** (see the expandable section above).

5. **Start SAP once.** This first launch builds SAP and is the only step that uses a typed
   command. Open the unzipped project folder in File Explorer, right-click an empty area
   inside it, and choose **Open in Terminal**.

   ![The Windows right-click menu inside the project folder, with Open in Terminal highlighted](docs/img/windows-open-in-terminal.png)

   In the window that appears, type:

   ```bash
   docker compose up --build
   ```

   The first run downloads several GB and can take 10 to 20 minutes. Leave it until the text
   stops scrolling and settles. It is finished when each service reports that it has started
   and the output goes quiet, as below.

   ![The terminal after the build finishes, with the frontend, video, and inference services started](docs/img/docker-compose-finished.png)

   You only do this once.

After that, start, stop, and open SAP from the Docker Desktop window, as described in
[Starting, stopping, and opening SAP from Docker Desktop](#starting-stopping-and-opening-sap-from-docker-desktop).

</details>

<details>
<summary><b>macOS, or any computer without an NVIDIA GPU (CPU mode)</b> (click to expand)</summary>

<br/>

Macs have no NVIDIA GPU, and Docker on a Mac cannot reach the Apple GPU, so the GPU
installation above will not start. The same applies to Windows or Linux machines with only
integrated graphics. You can still run SAP in **CPU mode** using the same Docker setup, with
one extra override file.

> **CPU mode is experimental and lightly tested.** SAP is developed and used on Linux and
> Windows machines with NVIDIA GPUs, and that is the path we can vouch for. On Apple
> Silicon in particular, part of the stack has no native build and runs under x86
> emulation, so expect the first build to take a long time. If you are evaluating SAP
> rather than just trying it, use a machine with an NVIDIA GPU.

CPU mode is much slower than a GPU. It is meant for trying SAP out and working with short
clips, not for large time-series experiments.

1. **Install Docker Desktop** from <https://www.docker.com/products/docker-desktop/> and let
   it finish starting.

2. **Get the code** (see the expandable section above).

3. **Start SAP once in CPU mode.** This first launch builds SAP and is the only step that
   uses a typed command. In Finder, right-click the unzipped project folder and choose
   **New Terminal at Folder** (if you do not see it, enable it in System Settings ▸ Keyboard
   ▸ Keyboard Shortcuts ▸ Services).

   ![The Finder right-click menu on the project folder, with New Terminal at Folder highlighted](docs/img/macos-new-terminal-at-folder.png)

   In the window that appears, type:

   ```bash
   docker compose -f docker-compose.cpu.yaml up --build
   ```

   The first run downloads several GB and can take a while. Leave it until the text stops
   scrolling and settles. You only do this once.

After that, start, stop, and open SAP from the Docker Desktop window, as described in
[Starting, stopping, and opening SAP from Docker Desktop](#starting-stopping-and-opening-sap-from-docker-desktop).

On Apple Silicon Macs (M1/M2/M3) the container's image is built for Intel chips and runs
under emulation, which makes the first build and CPU inference slower still. If you want to
use the Apple GPU (MPS) for more speed, there is an advanced, non-Docker setup in
[`INSTALL.md`](./INSTALL.md) and [`demo/README.md`](./demo/README.md). It is considerably
harder to set up, and Apple's GPU support can be unstable on long sequences, falling back to
the CPU when it is.

</details>

---

## Starting, stopping, and opening SAP from Docker Desktop

After the one-time launch above, you do not need the command line again. Open the
**Docker Desktop** application and go to the **Containers** tab. You will see a group named
after the project (for example `plant-segmentation-app`); click it to expand the SAP
services.

- **Open SAP**: next to the `frontend` service, Docker Desktop shows the port `7262:80` as a
  link. Click it to open SAP in your browser. You can also go to <http://localhost:7262>
  directly.
- **Stop SAP when you are done**: click the stop (square) button on the project group. This
  frees your GPU and memory.
- **Start it again later**: click the start (triangle) button on the same group. SAP comes
  back in a few seconds, with no rebuild and no typed command.
- **Check what it is doing**: click a service to see its logs, which helps if something looks
  stuck.
- **Remove it entirely**: the trash button deletes the containers. If you do this, bring SAP
  back by running the one-time launch command again; it will not rebuild, so it is quick.

![The SAP project in the Docker Desktop Containers tab, with the start button highlighted](docs/img/docker-desktop-containers.png)

---

## Choosing the right model for your GPU

SAP offers four quality presets, each a combination of model size and image resolution:

- **Minimal (Low VRAM)**: Tiny model at 1024 px. Lowest memory use, for GPUs with 8 GB or
  less.
- **Fast**: Small model at 1024 px. Quick, and good quality for most videos.
- **Balanced (Recommended)**: Base Plus model at 1536 px. Needs more than 8 GB.
- **High Quality**: Large model at 2048 px. Needs 16 GB or more.

SAP picks one of these for you at startup based on your GPU memory, so in most cases you
can leave this alone. To change it, open the **Model Quality** selector on the start screen
before you begin segmenting and pick another preset, then start a new session. Switching
after tracking has begun does not affect the run already in progress.

![The Model Quality preset selector in SAP](docs/img/model-quality-selector.png)

To pin a variant permanently instead of letting SAP choose, edit `docker-compose.yaml` and
uncomment the `MODEL_SIZE` line under the `inference` service, setting it to `tiny`,
`small`, `base_plus`, or `large`. An explicit `MODEL_SIZE` overrides the automatic,
memory-aware selection. Then run `docker compose up --build` again.

### Matching the CUDA image to your GPU (optional)

The Docker image ships with a default PyTorch and CUDA build that works on most modern
NVIDIA GPUs. If SAP fails to start with a CUDA or driver error, you can pick a build that
matches your card before installing:

```bash
python install_pytorch.py --update      # auto-detect and update the Dockerfile
python install_pytorch.py --list        # list available CUDA/PyTorch images
python install_pytorch.py --force cuda12.8 --update   # force a specific CUDA version
```

Then run `docker compose up --build` again.

---

## Troubleshooting

- **`docker compose up` fails with a message about the `nvidia` device driver**: Docker
  cannot see your GPU. Recheck the NVIDIA driver and, on Linux, the NVIDIA Container Toolkit
  step. On Windows, confirm Docker Desktop is using the WSL 2 backend.
- **The interface opens but segmentation stops partway through a long video**: you are most
  likely out of GPU memory. Switch to the Minimal or Fast preset, or crop the video to a
  smaller region before segmenting.
- **The build fails with `certificate signed by unknown authority`**: your institution
  inspects HTTPS traffic, so Docker does not trust the certificate it gets back from the
  image registry. This is common on university and corporate networks, and nothing in the
  error points at the real cause. Ask your IT department for the organisation's root CA
  certificate, install it (on Ubuntu, copy it to `/usr/local/share/ca-certificates/` and run
  `sudo update-ca-certificates`), then **restart the Docker daemon** so it re-reads the
  trust store. The restart is required; without it nothing changes.
- **The build fails partway through downloading the model checkpoints**: the download was
  interrupted. Run the same `docker compose up --build` command again; completed steps are
  cached, so it resumes rather than starting over.
- **Deeper installation problems, or building SAP without Docker**: see
  [`INSTALL.md`](./INSTALL.md) for the native installation and a list of common CUDA build
  errors.

---

## License

The SAM 2 model checkpoints, SAM 2 demo code (front-end and back-end), and SAM 2 training
code are licensed under [Apache 2.0](./LICENSE). The [Inter Font](https://github.com/rsms/inter?tab=OFL-1.1-1-ov-file)
and [Noto Color Emoji](https://github.com/googlefonts/noto-emoji) used in the SAM 2 demo
code are made available under the [SIL Open Font License, version 1.1](https://openfontlicense.org/open-font-license-official-text/).
