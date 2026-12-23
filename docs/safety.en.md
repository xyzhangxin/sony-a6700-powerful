[简体中文](safety.md) | **English** | [Español](safety.es.md)

PowerBox can install persistent components. Use it only on an authorized ILCE-6700 running 2.00. Keep power and the connection stable while writes or service exit are unresolved. Never publish device identifiers, PINs, raw logs or backups.

> This community summary was contributed by @dentikit in PR #28 and reviewed for 0.5.4. It summarizes the usage boundaries; consult the current Chinese document for the full operational scope.

# Disclaimer and Usage Boundaries

This is a personal learning record on the Sony A6700's firmware, maintenance protocol and feature behavior, with experimental code and tutorials. The project is not affiliated with Sony and has not been authorized, certified or supported by Sony; product names are used only to identify the supported device.

Use it only on a device you lawfully own, or on a device whose rights holder has explicitly authorized you to operate on it, and check the applicable laws and licenses. The device owner's consent is not the same as an intellectual property license from the manufacturer. Framing this as a learning project does not change what the tool can actually do, and it does not automatically qualify for any legal exception for reverse engineering or public distribution.

This repository covers Pico-assisted boot into Fastboot with backups of previously documented regions, temporary root over regular USB, verified feature modifications, and the Powerful6700 app. "Read-only" describes the goal of a feature or backup; it does not mean that temporary files, booting, or USB mode switching have no side effects at all on the device. The software route involves running temporary maintenance programs or making real writes, and should not be treated like an ordinary menu setting. It only modifies fields managed by the manifest and does not offer arbitrary full-firmware flashing. Follow each route's own documentation, and do not mix Pico encrypted backups with USB plaintext modification material.

Experimental operations may cause the camera to fail to boot, hardware faults, or loss of settings or data, and may affect your warranty. The project does not guarantee that any operation will succeed or that recovery will always be possible, and makes no promise of unverified full-device recovery. Materials and tools are provided as is. The disclaimer of warranty and limitation of liability apply only to the extent permitted by applicable law, and do not exclude any liability that cannot be excluded by law.

The project's own code and documentation are distributed under GPL-3.0-only; third-party material is under its own license and authorization basis. See [LICENSE](../LICENSE) and [NOTICE](../NOTICE). The personal learning purpose does not add restrictions such as "no commercial use" on top of the GPL, and it does not relicense the manufacturer's firmware or third-party code. The license status of the existing Pico upstream material remains as truthfully described in NOTICE; this statement grants no additional authorization.

Do not upload full firmware, private backups, camera serial numbers, calibration data, keys or credentials. Redact personal information when giving feedback. For rights concerns, please use the appropriate GitHub channels to provide the specific file location, the basis of your rights and a description of the issue; the maintainer will review and handle reasonable correction requests.
