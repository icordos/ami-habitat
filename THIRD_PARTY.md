# Third-party components and references

## SimuHome

AmI-Habitat uses [SimuHome](https://github.com/holi-lab/SimuHome/tree/83d28837b69f0cbf1bc02ed5334cb8b561a9d54d) by Gyuhyeon Seo, Jungwoo Yang, Junseong Pyo, Nalim Kim, Jonggeun Lee and Yohan Jo. See their ICLR 2026 paper [SimuHome](https://openreview.net/forum?id=LCS1WsGvha) and the project's [CC BY-NC-ND 4.0 notice](https://github.com/holi-lab/SimuHome/tree/83d28837b69f0cbf1bc02ed5334cb8b561a9d54d#license).

The Git checkout excludes SimuHome source and benchmark episodes. Desktop builds package a subset of the selected simulator checkout for offline use. The bundler copies the domain and application Python files and adds empty package initializers where needed. Check the upstream terms and permissions before distributing an executable or a generated fallback archive.

## Lab 308 and HASP

The in-memory Lab 308 device settings follow the [AmI agents Lab 308 configuration](https://github.com/aimas-upb/llm-agents-for-ami/blob/dabcbd005b7f236e7853579988fe076403104cf9/ami_agents/environment/integration/HomeAssistant/lab308.yaml). The AmI agent code and its credentials are external to this repository. The HASP compatibility guide identifies the adapter revisions used for comparison.

## Runtime and build tools

Desktop packages include [Godot 4.3](https://godotengine.org/license/), [Python](https://docs.python.org/3/license.html) and Python packages identified in the project's uv.lock. Packaging uses [PyInstaller](https://pyinstaller.org/en/stable/license.html). Review the notices for the exact versions included when preparing a public binary release.
