[简体中文](README.md) | [English](README.en.md) | **Español**

# Powerful6700

Proyecto personal de investigación sobre el firmware y el protocolo de mantenimiento USB de la Sony A6700. El proyecto no tiene relación con Sony.

**Versión actual: [0.5.4](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/v0.5.4)** para Mac con Apple Silicon (macOS 13 o posterior) y Windows x64. Solo es compatible con la **ILCE-6700 con firmware 2.00**. Ambas aplicaciones comparten el núcleo y los paquetes de funciones.

[Descargar la última versión](https://github.com/xyzhangxin/sony-a6700-powerful/releases/latest) · [Servidor alternativo de descarga](https://6700.susukele.com) · [Guía completa de la aplicación en español](应用/README.es.md)

Esta versión añade la selección nativa de inglés y las opciones completas de FTP para teclas personalizadas. Mejora la conexión, las comprobaciones de carga de sonidos, las actualizaciones firmadas y los diagnósticos. Consulta el [registro de cambios](应用/CHANGELOG.md) y el [registro de validación](应用/docs/VALIDATION.md) para conocer los límites probados y los problemas pendientes.

Modificar el firmware puede causar pérdida de datos o impedir que la cámara arranque, y puede afectar la garantía. Lee el [Aviso legal y límites de uso](声明与使用边界.es.md) antes de usar la herramienta. Extrae todo el archivo antes de abrir la aplicación. Una reinstalación confirmada de funciones anteriores borra las ranuras de sonidos personalizados y sus ajustes; conserva los archivos de audio originales.

| Carpeta | Contenido |
| --- | --- |
| [应用/](应用/) | Código fuente, pruebas y documentación de Powerful6700 |
| [源码/](源码/) | Código de investigación independiente para Pico |
| [已验证文件/](已验证文件/) | Archivos fijos de arranque, referencias de código, hashes y licencias |

El código y la documentación propios usan GPL-3.0-only. Las licencias de terceros se describen en [LICENSE](LICENSE), [NOTICE](NOTICE) y los [avisos de la aplicación](应用/THIRD_PARTY_NOTICES.md). No subas firmware, copias de seguridad privadas, identificadores del dispositivo ni credenciales.

Basado en la traducción comunitaria de [@dentikit](https://github.com/dentikit) en el [PR #28](https://github.com/xyzhangxin/sony-a6700-powerful/pull/28), adaptada a la estructura y versión actuales. Prevalece el [original en chino](README.md). La mayoría de la documentación técnica está en chino.
