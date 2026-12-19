# Portable Linux runtime

## Move your copy offline

Extract the release on a connected x86-64 Linux desktop. From the directory containing the extracted folder, run the following commands.

```sh
./Agent-Canvas-Focus/AgentCanvas --prepare
tar -czf focus-offline.tar.gz Agent-Canvas-Focus
```

Take `focus-offline.tar.gz` to another compatible Linux desktop and extract it into a new folder on a Linux filesystem.

```sh
tar -xzf focus-offline.tar.gz
./Agent-Canvas-Focus/AgentCanvas --watch --demo --hold
```

This saves the app and its runtime. Settings, CLI accounts and conversations live outside this folder. For public distribution use the original release archive. A prepared copy also contains third-party software with [separate licenses](../NOTICE.md).

## If the app cannot start

Run `./AgentCanvas --prepare` from the extracted directory to see the setup result. Use a path without colons or line breaks. A filesystem mounted with `noexec` cannot run Focus. Spaces in the folder name are supported. If a download is interrupted, retry the same command. If an existing runtime is incomplete, extract a fresh copy of the release into a separate directory.

The optional shortcuts point to the extracted folder. To move them, remove the portable shortcuts you created and run `./AgentCanvas --shortcuts` from the new location. Their names are `agent-canvas-focus-portable.desktop` in the user applications directory and `Agent Canvas Focus (Portable).desktop` on the desktop.

## How setup works

The release contains the app, artwork, launch scripts and a list of upstream packages. The first run assembles a private runtime in a temporary directory next to the launcher. It checks SHA-256 digests before unpacking, runs no package installation scripts, prepares GTK resources, checks imports, loads the app icon and checks Kitty. Only then does it move the directory into place as `runtime/`. Later launches use the prepared copy offline. Runtime updates require a fresh release or a rebuild.

Each row of [runtime.lock](runtime.lock) holds the Debian package name, SHA-256 digest, one-based offset of the compressed data member and path within the mirror. The entries come from Debian 12 Bookworm main for amd64, including architecture-independent packages. The signed release index dated 11 July 2026 identifies `main/binary-amd64/Packages.xz` by digest `9e0b5aabb2465b3d2e7a7fe27f9913846277833f7a2826e7767acccff5b588c5`. The downloader tries the Debian mirror and then a dated Debian snapshot. [Kitty 0.50.0](https://github.com/kovidgoyal/kitty/releases/tag/v0.50.0) comes from its upstream Linux x86-64 release. Its digest is pinned in [setup](setup).

To rebuild using cached inputs, place each Debian package under its lock name followed by `.deb` and the Kitty archive under `kitty.txz` in a separate directory. Run `./portable/setup /path/to/cache` from a clean checkout. Missing or mismatched files trigger a new download. A complete cache works offline.

When refreshing pins, verify Debian’s signed InRelease file and its package index, check the upstream Kitty digest, recompute the archive offsets and test a fresh setup. Keep the command-line programs and their credentials outside the runtime.
